from copy import deepcopy

import pytest

from osler.card_rescheduling import propose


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
