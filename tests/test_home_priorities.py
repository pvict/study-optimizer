"""Home priorities: only observed result records, exact themes and free daily capacity."""
from copy import deepcopy

import pytest

from osler import home_priorities as home

DAY='2026-10-15'
A=['Clínica Médica','Cardiologia','Arritmia']
B=['Clínica Médica','Pneumologia','Arritmia']
C=['Pediatria','Infecções']


def state(key,path,**values):
    return {'topic_id':key,'path':path,'priority':'normal','score':.2,'importance':.5,
            'status':'diagnostico','recorded_attempts':5,'answered_pdf':5,'last_contact':None,
            'review_interval_days':7,'next_review':None,'performance':{},'review_committed':False,
            'recommended_questions':12,'minimum_block':10,'total':40,**values}


def view(states):
    return {'date':DAY,'planning_token':'token','profile':{'min_block':10,'max_topics':3,'institution_weights':{'USP':1}},
            'plan':{'kind':'normal','target_questions':40,'questions':20,'done_questions':10,
                    'items':[],'distribution':{'target_new':20,'target_reviews':20,'done_new':5,'done_reviews':5,
                                                'done_unclassified':0,'planned_new':10,'planned_reviews':10},
                    'routine_override':{},'effective_profile':{'max_topics':3}},
            'states':states,'planning_states':states,'day':{'settings':{'extra_topics':[]}},
            'agenda':{'active':[],'rows':[]},'sessions':[]}


def result(key,day='2026-10-12',practice=None,topics=None,version=1,**values):
    return {'exam_key':key,'version':version,'action':'save',
            'exam':{'day':day,'practice_id':practice,'questions':40,'correct':30,'topics':topics or [],**values}}


def error(path,questions,correct):
    return {'path':path,'questions':questions,'correct':correct}


def annotation(key,rows,version=1):
    return {'kind':'mock.errors','exam_key':key,'created_day':DAY,'exam_version':version,'errors':rows}


def dataset(rows):
    return {'id':1,'observed_date':'2026-10-14','institutions':['USP'],'unit':'questoes','rows':rows}


def test_recurring_errors_count_distinct_results_and_do_not_mix_homonyms_or_record_types():
    v=view([state('a',A),state('b',B),state('c',C)])
    results=[result('full',topics=[error(A,8,6),error(B,5,4)]),
             result('area',practice='train',topics=[error(A,10,8)]),
             result('future',day='2026-10-16',topics=[error(A,20,5)]),
             result('voided',topics=[error(B,10,1)])|{'action':'void'}]
    records=[annotation('full',[{'path':A,'errors':3}]),annotation('area',[{'path':A,'errors':None}])]
    snapshot=deepcopy((v,results,records)); rows=home.priorities(v,[],results,records)
    assert len(rows)==1 and rows[0]['topic_id']=='a'
    assert rows[0]['full_results']==1 and rows[0]['area_results']==1
    assert rows[0]['known_errors']==3 and rows[0]['unknown_error_results']==1
    assert (v,results,records)==snapshot


def test_current_exam_detail_survives_stale_annotation_without_adding_stale_error():
    v=view([state('a',A),state('b',B)])
    results=[result('full',topics=[error(A,8,6)],version=2),result('area',practice='train',topics=[error(A,10,8)])]
    rows=home.priorities(v,[],results,[annotation('full',[{'path':B,'errors':5}])])
    assert rows[0]['topic_id']=='a' and rows[0]['known_errors']==4 and rows[0]['unknown_error_results']==0


def test_high_incidence_low_practice_requires_specific_incidence_and_is_visible_with_repeated_errors():
    v=view([state('a',A),state('b',B,incidence_strength=.95,limited_practice=True),
            state('c',C,incidence_strength=.95,limited_practice=True)])
    results=[result('1',topics=[error(A,8,6)]),result('2',practice='train',topics=[error(A,10,8)])]
    tables=[dataset([{'path':B,'value':10},{'path':[C[0]],'value':100}])]
    rows=home.priorities(v,tables,results,[])
    assert [r['topic_id'] for r in rows]==['a','b']
    assert rows[1]['incidence_low_practice'] and rows[1]['incidences'][0]['value']==10


