from dataclasses import replace
from copy import deepcopy

import pytest

from osler.rplus import RPlusSettings, RPlusService, schedule_slots, rank_candidates
from osler.study_models import AdaptiveProfile
from test_home_priorities import DAY,A,B,C,state,view,dataset


def test_schedule_is_optional_weekly_and_respects_capacity_and_protected_days():
    p=AdaptiveProfile(max_questions=120)
    s=RPlusSettings(sessions_per_week=2,questions=15,preferred_days=(1,3),daily_ceiling=150)
    settings={'2026-10-15':{'questions':140,'kind':'normal'},'2026-10-16':{'questions':120,'kind':'descanso'}}
    overrides={'2026-10-17':{'mode':'mock_reserved'},'2026-10-18':{'area_reserved':20}}
    rows=schedule_slots(s,DAY,p,settings,overrides,[],[],weeks=2)
    assert all(r['date']>='2026-10-19' for r in rows)
    assert len(rows)==2 and rows[0]['date']=='2026-10-20' and rows[1]['date']=='2026-10-22'
    assert not schedule_slots(replace(s,sessions_per_week=0),DAY,p,{}, {},[],[])
    assert len(schedule_slots(s,DAY,p,{}, {},[{'day':'2026-10-13'}],['2026-10-14'],weeks=1))==0


def test_schedule_respects_external_reservations_and_actual_workload():
    p=AdaptiveProfile(max_questions=120)
    s=RPlusSettings(sessions_per_week=1,questions=15,daily_ceiling=90,preferred_days=(3,))
    days={DAY:{'questions':50,'kind':'normal'}}
    overrides={DAY:{'recovery_reserved':30}}
    assert not schedule_slots(s,DAY,p,days,overrides,[],[],weeks=1)
    rows=schedule_slots(replace(s,daily_ceiling=100),DAY,p,days,overrides,[],[],weeks=1)
    assert rows==[{'date':DAY,'questions':15,'primary_load':80}]
    assert not schedule_slots(replace(s,daily_ceiling=100),DAY,p,days,overrides,[],[],weeks=1,today_load=90)


def test_real_exam_or_recorded_mock_date_cannot_receive_rplus():
    p=AdaptiveProfile(max_questions=40)
    s=RPlusSettings(sessions_per_week=1,questions=15,preferred_days=(3,))
    assert schedule_slots(s,DAY,p,{}, {},[],[],weeks=1,protected_days={DAY})[0]['date']!='2026-10-15'


def test_ranking_requires_overlap_specific_incidence_and_practiced_base():
    v=view([state('a',A,question_exposure=30),state('b',B,question_exposure=30),state('c',C,question_exposure=0)])
    table=dataset([{'path':A,'value':20},{'path':B,'value':10},{'path':C,'value':40}])
    sources=[{'path':A,'available':None,'references':[{'label':'prova'}]}, {'path':B,'available':4,'references':[]},
             {'path':C,'available':30,'references':[]}]
    before=deepcopy((v,table,sources))
    r=rank_candidates(v,[table],sources,[],DAY)
    assert [x['topic_id'] for x in r]==['a'] and r[0]['available'] is None
    assert (v,table,sources)==before
    v['states'][0]['performance']={'exact_n':20,'observed':.4}
    assert not rank_candidates(v,[table],sources,[],DAY)


def test_recent_rplus_contact_is_not_recommended_again():
    v=view([state('a',A,question_exposure=30)])
    sources=[{'path':A,'available':20,'references':[]}]
    table=dataset([{'path':A,'value':20}])
    assert not rank_candidates(v,[table],sources,[{'day':'2026-10-10','path':A,'questions':15,'correct':8}],DAY)


def test_results_are_separate_versioned_and_do_not_change_r1_plan(tmp_path,sample_pdf):
    from test_mock_schedule import configured
    from osler.mock_exams import MockExams
    service,topic=configured(tmp_path,sample_pdf)
    path=topic.qbank.path
    rplus=RPlusService(service)
    prior=service.store.events();mocks=MockExams(service.repository).events();old=service.overview(DAY)['plan']
    rplus.configure(RPlusSettings(sessions_per_week=1),service.agenda.token())
    rplus.set_source(path,20,'Banco filtrado manualmente',service.agenda.token())
    saved=rplus.save_result(path,DAY,15,9,'Banco R+',service.agenda.token(),result_id='rplus-test')
    assert saved['questions']==15 and saved['correct']==9
    assert len(rplus.results())==1
    with pytest.raises(ValueError):rplus.save_result(path,DAY,15,16,'R+',service.agenda.token())
    with pytest.raises(ValueError):rplus.save_result(path,DAY,15,9,'R+','token-obsoleto')
    updated=rplus.save_result(path,DAY,15,10,'Banco R+',service.agenda.token(),result_id='rplus-test',expected_version=1)
    assert updated['version']==2
    rplus.void_result('rplus-test',2,service.agenda.token())
    assert not rplus.results()
    assert service.store.events()==prior and MockExams(service.repository).events()==mocks
    new=service.overview(DAY)['plan']
    assert [(i['topic_id'],i['questions']) for i in new['items']]==[(i['topic_id'],i['questions']) for i in old['items']]
    assert new['target_questions']==old['target_questions'] and new['done_questions']==old['done_questions']


