from copy import deepcopy

import pytest

from osler.card_rescheduling import propose


@pytest.mark.parametrize('freeze', [True, False])
def test_published_first_contacts_can_move_individually_without_unfreezing_peers(tmp_path, monkeypatch, freeze):
    from datetime import timedelta
    from osler.planner_service import today_local
    from osler.rescheduler import status, preview_schedule, apply_schedule
    from test_daily_excess import configured

    service = configured(tmp_path, monkeypatch)
    now = today_local()
    today, yesterday = now.isoformat(), (now - timedelta(days=1)).isoformat()
    with monkeypatch.context() as clock:
        clock.setattr('osler.planner_service.today_local', lambda: now - timedelta(days=1))
        service.remember_day(service.overview(yesterday))
    view = service.overview(today)
    before = {r['topic_id']: r['questions'] for r in view['plan']['items']}
    assert len(before) > 1
    if freeze:
        service.remember_day(view)
    data = status(service)
    pending = [r for r in data['reviews'] if r.get('recovery_date') == today]
    assert {r['topic_id'] for r in pending} == set(before)
    assert all(r['due'] == yesterday for r in pending)
    chosen = pending[0]
    plan = preview_schedule(service, token=data['token'], start=data['earliest'],
                            selected=[chosen['id']], cards=False, preserve_dates=True)
    assert data['token'] == service.agenda.token()
    assert plan['summary']['reviews'][0]['date'] > today
    apply_schedule(service, plan)
    before.pop(chosen['topic_id'])
    for _ in range(2):
        view = service.overview(today)
        assert {r['topic_id']:r['questions'] for r in view['plan']['items']} == before
        assert sum(r['topic_id'] == chosen['topic_id'] for r in view['agenda']['rows']) == 1
        service.remember_day(view)
        assert chosen['id'] not in {r['id'] for r in status(service)['reviews']}


def test_balance_from_latest_published_day_ignores_excess_elsewhere_and_duplicate_states():
    from osler.study_replanning import collect_backlog
    from osler.adaptive_planning import topic_states
    from osler.study_models import AdaptiveProfile
    from test_adaptive_planning import topic, session

    day = '2026-10-14'
    events = [session('A', day=day, n=28), session('B', day=day, n=6, correct=4)]
    themes = [topic(i) for i in 'ABCD']
    states = topic_states(themes, events, [], {}, '2026-10-15', AdaptiveProfile())
    saved = [{'independent_blocks':True, 'plan':{'date':day, 'items':[
        {'path': t['path'], 'questions': 8, 'manual_pending': 8 if t['topic_id']=='D' else 0} for t in themes]}}]
    rows = collect_backlog(states + states, events, saved, '2026-10-15')
    assert sorted((r['topic_id'], r['questions']) for r in rows) == [('B', 2), ('C', 8)]


def test_completed_recovery_does_not_resurface_as_an_older_statistical_due_date():
    from osler.study_replanning import collect_backlog
    from osler.adaptive_planning import topic_states
    from osler.study_models import AdaptiveProfile
    from test_adaptive_planning import topic, session

    events = [session('A', day='2026-10-14', n=20, correct=18)]
    state, = topic_states([topic('A')], events, [], {}, '2026-10-15', AdaptiveProfile())
    state.update(next_review='2026-10-08', review_committed=True, pending_reviews=[])
    saved = [{'independent_blocks':True, 'plan':{'date':'2026-10-13', 'items':[
        {'path':state['path'], 'questions':20}]}}]
    assert collect_backlog([state],events,saved,'2026-10-15') == []


def test_rescheduler_protects_future_decks_and_retains_overflow():
    def deck(topic, n, score):
        return dict(topic_id=topic, path=[topic], score=score, remaining=n)

    reserved, urgent, other = deck('reserved', 10, 1), deck('late', 9, 4), deck('other', 12, 8)
    view = dict(day='2026-06-01', items=[], budget=10, snapshot_id=1, settings={}, history=[],
                ranked=[reserved, urgent, other], progress={},
                overdue=[dict(**urgent, due='2026-05-30', overdue_cards=9),
                         dict(**other, due='2026-05-31', overdue_cards=12)],
                routine={'profile': {'exam_date': '2026-06-30'}},
                card_plan={'rows': [dict(date='2026-06-02', items=[reserved])]})
    before = deepcopy(view)
    plan = propose(view, lambda day: 10, preserve_dates=True)
    assert [(r['date'], r['items'][0]['topic_id']) for r in plan['rows']] == [
        ('2026-06-02', 'reserved'), ('2026-06-03', 'late')]
    assert [(r['topic_id'], r['date']) for r in plan['moves']] == [('late', '2026-06-03'), ('other', None)]
    assert [r['topic_id'] for r in plan['carry']] == ['other']
    with pytest.raises(ValueError, match='reserva'):
        propose(view, lambda day: 9, preserve_dates=True)
    assert propose(view, lambda day: 10, preserve_dates=False)['moves'][0]['date'] == '2026-06-02'
    assert view == before
