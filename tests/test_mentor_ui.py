from streamlit.testing.v1 import AppTest
from test_assessments import setup_assessment
from osler.adaptive_service import AdaptiveService
from ui_actions import confirm_action

def test_mentor_page_under_progress_without_mutating_schedule(tmp_path,monkeypatch,project_root,sample_pdf):
    repo,*_=setup_assessment(tmp_path,sample_pdf)
    monkeypatch.setenv('OSLER_DATA_DIR',str(tmp_path))
    app=AppTest.from_file(str(project_root/'app.py'),default_timeout=60).run()
    assert not app.exception
    before=AdaptiveService(repo).agenda.records()
    assert not any(button.key=='home_mentor' for button in app.button)
    app.button(key='nav_evolution').click().run()
    app.button(key='nav_mentor').click().run()
    assert not app.exception and app.title[0].value=='Mentor'
    assert AdaptiveService(repo).agenda.records()==before
    assert any('probabilidade' in c.value.lower() for c in app.caption)
    app.number_input(key='mentor_q_minutes').set_value(180)
    app.number_input(key='mentor_card_minutes').set_value(300)
    app.number_input(key='mentor_theory_minutes').set_value(20)
    confirm_action(app.button(key='mentor_save_checkin').click().run())
    assert not app.exception and not app.error
    after=AdaptiveService(repo).agenda.records()
    assert after[:len(before)]==before
    assert after[-1]['kind']=='mentor.checkin'
    assert after[-1]['questions_minutes']==180
    app.button(key='nav_today').click().run()
    assert not app.exception

def test_mentor_empty_history_is_honest(tmp_path,monkeypatch,project_root):
    monkeypatch.setenv('OSLER_DATA_DIR',str(tmp_path))
    app=AppTest.from_file(str(project_root/'app.py'),default_timeout=60).run()
    app.button(key='nav_evolution').click().run()
    app.button(key='nav_mentor').click().run()
    assert not app.exception and not app.error
    assert any('Sem provas completas' in c.value for c in app.caption)
    assert any(m.label=='Acertos nas últimas três provas completas' and m.value=='—' for m in app.metric)
    assert app.number_input(key='mentor_q_minutes').value is None
