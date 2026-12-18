from osler.study_models import StudyEntry
from test_daily_excess import configured
from osler.error_cards_service import ErrorCardsService
from osler.recovery import RecoveryService
from osler.adaptive_service import AdaptiveService
from osler.storage import Repository
from test_error_cards import node
from osler.planner_service import today_local


def test_completed_blocks_do_not_refill_daily_plan(tmp_path,monkeypatch):
    s=configured(tmp_path,monkeypatch)
    day=today_local().isoformat()
    s.configure_day(day,50,'normal',0)
    initial=s.overview(day)
    s.remember_day(initial)
    original={i['topic_id'] for i in initial['plan']['items']}
    for k,item in enumerate(initial['plan']['items']):
        s.save_entry(StudyEntry(item['path'],day,item['questions'],0),f'block-{k}')
        after=s.overview(day)
        assert {i['topic_id'] for i in after['plan']['items']} <= original
        assert after['plan']['questions']+after['plan']['done_questions'] <= 50
        s.remember_day(after)
    assert s.overview(day)['plan']['items']==[]


def test_exceeding_question_goal_preserves_external_revisions_without_refilling(tmp_path,monkeypatch):
    s=configured(tmp_path,monkeypatch)
    day=today_local().isoformat()
    recovery=RecoveryService(s.repository)
    recovery.save(100,30,80,50,70,day,s.agenda.token())
    initial=s.overview(day)
    assert initial['plan']['target_questions']==120
    s.remember_day(initial)
    for k,item in enumerate(initial['plan']['items']):
        s.save_entry(StudyEntry(item['path'],day,item['questions']+12,0),f'block-{k}')
    after=s.overview(day)['plan']
    assert after['done_questions']>120
    assert after['routine_override']['recovery_reserved']==30
    assert after['target_questions']==120
    assert after['items']==[]
    recovery.record(day,30,s.agenda.token())
    refreshed=s.overview(day)
    assert refreshed['agenda']['quantity_recovery']['done_today']==30
    assert day not in refreshed['agenda']['quantity_recovery']['questions']


def test_recovery_decks_do_not_refill_small_gap(tmp_path):
    repo=Repository(tmp_path)
    a=AdaptiveService(repo); cards=ErrorCardsService(repo)
    day=today_local().isoformat()
    cards.import_html((node('Área',66,branch='down')+node('A',46,20)+node('B',20,20)).encode(),'cards.html',day,'pending',cards.token())
    RecoveryService(repo).save(100,30,80,50,70,day,a.agenda.token())
    view=cards.overview(day)
    assert sum(i['planned'] for i in view['items'])==46
    a.remember_day(view['question_view'])
    view=cards.overview(day)
    first=view['items'][0]
    cards.record(first['topic_id'],day,46,0,None,'done',view['token'])
    after=cards.overview(day)
    assert after['items']==[]
    assert after['remaining']==20
    assert cards.forecast(after,3)['days'][0]['date']>day

def test_manual_extra_does_not_reset_original_day(tmp_path,monkeypatch):
    s=configured(tmp_path,monkeypatch)
    day=today_local().isoformat()
    s.configure_day(day,50,'normal',0)
    before=s.overview(day);s.remember_day(before)
    initial={i['topic_id'] for i in before['plan']['items']}
    first=before['plan']['items'][0]
    s.save_entry(StudyEntry(first['path'],day,first['questions'],0),'first')
    extra=next(t for t in before['states'] if t['topic_id'] not in initial)
    s.add_topic(day,extra['topic_id'],10,1,over_limit=True)
    after=s.overview(day)
    assert {i['topic_id'] for i in after['plan']['items']} <= initial|{extra['topic_id']}
    assert next(i for i in after['plan']['items'] if i['topic_id']==extra['topic_id'])['manual_pending']==10
    s.remember_day(after)
    s.save_entry(StudyEntry(extra['path'],day,10,8),'extra')
    assert {i['topic_id'] for i in s.overview(day)['plan']['items']} <= initial


def test_card_anchor_survives_partial_and_new_cards_then_reconfigures(tmp_path):
    repo=Repository(tmp_path);cards=ErrorCardsService(repo)
    day=today_local().isoformat()
    cards.import_html((node('Area',66,branch='down')+node('A',46,20)+node('B',20,20)).encode(),'cards.html',day,'pending',cards.token())
    cards.configure(50,{},cards.token())
    q={'date':day,'states':[],'plan':{'items':[]}}
    view=cards.overview(day,question_view=q)
    assert sum(i['planned'] for i in view['items'])==46
    cards.remember_day(view)
    first=view['items'][0]
    cards.record(first['topic_id'],day,20,0,None,'partial',cards.token())
    v=cards.overview(day,question_view=q)
    assert [(i['topic_id'],i['planned']) for i in v['items']]==[(first['topic_id'],26)]
    cards.record(first['topic_id'],day,26,0,None,'done',cards.token())
    v=cards.overview(day,question_view=q)
    assert v['items']==[] and v['remaining']==20
    assert cards.forecast(v,2)['days'][0]['cards']==0
    cards.configure(80,{},cards.token())
    assert sum(i['planned'] for i in cards.overview(day,question_view=q)['items'])==20

