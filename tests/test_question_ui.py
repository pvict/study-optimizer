from ui_actions import confirm_action
from conftest import open_view
from streamlit.testing.v1 import AppTest

from test_assessments import setup_assessment
from osler.adaptive_service import AdaptiveService
from osler.study_models import StudyEntry, AdaptiveProfile
from datetime import date


def start(tmp_path,monkeypatch,project_root,sample_pdf):
    repo,*_=setup_assessment(tmp_path,sample_pdf)
    monkeypatch.setenv('OSLER_DATA_DIR',str(tmp_path))
    return repo,AppTest.from_file(str(project_root/'app.py'),default_timeout=30).run()


def test_today_uses_question_goal_without_time_widget_and_persists_extra(tmp_path,monkeypatch,project_root,sample_pdf):
    repo,app=start(tmp_path,monkeypatch,project_root,sample_pdf)
    assert not app.exception
    assert {'nav_today','nav_flashcards','nav_files'} <= {b.key for b in app.button}
    assert {'nav_today','nav_calendar','nav_evolution','nav_topics','nav_register','nav_settings'} <= {b.key for b in app.button}
    assert not any('tempo total' in s.label.lower() for s in app.select_slider)
    assert any('0 de 60 questões' in m.value for m in app.markdown)
    app.number_input(key='day_questions').set_value(40)
    app.button(key='today_goal_preview').click().run()
    confirm_action(app.button(key='today_goal_apply').click().run())
    assert not app.exception
    assert AdaptiveService(repo).overview('2026-10-15')['plan']['target_questions']==40
    selected=max(AdaptiveService(repo).overview('2026-10-15')['states'],key=lambda t:t['total'])
    app.text_input(key='extra_search').set_value(selected['path'][-1]).run()
    field=next(n for n in app.number_input if n.key.startswith('extra_count_'))
    field.set_value(5).run()
    confirm_action(next(b for b in app.button if b.label=='Adicionar ao meu dia').click().run())
    assert not app.exception
    assert AdaptiveService(repo).overview('2026-10-15')['plan']['target_questions']==45
    assert any('questões extras para hoje' in c.value for c in app.caption)


def test_today_accepts_more_than_the_known_bank(tmp_path,monkeypatch,project_root,sample_pdf):
    repo,app=start(tmp_path,monkeypatch,project_root,sample_pdf)
    service=AdaptiveService(repo)
    topic=next(t for t in service.catalog('2026-10-15')[0] if t['total']>0)
    app.text_input(key='extra_search').set_value(topic['path'][-1]).run()
    app.checkbox(key='extra_over_limit').check().run()
    assert app.checkbox(key='extra_over_limit').value
    field=next(n for n in app.number_input if n.key.startswith('extra_count_'))
    field.set_value(topic['total']+120).run()
    confirm_action(next(b for b in app.button if b.label=='Adicionar ao meu dia').click().run())
    assert not app.exception
    plan=service.overview('2026-10-15')['plan']
    assert next(i['manual_pending'] for i in plan['items'] if i['topic_id']==topic['topic_id'])==topic['total']+120


def test_topic_table_has_real_period_controls_and_export(tmp_path,monkeypatch,project_root,sample_pdf):
    _,app=start(tmp_path,monkeypatch,project_root,sample_pdf)
    open_view(app,adaptive='Temas e estatísticas')
    assert not app.exception
    assert app.radio(key='statistics_period').options==['Dia','Semana','Mês','Todo o período']
    for period in ['Semana','Mês','Todo o período']:
        app.radio(key='statistics_period').set_value(period).run()
        assert not app.exception
        frame=app.dataframe[0].value
        assert 'Questões' in frame.columns and 'Acerto (%)' in frame.columns
    assert any(b.label=='Baixar tabela filtrada' for b in app.get('download_button'))


def test_backdated_result_before_first_pdf_is_visible_in_period_table(tmp_path,monkeypatch,project_root,sample_pdf):
    repo,app=start(tmp_path,monkeypatch,project_root,sample_pdf)
    service=AdaptiveService(repo)
    t=service.overview('2026-10-15')['states'][0]
    service.save_entry(StudyEntry(t['path'],'2026-10-01',10,8),'historical')
    open_view(app,adaptive='Temas e estatísticas')
    app.date_input(key='statistics_date').set_value(date(2026,10,1)).run()
    assert not app.exception
    assert any(m.label=='Questões no período' and m.value=='10' for m in app.metric)


def test_returning_after_profile_change_refreshes_day_form_default(tmp_path,monkeypatch,project_root,sample_pdf):
    repo,app=start(tmp_path,monkeypatch,project_root,sample_pdf)
    open_view(app,adaptive='Ajustes')
    AdaptiveService(repo).store.save_profile(AdaptiveProfile(max_questions=80),0)
    open_view(app,adaptive='Meu dia')
    assert not app.exception
    assert app.number_input(key='day_questions').value==80


def test_table_filter_resets_row_selection_before_actions_change_topic(tmp_path,monkeypatch,project_root,sample_pdf):
    _,app=start(tmp_path,monkeypatch,project_root,sample_pdf)
    open_view(app,adaptive='Temas e estatísticas')
    table_id=app.dataframe[0].proto.id.split('-',2)[2]
    app.session_state[table_id]={'selection':{'rows':[0],'columns':[],'cells':[]}}
    app.run()
    assert any(b.label=='Registrar resultado deste tema' for b in app.button)
    app.text_input(key='statistics_search').set_value('Feridas').run()
    assert not app.exception
    assert not any(b.label=='Registrar resultado deste tema' for b in app.button)

def test_full_mock_today_offers_manual_extra_from_hero(tmp_path,monkeypatch,project_root,sample_pdf):
    repo,app=start(tmp_path,monkeypatch,project_root,sample_pdf)
    service=AdaptiveService(repo)
    day='2026-10-15'
    service.apply_mock_schedule(service.preview_mock_schedule(day,7))
    app.run()
    app.button(key='bento_advance').click().run()
    assert next(e for e in app.expander if e.label=='Adicionar tema ao dia').proto.expanded
    topic=service.catalog(day)[0][0]
    app.text_input(key='extra_search').set_value(topic['path'][-1]).run()
    field=next(n for n in app.number_input if n.key.startswith('extra_count_'))
    field.set_value(12).run()
    confirm_action(next(b for b in app.button if b.label=='Adicionar ao meu dia').click().run())
    assert not app.exception
    assert any(h.value=='Hoje é dia de simulado' for h in app.subheader)
    assert any(b.label=='Registrar este bloco' for b in app.button)
    assert service.overview(day)['plan']['manual_extra_questions']==12
