from collections import Counter
from dataclasses import replace
from osler.exam_practice import correction_doses, schedule_corrections
from osler.study_models import AdaptiveProfile
from osler.mock_exams import MockExam, MockExams
from test_mock_schedule import configured


def test_first_pass_is_representative_even_when_ordinary_blocks_are_large():
    states=[{'topic_id':k,'path':['Área',k],'total':total,'recommended_questions':45,
             'importance':i,'performance':{'observed':p}}
            for k,total,i,p in [('a',100,1,.4),('b',100,.01,.9),('c',1,.5,.5)]]
    errors=[{'topic_id':t['topic_id'],'path':t['path'],'errors':2} for t in states]
    doses={r['topic_id']:r for r in correction_doses(errors,states,20)}
    assert doses['a']['questions']==14
    assert 8<=doses['b']['questions']<doses['a']['questions']
    assert doses['c']['questions']==1


def test_flexible_backlog_does_not_delay_mini_corrections_and_new_slots_are_reserved():
    p=AdaptiveProfile(max_questions=50,max_topics=6,new_share=.5,minimum_new_share=.4,exam_date='2026-11-30')
    doses=[{'topic_id':str(i),'path':['A',str(i)],'questions':4,'weight':1} for i in range(12)]
    old=[{'topic_id':'old'+str(i),'path':['A','Old'+str(i)],'date':'2026-10-16','remaining':50,
          'automatic_replan':True,'new_topic':False} for i in range(8)]
    rows,left=schedule_corrections(doses,p,'2026-10-16',30,{}, {'rows':old,'overrides':{}},{})
    assert not left
    assert rows[0]['date']=='2026-10-16'
    counts=Counter(r['date'] for r in rows)
    assert max(counts.values())<=4
    assert len(counts)<=4


def test_multiple_results_share_single_topic_and_retain_both_sources(tmp_path,sample_pdf):
    service,topic=configured(tmp_path,sample_pdf)
    path=topic.qbank.path
    first=MockExams(service.repository).save(MockExam('2026-10-14',20,15,name='Prova'))
    second=MockExams(service.repository).save(MockExam('2026-10-15',20,15,name='Treino'))
    for row in (first,second):
        service.save_mock_errors(row['exam_key'],row['version'],[{'path':path,'errors':2}],0,service.agenda.token())
    preview=service.preview_mock_corrections([first['exam_key'],second['exam_key']],'2026-10-16',30)
    assert len(preview['rows'])==1 and preview['rows'][0]['errors']==4
    assert set(preview['rows'][0]['source_exam_keys'])=={first['exam_key'],second['exam_key']}
    assert 8<=preview['rows'][0]['questions']<=14
    service.apply_mock_correction(preview)
    for row in (first,second):
        assert service.correction_schedule(row['exam_key'])['id']
        assert service.mock_errors(row['exam_key'])['errors'][0]['errors']==2
    active=service.agenda.active([],'2026-10-16')['rows']
    assert len([r for r in active if r.get('correction')])==1


def test_second_preview_does_not_duplicate_completed_reinforcement(tmp_path,sample_pdf):
    from osler.study_models import StudyEntry
    service,topic=configured(tmp_path,sample_pdf)
    row=MockExams(service.repository).save(MockExam('2026-10-14',20,15))
    service.save_mock_errors(row['exam_key'],1,[{'path':topic.qbank.path,'errors':1}],0,service.agenda.token())
    preview=service.preview_mock_correction(row['exam_key'],'2026-10-15',30)
    service.apply_mock_correction(preview)
    q=preview['rows'][0]['questions']
    service.save_entry(StudyEntry(topic.qbank.path,'2026-10-15',q,correct=q,mode='novas'),'completed-correction')
    second=service.preview_mock_correction(row['exam_key'],'2026-10-15',30)
    assert not second['rows']


def test_missed_short_corrections_cannot_consume_new_topic_floor_at_runtime():
    from osler.adaptive_planning import allocate_day
    from test_new_floor_guidance import scenario
    from osler.exam_practice import CORRECTION_POLICY
    states,p,args=scenario(questions=30,slots=4,minimum=.4)
    p=replace(p,review_strategy='balanced_v2')
    args['reservations']=[{**args['reservations'][0],'manual_date':False,'correction':True,
                           'reinforcement_policy':CORRECTION_POLICY,'questions':30,'remaining':30}]
    plan=allocate_day(states,p,**args)
    assert sum(r['questions'] for r in plan['items'] if r.get('correction'))<=18
    assert plan['distribution']['planned_new']>=12
    assert plan['questions']<=30


def test_unknown_error_count_stays_unknown_but_contributes_priority(tmp_path,sample_pdf):
    service,topic=configured(tmp_path,sample_pdf)
    row=MockExams(service.repository).save(MockExam('2026-10-14',20,15))
    service.save_mock_errors(row['exam_key'],1,[{'path':topic.qbank.path,'errors':None}],0,service.agenda.token())
    preview=service.preview_mock_correction(row['exam_key'],'2026-10-15',30)
    dose=preview['rows'][0]
    assert dose['errors'] is None and dose['known_errors']==0
    assert dose['unknown_error_results']==1 and dose['questions']>0