def test_recovery_requires_spaced_evidence_even_with_a_95_percent_goal():
    v=view([state('a',A)])
    v['profile']['target_accuracy']=95
    exams=[result('case',day='2026-10-04',topics=[error(A,8,5)])]
    assert home.priorities(v,[],exams,[])[0]['topic_id']=='a'
    v['sessions']=[{'session_id':'followup','entry':{'day':'2026-10-14','path':A,'kind':'bloco',
                                                      'mode':'novas','questions':25,'correct':22}}]
    after=home.priority_analysis(v,[],exams,[])
    assert after['highlights'] and after['errors'][0]['improved'] and not after['errors'][0]['recovered']
    v['sessions'].append({'session_id':'first-followup','entry':{'day':'2026-10-06','path':A,'kind':'bloco',
                                                               'mode':'novas','questions':10,'correct':9}})
    after=home.priority_analysis(v,[],exams,[])
    assert after['highlights']==[]
    saved_error,=after['errors']
    assert saved_error['recovered'] and saved_error['known_errors']==3
    assert saved_error['post_error_correct']==31 and saved_error['post_error_questions']==35


def test_free_capacity_respects_quota_completed_grouped_and_pending_reservations():
    v=view([state('a',A,status='sem_registro',is_new_for_day=True),state('b',B)])
    target=v['states'][0]; assert home.block_offer(v,target)['questions']==0 # only 5 new questions remain, below block minimum
    v['plan']['distribution']['planned_new']=5
    assert home.block_offer(v,target)['questions']==10
    v['plan']['items']=[{'topic_id':'parent','path':A[:-1]}]
    assert home.block_offer(v,target)['status']=='planejado'
    v['plan']['items']=[]; v['agenda']['rows']=[{'topic_id':'a','path':A,'date':'2026-10-20','remaining':10,'correction':True}]
    assert home.block_offer(v,target)['status']=='reservado'
    v['agenda']['rows']=[];v['sessions']=[{'entry':{'day':DAY,'kind':'bloco','path':A,'questions':1}}]
    assert home.block_offer(v,target)['status']=='feito'
    v['sessions']=[];v['plan']['routine_override']['mode']='mock_day'
    assert home.block_offer(v,target)['questions']==0


def test_priority_offers_do_not_increase_workload_on_protected_or_full_days():
    v=view([state('a',A,status='sem_registro',is_new_for_day=True)])
    target=v['states'][0];v['plan']['distribution']['planned_new']=0
    v['plan']['questions']=30
    assert home.block_offer(v,target)['questions']==0
    v['plan']['questions']=0; v['plan']['kind']='descanso'
    assert home.block_offer(v,target)['questions']==0


def test_reservation_keeps_actual_daily_target_and_study_history(tmp_path,sample_pdf):
    from test_mock_schedule import configured
    from osler.study_models import StudyEntry
    from osler.mock_exams import MockExam,MockExams
    service,topic=configured(tmp_path,sample_pdf)
    path=topic.qbank.path
    service.save_entry(StudyEntry(path,'2026-10-09',30,correct=30),'before')
    mocks=MockExams(service.repository)
    mocks.save(MockExam('2026-10-10',40,30,topics=[error(path,8,6)]))
    mocks.save(MockExam('2026-10-13',40,30,topics=[error(path,5,3)]))
    before=service.overview(DAY)
    # Persisted current-plan proposal is what Home uses.
    service.remember_day(before);before=service.overview(DAY)
    candidates=home.priorities(before,service.guide.datasets(),mocks.active(),service.agenda.records())
    target=candidates[0];offer=home.block_offer(before,target)
    assert offer['questions']>=10
    events=service.store.events(); old_mocks=mocks.events()
    home.reserve_block(service,before,target,offer['questions'])
    after=service.overview(DAY)
    assert after['plan']['target_questions']==before['plan']['target_questions']==40
    assert after['plan']['questions']+after['plan']['done_questions']<=40
    assert next(i for i in after['plan']['items'] if i['topic_id']==target['topic_id'])['questions']==offer['questions']
    assert home.block_offer(after,target)['status']=='planejado'
    assert service.store.events()==events and mocks.events()==old_mocks
    with pytest.raises(ValueError,match='plano mudou'):
        home.reserve_block(service,before,target,offer['questions'])