def test_same_day_configuration_and_availability_can_be_restored(tmp_path,sample_pdf):
    from test_mock_schedule import configured
    service,topic=configured(tmp_path,sample_pdf);rplus=RPlusService(service);path=topic.qbank.path
    for freq in (1,0,1):rplus.configure(RPlusSettings(sessions_per_week=freq),service.agenda.token())
    assert rplus.settings().sessions_per_week==1
    assert len([r for r in rplus._records() if r['kind']=='rplus.settings'])==3
    for count in (15,0,15):rplus.set_source(path,count,'Banco R+',service.agenda.token())
    assert rplus.sources(service.overview(DAY)['states'])[0]['available']==15


def test_historical_result_can_be_corrected_if_topic_left_catalog(tmp_path,sample_pdf,monkeypatch):
    from test_mock_schedule import configured
    service,topic=configured(tmp_path,sample_pdf);rplus=RPlusService(service);path=topic.qbank.path
    row=rplus.save_result(path,DAY,15,9,'Banco R+',service.agenda.token())
    monkeypatch.setattr(service,'catalog',lambda *args,**kwargs:([],{}))
    edited=rplus.save_result(path,DAY,15,11,'Banco R+',service.agenda.token(),result_id=row['result_id'],expected_version=1)
    assert edited['correct']==11 and edited['path']==path and edited['version']==2
    with pytest.raises(ValueError,match='catálogo'):
        rplus.save_result(['Outra área','Outro tema'],DAY,15,10,'Banco R+',service.agenda.token(),result_id=row['result_id'],expected_version=2)


def test_rplus_ui_configure_and_record_separately(tmp_path,sample_pdf,monkeypatch):
    from test_mock_schedule import configured
    from streamlit.testing.v1 import AppTest
    from ui_actions import confirm_action
    service,_=configured(tmp_path,sample_pdf)
    monkeypatch.setenv('RPLUS_TEST_ROOT',str(service.repository.root))
    app=AppTest.from_string('''
import os
from osler.storage import Repository
from osler.adaptive_service import AdaptiveService
from osler.rplus_ui import render_rplus
render_rplus(AdaptiveService(Repository(os.environ['RPLUS_TEST_ROOT'])))
''',default_timeout=60).run()
    assert not app.exception
    app.selectbox(key='rplus_frequency').set_value(1)
    app.button(key='rplus_settings_submit').click().run();confirm_action(app)
    assert not app.exception and RPlusService(service).settings().sessions_per_week==1
    app.number_input(key='rplus_result_correct').set_value(9)
    app.text_input(key='rplus_result_source').set_value('Banco R+ de teste')
    app.button(key='rplus_result_submit').click().run();confirm_action(app)
    assert not app.exception and len(RPlusService(service).results())==1
    assert not service.store.events()


def test_home_and_calendar_show_only_the_scheduled_extra_on_the_correct_day(tmp_path,sample_pdf,monkeypatch,project_root):
    from osler.guide import GuideSettings
    from osler.study_models import StudyEntry
    from test_mock_schedule import configured
    from streamlit.testing.v1 import AppTest
    service,topic=configured(tmp_path,sample_pdf);path=topic.qbank.path
    record=service.guide.settings()
    service.guide.store.save_settings(GuideSettings(institutions=['USP']),record['id'])
    service.guide.store.save_dataset({'observed_date':'2026-10-14','unit':'questoes','institutions':['USP'],
                                      'rows':[{'path':path,'value':10,'band':'alta'}]})
    service.save_entry(StudyEntry(path,'2026-10-14',20,correct=18),'r1-before')
    rplus=RPlusService(service);rplus.set_source(path,20,'Banco R+',service.agenda.token())
    rplus.configure(RPlusSettings(sessions_per_week=1,preferred_days=(3,)),service.agenda.token())
    v=service.overview(DAY);proposed=rplus.plan(v,weeks=1)
    assert proposed[0]['date']==DAY and proposed[0]['questions']==15
    assert rplus.plan(v,only_day='2026-10-16')==[]
    monkeypatch.setenv('OSLER_DATA_DIR',str(tmp_path))
    app=AppTest.from_file(str(project_root/'app.py'),default_timeout=60).run()
    assert not app.exception and app.button(key='rplus_today_record').label=='Registrar treino R+'
    app.button(key='rplus_today_record').click().run()
    assert not app.exception and app.session_state['mock_sections']=='Treino R+'
    app.button(key='nav_calendar').click().run()
    assert not app.exception and any('R+ · 15 questões extras' in c.value for c in app.caption)
    v=service.overview(DAY)
    service.remember_day(v)
    service.save_entry(StudyEntry(path,DAY,160,130),'r1-overage')
    v=service.overview(DAY)
    assert rplus.plan(v,weeks=1)==proposed
    assert rplus.plan(v,weeks=1,only_day=DAY)==proposed
    rplus.save_result(path,DAY,15,10,'Banco R+',service.agenda.token())
    assert not rplus.plan(service.overview(DAY),weeks=1)