def test_manual_extra_for_already_planned_theme_keeps_ordinary_balance(tmp_path,monkeypatch):
    s=configured(tmp_path,monkeypatch)
    day=today_local().isoformat()
    s.configure_day(day,50,'normal',0)
    before=s.overview(day);s.remember_day(before)
    first=before['plan']['items'][0]
    s.add_topic(day,first['topic_id'],10,1,over_limit=True)
    view=s.overview(day)
    assert next(i for i in view['plan']['items'] if i['topic_id']==first['topic_id'])['questions']==first['questions']+10
    s.remember_day(view)
    s.save_entry(StudyEntry(first['path'],day,10,8),'extra-same-theme')
    view=s.overview(day)
    assert next(i for i in view['plan']['items'] if i['topic_id']==first['topic_id'])['questions']==first['questions']
    assert view['plan']['questions']+view['plan']['done_questions']==before['plan']['questions']+10


def test_remembering_unmodified_plan_does_not_invalidate_actions(tmp_path,monkeypatch):
    s=configured(tmp_path,monkeypatch)
    day=today_local().isoformat()
    view=s.overview(day);s.remember_day(view)
    view=s.overview(day);token=view['planning_token']
    s.remember_day(view)
    assert s.agenda.token()==token


def test_card_creations_in_a_planned_deck_are_not_new_tasks_today(tmp_path):
    repo=Repository(tmp_path);cards=ErrorCardsService(repo);a=AdaptiveService(repo)
    day=today_local().isoformat()
    cards.import_html((node('Area',46,branch='down')+node('A',46,20)).encode(),'cards.html',day,'pending',cards.token())
    cards.configure(50,{},cards.token())
    q={'date':day,'states':[],'plan':{'items':[]}}
    view=cards.overview(day,question_view=q);cards.remember_day(view)
    first=view['items'][0]
    a.store.save_batch([('new-cards',StudyEntry(first['path'],day,10,7,cards_created=5),0)])
    view=cards.overview(day,question_view=q)
    assert view['items'][0]['planned']==46
    cards.record(first['topic_id'],day,46,0,None,'done',cards.token())
    after=cards.overview(day,question_view=q)
    assert after['items']==[] and after['remaining']==5
    assert cards.forecast(after,2)['days'][1]['cards']==5

def test_new_first_deck_created_after_empty_daily_plan_waits_until_tomorrow(tmp_path,monkeypatch):
    s=configured(tmp_path,monkeypatch)
    day=today_local().isoformat()
    view=s.overview(day);s.remember_day(view)
    first=view['plan']['items'][0]
    s.save_entry(StudyEntry(first['path'],day,10,7,cards_created=5),'first-creation')
    cards=ErrorCardsService(s.repository)
    v=cards.overview(day,question_view=s.overview(day))
    assert v['items']==[] and v['remaining']==5
    assert cards.forecast(v,2)['days'][1]['cards']==5

def test_completed_day_remains_in_week_calibration_and_calendar(tmp_path,monkeypatch):
    from osler.weekly_review import weekly_summary
    from osler.calibration_analysis import analyze_database
    s=configured(tmp_path,monkeypatch)
    day=today_local().isoformat()
    s.configure_day(day,50,'normal',0)
    before=s.overview(day);s.remember_day(before)
    for n,i in enumerate(before['plan']['items']):
        s.save_entry(StudyEntry(i['path'],day,i['questions'],i['questions']),f'completed-{n}')
    after=s.overview(day);assert not after['plan']['items']
    s.remember_day(after)
    count=len(before['plan']['items'])
    summary=weekly_summary(s,day)['current']['adhesion']
    assert summary=={'planned_blocks':count,'done_blocks':count,'rate':1.0}
    measure=next(r for r in analyze_database(s.repository.db_path,day)['rows'] if r['measurement']=='adherence_questions')
    assert measure['denominator']==before['plan']['questions'] and measure['value']==100
    history=s.agenda.daily_plans(historical_sessions=s.store.active(day))[-1]['plan']
    assert sum(i['questions'] for i in history['items'])==before['plan']['questions']


def test_rest_day_does_not_lock_cards_when_user_resumes(tmp_path):
    s=AdaptiveService(Repository(tmp_path));cards=ErrorCardsService(s.repository)
    day=today_local().isoformat()
    cards.import_html((node('Area',20,branch='down')+node('A',20,20)).encode(),'cards.html',day,'pending',cards.token())
    s.configure_day(day,60,'descanso',0)
    view=cards.overview(day);assert not view['items']
    cards.remember_day(view)
    s.configure_day(day,60,'normal',1)
    assert sum(i['planned'] for i in cards.overview(day)['items'])==20

def test_frozen_partial_reservation_preserves_original_planner_supply(tmp_path,monkeypatch):
    from test_planner_supply import supplied
    from osler.study_models import AdaptiveProfile
    s=AdaptiveService(Repository(tmp_path))
    day=today_local().isoformat()
    topics=[{**supplied('A',available=10),'is_leaf':True}]
    monkeypatch.setattr(s,'catalog',lambda *a,**kw:(topics,{}))
    s.store.save_profile(AdaptiveProfile(max_questions=10,max_topics=1,new_share=1),0)
    s.agenda.append({'kind':'reschedule.apply','mode':'custom','created_day':day,'cutoff':0,'selected':['A'],
        'rows':[{'topic_id':'A','path':topics[0]['path'],'date':day,'original_due':day,'questions':20,'manual_date':True}]},s.agenda.token())
    before=s.overview(day);item=before['plan']['items'][0]
    assert item['questions']==10 and item['planner_supply']['recommended']==20
    s.remember_day(before)
    after=s.overview(day)
    assert after['plan']['items'][0]['planner_supply']==item['planner_supply']
    token=after['planning_token'];s.remember_day(after)
    assert s.agenda.token()==token
