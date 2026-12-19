"""Evidência recente para orientação. A agenda e a meta de estudo são independentes."""
from collections import defaultdict
from datetime import timedelta

from .classification import wilson_interval
from .models import normalize_path
from .planning import _date


RECENT_DAYS = 56


def reference(profile, area=None):
    area_key = normalize_path([area]) if area else None
    goal = next((value for name, value in profile.get('area_targets', {}).items()
                 if normalize_path([name]) == area_key), profile.get('target_accuracy', 90))
    return min(.8, goal / 100)


def recent_practice(sessions, day):
    start = (_date(day) - timedelta(days=RECENT_DAYS - 1)).isoformat()
    rows = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for session in sessions:
        entry = session['entry']
        if (start <= entry['day'] <= day and entry['kind'] == 'bloco' and
                entry.get('mode') in {'novas', 'mistas'} and entry.get('correct') is not None and
                not entry.get('review_of') and not session.get('session_id', '').startswith('mock-')):
            pair = rows[tuple(normalize_path(entry['path']))][entry['day']]
            pair[0] += entry['questions']
            pair[1] += entry['correct']
    return rows


def practice_status(blocks, profile, path, *, after=None):
    floor = reference(profile, path[0])
    minimum = max(10, profile.get('min_block', 10))
    sample = max(20, minimum, profile.get('parameter_values', {}).get('sufficient_sample', 20))
    ordered = sorted(((d, n, k) for d, (n, k) in blocks.items() if not after or d > after), reverse=True)
    if not ordered:
        return {'n':0, 'correct':0, 'weak':False, 'improved':False, 'recovered':False, 'weak_days':0}
    last, latest_n, latest_correct = ordered[0]
    recent = [r for r in ordered if (_date(last) - _date(r[0])).days <= 21][:3]
    n = sum(row[1] for row in recent)
    correct = sum(row[2] for row in recent)
    weak_days = sum(count >= minimum and got / count < floor for _, count, got in recent)
    sharp_drop = latest_n >= minimum and latest_correct / latest_n < min(.7, floor)
    # Um resultado mais recente suficientemente medido limita o peso de
    # desempenho antigo. A margem evita transformar um erro isolado em alerta.
    recent_good = latest_n >= minimum and latest_correct / latest_n >= floor
    short_deficits = sum(count >= 6 and got / count < min(.7, floor) for _, count, got in recent)
    supported_short_deficit = short_deficits >= 2 and wilson_interval(100 * correct / n, n)[1] < 100 * floor
    weak = sharp_drop or (not recent_good and (weak_days >= 2 or
                          supported_short_deficit or
                          (n >= sample and wilson_interval(100 * correct / n, n)[1] < 100 * floor)))
    improved = n >= sample and correct / n >= floor and not weak and (
        latest_n < minimum or latest_correct / latest_n >= floor)
    spaced = latest_n >= minimum and latest_correct / latest_n >= floor and any(
        count >= minimum and got / count >= floor and (_date(last) - _date(day)).days >= 7
        for day, count, got in recent[1:])
    return {'n':n, 'correct':correct, 'weak':weak, 'improved':improved,
            'recovered':improved and spaced, 'weak_days':weak_days, 'day':last}
