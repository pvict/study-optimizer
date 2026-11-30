from collections import Counter
from dataclasses import replace
from osler.exam_practice import correction_doses, schedule_corrections
from osler.study_models import AdaptiveProfile
from osler.mock_exams import MockExam, MockExams
from test_mock_schedule import configured


def test_first_pass_is_short_even_when_ordinary_blocks_are_large():
    states=[{'topic_id':k,'path':['Área',k],'total':total,'recommended_questions':45,
             'importance':i,'performance':{'observed':p}}
            for k,total,i,p in [('a',100,1,.4),('b',100,.01,.9),('c',1,.5,.5)]]
    errors=[{'topic_id':t['topic_id'],'path':t['path'],'errors':2} for t in states]
    doses={r['topic_id']:r for r in correction_doses(errors,states,20)}
    assert doses['a']['questions']==4
    assert doses['b']['questions']==2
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
    assert preview['rows'][0]['questions']<=4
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
