from datetime import date
import pytest
from test_current_reduction import state,session,recommendations,ready_service
from osler.reduction_recommendations import pause_followup
from osler.flashcard_load import load_payload,load_report


def test_historical_support_indicates_confirmation_not_suspension():
    s=state(planner_safety={'observed_date':'2026-10-15','unique_questions':12,
        'confident_accuracy_pct':92,'pending_reviews':0})
    result=recommendations([s])
    assert not result['all_suggestions']
    row=result['confirmation_candidates'][0]
    assert row['classification']=='facilidade_provavel'
    assert row['objective_n']==0 and row['safety_n']==12
    assert row['historical_accuracy']==95


def test_strong_high_incidence_may_only_pause_redundant_cards_with_conviction():
    entries=[session(n=30,correct=29,confident_correct=28,day='2026-10-14'),
             session(n=30,correct=29,confident_correct=28,day='2026-10-15')]
    result=recommendations([state(incidence_strength=.6,priority='alta')], entries)
    candidate=result['suggestions'][0]
    assert candidate['scope']=='seletiva' and candidate['classification']=='dominio_consistente'
    assert candidate['recommendation']=='manutencao_seletiva'
    assert recommendations([state(incidence_strength=.6,priority='alta',registered_error=True)],entries)['suggestions']==[]
    for entry in entries: entry['entry'].pop('confident_correct')
    assert recommendations([state(incidence_strength=.6,priority='alta')],entries)['suggestions']==[]


def test_exam_error_and_low_conviction_prevent_pause():
    assert not recommendations([state(exam_error_pending=True)])['suggestions']
    entries=[session(n=30,correct=29,confident_correct=13,day='2026-10-14'),
             session(n=30,correct=29,confident_correct=14,day='2026-10-15')]
    assert not recommendations([state()],entries)['suggestions']


def test_reactivation_or_extension_requires_post_pause_evidence():
    paused={'kind':'aplicado','day':'2026-10-01','topic':{'topic_id':'Tema','path':['Área','Tema'],'review_on':'2026-10-15'}}
    candidate={'topic_id':'Tema','path':['Área','Tema'],'classification':'dominio_consistente','recommendation':'manutencao_seletiva'}
    assert pause_followup(paused,candidate,[], '2026-10-15')['decision']=='confirmar'
    poor=[session(n=10,correct=5,day='2026-10-13')]
    assert pause_followup(paused,candidate,poor,'2026-10-14')['decision']=='reativar'
    good=[session(n=20,correct=19,confident_correct=18,day='2026-10-10'),session(n=20,correct=19,confident_correct=19,day='2026-10-14')]
    result=pause_followup(paused,candidate,good,'2026-10-15')
    assert result['decision']=='estender' and result['next_review_on']>'2026-10-15'
    assert pause_followup(paused,candidate,[session(day='2026-10-01')], '2026-10-15')['decision']=='confirmar'


def test_capacity_uses_return_rate_and_comparable_forecasts():
    a=load_payload('2026-10-15',500,30,16500,650,200)
    b=load_payload('2026-10-22',500,30,10500,600,180)
    report=load_report([a,b],'2026-10-22')
    assert report['scheduled_limit']==350 and report['return_reserve']==150
    assert report['forecast_daily']==350 and report['previous_daily']==550
    assert report['forecast_delta']==-200
    assert report['observed_rate']==.3
    c=load_payload('2026-10-23',500,7,3000,None,None)
    assert load_report([a,b,c],'2026-10-23')['previous_daily'] is None
    assert load_report([], '2026-10-22')['forecast_daily'] is None
    with pytest.raises(ValueError):load_payload('2026-10-15',500,30,1000,100,101)

