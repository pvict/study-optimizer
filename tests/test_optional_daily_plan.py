import pytest
from osler.study_models import StudyEntry
from osler.planner_service import today_local
from test_daily_excess import configured


def doses(plan):
    return {i['topic_id']:i['questions'] for i in plan['items']}


def test_at_and_above_goal_keep_unfinished_blocks_in_today_and_calendar(tmp_path,monkeypatch):
    s=configured(tmp_path,monkeypatch)
    day=today_local().isoformat()
    initial=s.overview(day);s.remember_day(initial)
    original=initial['plan']['items']
    assert len(original)==6 and initial['plan']['target_questions']==120
    for k,item in enumerate(original[:5]):
        s.save_entry(StudyEntry(item['path'],day,30,25),f'block-{k}')
        view=s.overview(day)
        plan=view['plan']
        assert plan['done_questions']==30*(k+1)
        assert plan['target_questions']==120
        assert not plan['optional_items'] and plan['optional_questions']==0
        assert doses(plan)=={i['topic_id']:i['questions'] for i in original[k+1:]}
        assert plan['questions']==sum(doses(plan).values())
        assert doses(s.calendar(2,view=view)[0])==doses(plan)
        s.remember_day(view)
    s.save_entry(StudyEntry(original[-1]['path'],day,20,17),'last')
    after=s.overview(day)['plan']
    assert after['done_questions']==170 and after['excess_done_questions']==50
    assert not after['items'] and not after['optional_items']


@pytest.mark.parametrize('over_limit',[False,True])
@pytest.mark.parametrize('same_theme',[False,True])
def test_extra_then_overage_preserves_each_original_dose(tmp_path,monkeypatch,over_limit,same_theme):
    s=configured(tmp_path,monkeypatch)
    day=today_local().isoformat()
    s.configure_day(day,60,'normal',0)
    before=s.overview(day);s.remember_day(before)
    original=doses(before['plan'])
    extra=next(t for t in before['states'] if (t['topic_id'] in original)==same_theme)
    key=extra['topic_id']
    s.add_topic(day,key,10,1,over_limit=over_limit)
    view=s.overview(day)
    assert doses(view['plan'])=={**original,key:original.get(key,0)+10}
    s.remember_day(view)
    s.save_entry(StudyEntry(extra['path'],day,80,65),'outside')
    after=s.overview(day)['plan']
    assert after['done_questions']==80 and after['target_questions']==70
    assert doses(after)=={k:q for k,q in original.items() if k!=key}
    assert not after['optional_items']


def test_partial_then_correction_restores_only_that_topic(tmp_path,monkeypatch):
    s=configured(tmp_path,monkeypatch)
    day=today_local().isoformat()
    initial=s.overview(day);s.remember_day(initial)
    first,*others=initial['plan']['items']
    s.save_entry(StudyEntry(first['path'],day,125,100),'first')
    after=s.overview(day);s.remember_day(after)
    assert doses(after['plan'])=={i['topic_id']:20 for i in others}
    s.save_entry(StudyEntry(first['path'],day,12,9),'first',1)
    plan=s.overview(day)['plan']
    assert doses(plan)=={**doses(initial['plan']),first['topic_id']:8}
    assert plan['optional_items']==[]


def test_unanswered_reviews_survive_overage_even_if_closed_after_last_result(tmp_path,monkeypatch):
    from datetime import timedelta
    s=configured(tmp_path,monkeypatch)
    today=today_local()
    day=today.isoformat()
    prior=(today-timedelta(days=14)).isoformat()
    # Known contacts ensure the backlog checks the daily proposal (rather
    # than skipping unopened themes).
    for name in 'ABCDEF':
        s.save_entry(StudyEntry(['Área',name],prior,20,8),f'prior-{name}')
    before=s.overview(day)
    # Revisions-only day so these known themes make up its plan.
    from dataclasses import replace
    from osler.study_models import AdaptiveProfile
    record=s.store.profile()
    s.store.save_profile(replace(AdaptiveProfile(**record['profile']),new_share=0),record['id'])
    before=s.overview(day);s.remember_day(before)
    assert len(before['plan']['items'])>1
    first=before['plan']['items'][0]
    s.save_entry(StudyEntry(first['path'],day,120,90),'oversize')
    remaining=doses(s.overview(day)['plan'])
    assert remaining and first['topic_id'] not in remaining
    tomorrow=(today+timedelta(days=1)).isoformat()
    backlog=s.replanning(tomorrow)['backlog']
    assert {row['topic_id'] for row in backlog if day in row['source_days']}==set(remaining)


def test_explicitly_closed_theme_is_not_resurrected_as_optional(tmp_path,monkeypatch):
    from test_planner_completion import setup_plan
    s,_=setup_plan(tmp_path,monkeypatch)
    day=today_local().isoformat()
    before=s.overview(day);s.remember_day(before)
    s.skip_planner_complement(day,'A',s.agenda.token())
    p=s.overview(day)['plan']
    assert not p['optional_items']
    assert 'A' not in {i['topic_id'] for i in p['items']}
