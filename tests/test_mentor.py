from osler.mentor import weekly_window, exam_readiness, checkin_payload, latest_checkin, study_recommendations
import pytest
from osler.goal_risk import measure

def session(day,n,correct=None,mode='novas',kind='bloco',key='a'):
    return {'session_id':key,'entry':{'day':day,'questions':n,'correct':correct,'mode':mode,'kind':kind,'minutes':None}}

def mock(day,n,correct,practice=None,**kw):
    return {'exam_key':day+str(practice),'exam':{'day':day,'questions':n,'correct':correct,'practice_id':practice,
        'name':'Prova','institution':'UNESP','target_id':'u','conditions':'realista','unseen_questions':True,**kw}}

def test_complete_weeks_separate_modes_and_never_double_count():
    sessions=[session('2026-11-23',20,15),session('2026-11-29',10,None),session('2026-11-28',8,8,'repetidas'),
              session('2026-11-25',40,40,key='mock-converted'),session('2026-11-30',100,100),
              session('2026-11-22',100,100),session('2026-11-24',99,99,kind='acumulado')]
    results=[mock('2026-11-29',96,70),mock('2026-11-25',20,10,'area-123')]
    w=weekly_window('2026-11-30',sessions,results,[{'day':'2026-11-28','covered':10,'repeats':5},{'day':'2026-11-28','covered':999,'repeats':0,'voided':True}])
    assert (w['start'],w['end'])==('2026-11-23','2026-11-29')
    assert w['topic_questions']==38 and w['new_questions']==30
    assert w['new_exact']['n']==20 and w['new_exact']['correct']==15
    assert w['mock_questions']==96 and w['area_questions']==20 and w['total_questions']==154
    assert w['card_responses']==15 and w['timed_blocks']==0

def test_readiness_never_compares_area_or_unsuitable_mock_to_cutoff():
    targets=[{'target_id':'u','target':{'institution':'UNESP','exam_date':'2027-11-30','score_basis':'percentual_objetivo',
                                       'cutoff_score':85,'max_score':100,'cutoff_source':'Edital'}}]
    results=[mock('2026-11-15',100,77,conditions='nao_realista'),
             mock('2026-11-18',100,89),mock('2026-11-29',20,20,'area-xyz'),
             mock('2026-12-01',100,100)]
    report=exam_readiness('2026-11-30',results,targets,90)
    assert report['full']['n']==200 and report['full']['correct']==166
    assert report['targets'][0]['latest']['day']=='2026-11-18'
    assert report['targets'][0]['comparable']['day']=='2026-11-18'
    assert report['targets'][0]['gap_pp']==4
    assert report['admission_probability'] is None
    unsuitable=exam_readiness('2026-11-30',results[:1],targets,90)['targets'][0]
    assert unsuitable['comparable'] is None and unsuitable['gap_pp'] is None

def test_weekly_checkin_validation_and_expiration():
    row=checkin_payload('2026-11-30',180,300,20)
    assert row['kind']=='mentor.checkin' and row['end']=='2026-11-29'
    assert latest_checkin([row],'2026-11-30')['question_share']==.36
    assert latest_checkin([row],'2026-12-08')['stale']
    assert latest_checkin([row],'2026-11-29') is None
    with pytest.raises(ValueError):checkin_payload('2026-11-30',-1,0,0)
    with pytest.raises(ValueError):checkin_payload('2026-11-30',10081,0,0)
    assert latest_checkin([checkin_payload('2026-11-30',0,0,0)],'2026-11-30')['question_share'] is None

def test_recommendations_distinguish_unmeasured_time_and_prioritize_correction():
    coverage={'high_incidence_low_practice':3,'incident_unpracticed':2}
    areas=[{'area':'Clínica Médica','questions':96,'correct':64}]
    report=study_recommendations({'feedback_count':4,'reinforcement_questions':20,'overdue_feedback':2},areas,coverage,None,{'topic_questions':20}, {'target_questions':50})
    assert report[0]['id']=='feedback'
    assert any(r['id']=='measure_time' for r in report)
    measured=latest_checkin([checkin_payload('2026-11-30',60,300,0)],'2026-11-30')
    assert any(r['id']=='balance' for r in study_recommendations({},[],{},measured,{'topic_questions':20},{'target_questions':50}))


def test_feedback_pending_details_and_training_stays_separate():
    from osler.mentor import area_training_summary, study_recommendations
    m=mock('2026-11-29',20,11,'area-test',areas=[{'area':'Pediatria','questions':20,'correct':11}])
    f=mock('2026-11-28',96,70,areas=[{'area':'Pediatria','questions':20,'correct':18}])
    assert area_training_summary('2026-11-30',[m,f])==[{'area':'Pediatria','n':20,'correct':11,'accuracy_pct':55.0,'wilson95':measure(11,20)['wilson95'],'trainings':1}]
    actions=study_recommendations({'unplanned_corrections':2},[],{},None,{'topic_questions':82},{'target_questions':50},previous={'topic_questions':211})
    assert actions[0]['id']=='feedback_details'
    assert any(r['id']=='volume_drop' for r in actions)

def test_checkin_preserves_edit_history():
    first=checkin_payload('2026-11-30',180,300,20,previous_id=None)
    second=checkin_payload('2026-11-30',120,300,20,previous_id=1)
    third=checkin_payload('2026-11-30',180,300,20,previous_id=2)
    assert first!=third and second!=third


def test_checkin_history_uses_latest_version_per_period_with_no_future_entries():
    from osler.mentor import checkin_history
    items=[checkin_payload('2026-11-23',100,200,0),checkin_payload('2026-11-30',180,300,20),
           checkin_payload('2026-11-30',300,100,0),checkin_payload('2026-12-07',400,80,0)]
    history=checkin_history(items,'2026-11-30')
    assert [r['end'] for r in history]==['2026-11-29','2026-11-22']
    assert history[0]['question_share']==.75