def test_manual_extension_and_reactivation_preserve_question_history(tmp_path,sample_pdf,monkeypatch):
    from osler.study_models import StudyEntry
    repo,adaptive,service,*_,row=ready_service(tmp_path,sample_pdf)
    original=adaptive.store.events()
    initial=service.current_overview('2026-10-15')
    topic=initial['all_suggestions'][0]['topic_id']
    service.record_current('aplicado',[topic],'2026-10-15',initial['signature'],initial['event_id'])
    assert adaptive.store.events()==original
    monkeypatch.setattr('osler.planner_service.today_local',lambda:date(2026,10,22))
    due=service.current_overview('2026-10-22')
    assert due['reevaluate'][0]['decision']=='confirmar'
    with pytest.raises(ValueError):
        service.record_current('estender',[topic],'2026-10-22',due['signature'],due['event_id'])
    for day,n in [('2026-10-18',1),('2026-10-21',2)]:
        adaptive.save_entry(StudyEntry(row.qbank.path,day,20,19,confident_correct=19),'post'+str(n))
    history=adaptive.store.events()
    due=service.current_overview('2026-10-22')
    assert due['reevaluate'][0]['decision']=='estender'
    service.record_current('estender',[topic],'2026-10-22',due['signature'],due['event_id'])
    extended=service.current_overview('2026-10-22')
    assert not extended['reevaluate'] and extended['active_pauses'][0]['review_on']=='2026-11-12'
    service.record_current('reativado',[topic],'2026-10-22',extended['signature'],extended['event_id'])
    assert service.current_overview('2026-10-22')['active_pauses']==[]
    assert adaptive.store.events()==history

def test_mentor_opens_adaptive_manager_and_saves_load_only(tmp_path,monkeypatch,project_root,sample_pdf):
    from streamlit.testing.v1 import AppTest
    from ui_actions import confirm_action
    repo,adaptive,service,*_=ready_service(tmp_path,sample_pdf)
    monkeypatch.setenv('OSLER_DATA_DIR',str(tmp_path))
    app=AppTest.from_file(str(project_root/'app.py'),default_timeout=60).run()
    app.button(key='nav_evolution').click().run()
    app.button(key='nav_mentor').click().run()
    assert not app.exception
    app.button(key='mentor_flashcard_manager').click().run()
    assert not app.exception and app.radio(key='ec_mode').value=='Reduzir outras revisões'
    before=adaptive.store.events()
    app.number_input(key='fc_load_daily').set_value(550)
    app.number_input(key='fc_load_responses').set_value(650)
    app.number_input(key='fc_load_returns').set_value(200)
    confirm_action(app.button(key='fc_load_save').click().run())
    assert not app.exception and not app.error
    report=service.current_overview('2026-10-15')['load']
    assert report['forecast_daily']==550 and report['scheduled_limit']==346
    assert adaptive.store.events()==before
    assert service.store.events()==[]

def test_exam_annotation_protects_exact_topic_until_recovery():
    from osler.reduction_recommendations import recent_exam_risks
    exam={'exam_key':'exam','version':1,'exam':{'day':'2026-10-13','correct':10,'questions':20,'topics':[]}}
    records=[{'kind':'mock.errors','exam_key':'exam','exam_version':1,'created_day':'2026-10-14','id':1,
              'errors':[{'path':['Área','Tema'],'errors':1}]}]
    view={'agenda':{'rows':[]},'sessions':[]}
    assert ('area','tema') in recent_exam_risks(view,[exam],records,'2026-10-15')
    view['sessions']=[session(n=20,correct=19,day='2026-10-14'),session(n=20,correct=19,day='2026-10-15')]
    assert not recent_exam_risks(view,[exam],records,'2026-10-15')
    view['agenda']['rows']=[{'path':['Área','Tema'],'correction':True,'remaining':6}]
    assert ('area','tema') in recent_exam_risks(view,[exam],records,'2026-10-15')


def test_load_extras_not_in_forecast_are_included_in_budget():
    a=load_payload('2026-10-15',500,30,10500,500,150,other_daily=50)
    report=load_report([a],'2026-10-15')
    assert report['total_scheduled']==400 and report['excess_daily']==50

def test_peak_can_exceed_budget_even_if_average_fits():
    row=load_payload('2026-10-15',500,30,9000,500,150,peak_daily=900)
    report=load_report([row],'2026-10-15')
    assert report['excess_daily']==0 and report['peak_excess']==550
    with pytest.raises(ValueError):load_payload('2026-10-15',500,30,9000,peak_daily=299)