def test_home_shows_recurring_evidence_and_confirms_a_block_within_the_same_goal(tmp_path,project_root,monkeypatch,sample_pdf):
    from test_mock_schedule import configured
    from osler.study_models import StudyEntry
    from osler.mock_exams import MockExam,MockExams
    from streamlit.testing.v1 import AppTest
    from ui_actions import confirm_action
    service,topic=configured(tmp_path,sample_pdf)
    path=topic.qbank.path
    service.save_entry(StudyEntry(path,'2026-10-09',30,correct=30),'before')
    mocks=MockExams(service.repository)
    mocks.save(MockExam('2026-10-10',40,30,topics=[error(path,8,6)]))
    mocks.save(MockExam('2026-10-13',40,30,topics=[error(path,5,3)]))
    monkeypatch.setenv('OSLER_DATA_DIR',str(tmp_path))
    app=AppTest.from_file(str(project_root/'app.py'),default_timeout=60).run()
    assert not app.exception
    assert app.subheader[0].value=='Prioridades para as provas'
    assert app.button(key='home_priority_toggle').label=='Mostrar mais'
    assert not any('2 simulados completos' in c.value for c in app.caption)
    assert not any(b.key and b.key.startswith('home_priority_add_') for b in app.button)
    app.button(key='home_priority_toggle').click().run()
    assert app.button(key='home_priority_toggle').label=='Mostrar menos'
    assert not any('2 simulados completos' in h.value for h in app.get('html'))
    details=next(b.key for b in app.button if b.key.startswith('home_priority_stats_'))
    app.button(key=details).click().run()
    assert any('2 simulados completos' in h.value and '4 erros' in h.value for h in app.get('html'))
    assert not service.overview(DAY)['agenda']['rows']
    add=next(b for b in app.button if b.key.startswith('home_priority_add_'))
    add.click().run();assert not service.overview(DAY)['agenda']['rows']
    confirm_action(app)
    assert not app.exception
    after=service.overview(DAY)
    assert after['plan']['target_questions']==40 and after['agenda']['rows']
    assert not any(b.key and b.key.startswith('home_priority_add_') for b in app.button)
    assert any('Já nos blocos de hoje' in h.value for h in app.get('html'))
    app.button(key='home_priority_toggle').click().run()
    assert not any('Já nos blocos de hoje' in h.value for h in app.get('html'))
    assert app.button(key='home_priority_toggle').label=='Mostrar mais'
    app.button(key='home_priority_toggle').click().run()
    app.button(key='home_priority_attention').click().run()
    assert not app.exception and app.title[0].value=='Temas em atenção'


def test_home_correction_reminders_require_real_due_results_without_existing_plan():
    from osler.bento_day_ui import _corrections_due_today
    base={'source_day':'2026-10-10','date':'2026-10-14','name':'Prova','exam_key':'a',
          'needs_details':True,'stale':False}
    rows=[base,
          {**base,'exam_key':'b','date':DAY},
          {**base,'exam_key':'covered','needs_details':False},
          {**base,'exam_key':'stale','needs_details':False,'stale':True},
          {**base,'exam_key':'future','date':'2026-10-16'},
          {**base,'exam_key':'future-result','source_day':'2026-10-16'},
          {**base,'exam_key':None}]
    assert {r['exam_key'] for r in _corrections_due_today(rows,DAY)}=={'a','b','stale'}

def test_incident_unseen_fallback_does_not_label_low_incidence_as_high():
    v=view([state('a',A,question_exposure=0,incidence_strength=.2),
            state('b',B,question_exposure=0,incidence_strength=.1)])
    tables=[dataset([{'path':A,'value':12},{'path':B,'value':2}])]
    a=home.priority_analysis(v,tables,[],[])
    assert a['coverage']['high_incidence_low_practice']==0
    assert a['coverage']['incident_unpracticed']==2
    assert {r['topic_id'] for r in a['highlights']}=={'a','b'}
    assert all(r['incidence_gap'] and not r['incidence_low_practice'] for r in a['highlights'])