def test_completed_correction_credits_daily_cap(tmp_path,sample_pdf):
    from osler.study_models import StudyEntry
    service,topic=configured(tmp_path,sample_pdf)
    row=MockExams(service.repository).save(MockExam('2026-10-14',20,15))
    service.save_mock_errors(row['exam_key'],1,[{'path':topic.qbank.path,'errors':1}],0,service.agenda.token())
    preview=service.preview_mock_correction(row['exam_key'],'2026-10-15',30)
    service.apply_mock_correction(preview)
    q=preview['rows'][0]['questions']
    service.save_entry(StudyEntry(topic.qbank.path,'2026-10-15',q+2,correct=q+2,mode='novas'),'completed-correction')
    assert service.overview('2026-10-15')['agenda']['correction_done_today']==q
    assert service.overview('2026-10-16')['agenda']['correction_done_today']==0


def test_feedback_schedule_respects_protected_days_and_is_not_question_volume(tmp_path,sample_pdf):
    from osler.mock_feedback import pending_feedback
    service,topic=configured(tmp_path,sample_pdf)
    row=MockExams(service.repository).save(MockExam('2026-10-14',20,15))
    service.save_mock_errors(row['exam_key'],1,[{'path':topic.qbank.path,'errors':3}],0,service.agenda.token())
    preview=service.preview_mock_correction(row['exam_key'],'2026-10-15',30)
    assert len(preview['feedback_rows'])==1 and preview['feedback_rows'][0]['errors']==3
    assert preview['feedback_rows'][0]['date']=='2026-10-15'
    service.apply_mock_correction(preview)
    events=service.store.events()
    tasks=pending_feedback(service.agenda.records(),MockExams(service.repository).active(),'2026-10-15')
    service.complete_mock_feedback([tasks[0]['feedback_id']],service.agenda.token())
    assert not pending_feedback(service.agenda.records(),MockExams(service.repository).active(),'2026-10-15')
    assert not service.preview_mock_correction(row['exam_key'],'2026-10-15',30)['feedback_rows']
    assert service.store.events()==events


def test_good_current_contact_supersedes_old_flexible_balance_without_changing_history(tmp_path,sample_pdf):
    from osler.study_models import StudyEntry
    service,topic=configured(tmp_path,sample_pdf)
    profile=service.store.profile()
    service.store.save_profile(replace(AdaptiveProfile(**profile['profile']),review_strategy='balanced_v2',return_mode='theme'),profile['id'])
    day='2026-10-15'; path=topic.qbank.path
    cat,_=service.catalog(day); tid=next(t['topic_id'] for t in cat if t['path']==path)
    record={'kind':'reschedule.apply','mode':'balanced','created_day':day,'cutoff':0,'selected':[tid],
            'rows':[{'topic_id':tid,'path':path,'questions':35,'date':day,'original_due':'2026-10-01','new_topic':False}]}
    service.agenda.append(record,service.agenda.token())
    service.save_entry(StudyEntry(path,day,20,18,mode='novas',confident_correct=16),'actual')
    records=service.agenda.records()
    view=service.overview(day)
    assert next(t for t in view['states'] if t['topic_id']==tid)['strong_recent_transfer']
    assert not any(r['topic_id']==tid for r in view['agenda']['rows'])
    # O saldo anterior não volta depois que o resultado deixa de ser recente.
    assert not any(r['topic_id']==tid for r in service.overview('2026-11-10')['agenda']['rows'])
    assert any(r['topic_id']==tid for r in service.agenda.active(view['sessions'],day)['rows'])
    assert service.agenda.records()==records


def test_explicit_manual_reservation_is_not_discarded_by_good_contact(tmp_path,sample_pdf):
    from osler.study_models import StudyEntry
    service,topic=configured(tmp_path,sample_pdf)
    profile=service.store.profile()
    service.store.save_profile(replace(AdaptiveProfile(**profile['profile']),review_strategy='balanced_v2',return_mode='theme'),profile['id'])
    day='2026-10-15'; path=topic.qbank.path
    cat,_=service.catalog(day); tid=next(t['topic_id'] for t in cat if t['path']==path)
    service.agenda.append({'kind':'reschedule.apply','mode':'custom','created_day':day,'cutoff':0,'selected':[tid],
      'rows':[{'topic_id':tid,'path':path,'questions':35,'date':day,'original_due':day,'new_topic':False}]},service.agenda.token())
    service.save_entry(StudyEntry(path,day,20,18,mode='novas'),'actual')
    assert any(r['topic_id']==tid and r['remaining']==15 for r in service.overview(day)['agenda']['rows'])


def test_larger_exam_corrections_leave_capacity_for_another_due_high_incidence_error():
    from osler.adaptive_planning import allocate_day
    from osler.exam_practice import CORRECTION_POLICY
    from test_new_floor_guidance import scenario
    states,p,args=scenario(questions=50,slots=6,minimum=.4,competing_review=True)
    p=replace(p,review_strategy='balanced_v2')
    states=[{**t,'review_committed':True,'next_review':args['as_of'],'theme_review_due':args['as_of'],
             'incidence_strength':.8,'low_objective_accuracy':True,'evidence_priority':'urgente',
             'recommended_questions':12,'theme_recommended_questions':12} if t['topic_id']=='R3' else t for t in states]
    args['reservations']=[{**r,'manual_date':False,'correction':True,'reinforcement_policy':CORRECTION_POLICY,
                          'questions':14,'remaining':14} for r in args['reservations']]
    plan=allocate_day(states,p,**args)
    assert plan['distribution']['planned_new']>=20
    assert sum(i['questions'] for i in plan['items'] if i.get('correction'))<=20
    assert next(i for i in plan['items'] if i['topic_id']=='R3')['questions']>=10
    assert plan['questions']<=50


def test_weak_first_reinforcement_reopens_risk_even_after_high_historical_accuracy():
    from test_balanced_reviews import block,state,profile
    p=profile(return_mode='theme')
    before=[block('2026-10-01',n=40,correct=40,confident=40),
            block('2026-10-15',n=40,correct=40,confident=40)]
    weak=block('2026-10-20',n=8,correct=3,confident=3)
    t=state(before+[weak],'2026-10-21',p)
    assert t['learning_state']!='dominado' and t['evidence_priority']=='urgente'
    assert t['theme_recommended_questions']>8
    assert t['review_interval_days']<=3


def test_weak_measured_contact_recalculates_instead_of_resurrecting_old_balance(tmp_path,sample_pdf):
    from osler.study_models import StudyEntry
    service,topic=configured(tmp_path,sample_pdf)
    profile=service.store.profile()
    service.store.save_profile(replace(AdaptiveProfile(**profile['profile']),review_strategy='balanced_v2',return_mode='theme'),profile['id'])
    day='2026-10-15'; path=topic.qbank.path
    cat,_=service.catalog(day);tid=next(t['topic_id'] for t in cat if t['path']==path)
    service.agenda.append({'kind':'reschedule.apply','mode':'balanced','created_day':day,'cutoff':0,'selected':[tid],
      'rows':[{'topic_id':tid,'path':path,'questions':35,'date':day,'original_due':day,'new_topic':False}]},service.agenda.token())
    service.save_entry(StudyEntry(path,day,20,8,mode='novas'),'actual-weak')
    v=service.overview(day)
    assert not any(r['topic_id']==tid for r in v['agenda']['rows'])
    t=next(t for t in v['states'] if t['topic_id']==tid)
    assert t['review_interval_days']<=3 and t['theme_recommended_questions']>20

def test_compact_reinforcement_interleaves_recent_severe_and_old_without_losing_sources():
    states=[{'topic_id':str(i),'path':['Área',str(i)],'total':80,'importance':.01 if i<4 else .8,
             'performance':{'mean':.5},'target_accuracy':90} for i in range(8)]
    errors=[{'topic_id':s['topic_id'],'path':s['path'],'errors':1,'fresh_severe':i<4,
             'source_exam_keys':['recent'] if i<4 else ['old']} for i,s in enumerate(states)]
    doses=correction_doses(errors,states,6,compact=True)
    assert len(doses)==8 and all(6<=r['questions']<=10 for r in doses)
    assert [r['fresh_severe'] for r in doses[:3]]==[True,True,False]
    assert {r['topic_id'] for r in doses}=={s['topic_id'] for s in states}
    assert sum(r['questions'] for r in doses)<sum(r['questions'] for r in correction_doses(errors,states,10))

def test_compact_profile_uses_managed_policy_for_both_full_exams_and_area_training(tmp_path,sample_pdf):
    from osler.study_models import AdaptiveProfile
    from osler.exam_practice import COVERAGE_CORRECTION_POLICY
    service,topic=configured(tmp_path,sample_pdf)
    profile=service.store.profile()
    p=replace(AdaptiveProfile(**profile['configured_profile']),review_strategy='balanced_v2',min_block=6,max_topics=8)
    service.store.save_profile(p,profile['id'])
    result=MockExams(service.repository).save(MockExam('2026-10-14',20,8,name='Treino diagnóstico'))
    service.save_mock_errors(result['exam_key'],1,[{'path':topic.qbank.path,'errors':2}],0,service.agenda.token())
    preview=service.preview_mock_correction(result['exam_key'],'2026-10-16',30)
    assert preview['policy']==COVERAGE_CORRECTION_POLICY
    assert preview['rows'][0]['fresh_severe']
    assert preview['rows'][0]['questions']<=10
    service.apply_mock_correction(preview)
    assert service.correction_schedule(result['exam_key'])['policy']==COVERAGE_CORRECTION_POLICY
