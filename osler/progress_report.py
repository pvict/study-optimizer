"""Consultas de desempenho e atividade diária para Progresso e Agenda."""
from collections import defaultdict
from datetime import timedelta

from .classification import wilson_interval
from .error_cards_service import ErrorCardsService
from .mock_exams import MockExams
from .models import normalize_path, stable_topic_id
from .planning import _date
from .rplus import RPlusService
from .study_models import AdaptiveProfile
from .topic_catalog import is_practice_topic


def _key(path):
    return tuple(normalize_path(path))


def _lists(sessions):
    return [s for s in sessions if not s['session_id'].startswith('mock-')]


def _measure(rows):
    volume = sum(r['questions'] for r in rows)
    exact = [r for r in rows if r.get('correct') is not None]
    n = sum(r['questions'] for r in exact)
    correct = sum(r['correct'] for r in exact)
    accuracy = 100 * correct / n if n else None
    return {'volume': volume, 'n': n, 'correct': correct, 'errors': n - correct, 'accuracy': accuracy}


def _observations(service, past, start, source, dimension=None):
    inside = lambda row: start <= row['day'] <= past
    if source in {'all', 'lists', 'new', 'mixed', 'repeated'}:
        modes = {'new': 'novas', 'mixed': 'mistas', 'repeated': 'repetidas'}
        for event in _lists(service.store.active(past)):
            row = event['entry']
            if inside(row) and row['kind'] == 'bloco' and (
                    source not in modes or row['mode'] == modes[source] and (source != 'new' or not row.get('review_of'))):
                yield row
    if source in {'all', 'exam', 'area'}:
        for event in MockExams(service.repository).active():
            row = event['exam']
            kind = 'area' if row.get('practice_id') else 'exam'
            if not inside(row) or source not in {'all', kind}:
                continue
            if not dimension:
                yield row
                continue
            for detail in row['areas' if dimension == 'area' else 'topics']:
                path = [detail['area']] if dimension == 'area' else detail['path']
                yield {**detail, 'path': path, 'day': row['day']}
    if source == 'rplus':
        yield from (row for row in RPlusService(service).results() if inside(row))


def summary(service, today, days, source):
    end = _date(today)
    start = end - timedelta(days=days - 1)
    previous = (start - timedelta(days=days)).isoformat()
    rows = list(_observations(service, today, previous, source))
    current = [row for row in rows if row['day'] >= start.isoformat()]
    earlier = [row for row in rows if row['day'] < start.isoformat()]
    buckets = defaultdict(list)
    for row in current:
        day = _date(row['day'])
        bucket = day if days == 7 else day - timedelta(days=day.weekday()) if days <= 90 else day.replace(day=1)
        buckets[max(start, bucket)].append(row)
    points = []
    cursor = start
    while cursor <= end:
        points.append({'date': cursor.isoformat(), **_measure(buckets[cursor])})
        if days == 7:
            cursor += timedelta(days=1)
        elif days <= 90:
            cursor += timedelta(days=7 - cursor.weekday())
        else:
            cursor = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
    comparisons = {}
    if source == 'all':
        comparisons = {
            'exam': _measure([r for r in current if r['kind'] != 'bloco' and not r.get('practice_id')]),
            'area': _measure([r for r in current if r.get('practice_id')]),
            'new': _measure([r for r in current if r['kind'] == 'bloco' and r.get('mode') == 'novas' and not r.get('review_of')]),
        }
    return {'start': start.isoformat(), 'end': today, 'current': _measure(current), 'previous': _measure(earlier),
            'study_days': len({row['day'] for row in current}), 'points': points, 'comparisons': comparisons}


def breakdown(service, today, days, source, dimension, order, minimum, search, area, page):
    start = (_date(today) - timedelta(days=days - 1)).isoformat()
    groups = defaultdict(list)
    paths = {}
    for row in _observations(service, today, start, source, dimension):
        path = row['path'][:1] if dimension == 'area' else row['path']
        paths[_key(path)] = path
        groups[_key(path)].append(row)
    contacts = {}
    topics, _ = service.catalog(today, include_parents=True)
    catalog = {_key(t['path']): t for t in topics if is_practice_topic(t)}
    if order == 'contact':
        view = service.overview(today)
        for row in view['states'] + view['planning_states']:
            if row.get('historical_aggregate'):
                continue
            path = row['path'][:1] if dimension == 'area' else row['path']
            key = _key(path)
            paths.setdefault(key, path)
            if row.get('last_contact'):
                contacts[key] = max(contacts.get(key, ''), row['last_contact'])
        for event in _lists(view['sessions']):
            row = event['entry']
            path = row['path'][:1] if dimension == 'area' else row['path']
            key = _key(path)
            day = row.get('last_contact') if row['kind'] == 'acumulado' else row['day']
            if day:
                contacts[key] = max(contacts.get(key, ''), day)
    profile = AdaptiveProfile(**service.store.profile()['profile'])
    query = _key([search])[0] if search.strip() else ''
    areas = sorted({path[0] for path in paths.values()})
    rows = []
    for key, path in paths.items():
        if (area and path[0] != area) or (query and query not in ' '.join(key)):
            continue
        values = _measure(groups[key])
        n = values['n']
        if n < minimum:
            continue
        rate = values['accuracy']
        lower, upper = wilson_interval(rate, n) if n else (None, None)
        actionable = catalog.get(key)
        last = contacts.get(key)
        rows.append({'path': path, **values, 'last': last, 'days_without_contact': (_date(today)-_date(last)).days if last else None,
                     'upper': upper, 'lower': lower, 'goal': profile.target_for_area(path[0]),
                     'topic_id': actionable['topic_id'] if actionable and dimension == 'topic' else None})

    def sort_key(row):
        accuracy = row['accuracy']
        if order == 'contact':
            return (row['last'] or '', row['path'])
        if order == 'errors':
            return (accuracy is None, -row['errors'], -row['n'], row['path'])
        if order == 'rate':
            return (accuracy is None, accuracy or 0, -row['n'], row['path'])
        if order == 'practice':
            impact = max(0, row['goal'] - (row['upper'] or 100)) * row['n'] / 100
            return (accuracy is None, -impact, row['upper'] or 100, -row['n'], row['path'])
        return (accuracy is None, row['upper'] or 100, -row['n'], row['path'])

    rows.sort(key=sort_key)
    return {'total': len(rows), 'rows': rows[(page-1)*12:page*12], 'areas': areas}


def history(service, today, start, end):
    from .home_overdue import overdue_activities

    view = service.overview(today)
    context = service.replanning(today, view=view)
    sessions = _lists(view['sessions'])
    exams = MockExams(service.repository).active()
    past = {row['plan']['date']: row for row in service.agenda.daily_plans(historical_sessions=sessions)}
    overdue = {r['topic_id'] for r in overdue_activities(service, view, exams, context=context) if r['kind'] == 'review'}
    booked = {r['topic_id']: r['date'] for r in context['rows'] if r['date'] >= today and r['remaining'] > 0}
    for item in view['plan']['items']:
        booked.setdefault(item['topic_id'], today)
    for day, config in service.store.days().items():
        if day >= today:
            for item in config.get('extra_topics', []):
                tid = item['topic_id']
                booked[tid] = min(booked.get(tid, day), day)
    current_topics = {r['topic_id'] for r in view['states'] if not r.get('historical_aggregate')}
    practice_ids = current_topics | {r['topic_id'] for r in view['planning_states'] if r.get('group_members')}
    waived = {d for d, config in context['overrides'].items()
              if config.get('mode') in {'mock_day', 'mock_reserved', 'final_rest', 'final_review', 'external_day'}}
    closed = {(r['day'], _key(r['path'])) for r in context.get('planner_completions', [])}
    backlog = {r['topic_id']: r for r in context['backlog']}
    dated_bookings = defaultdict(list)
    for row in context['rows']:
        if start <= row['date'] < today and row['created_day'] <= row['date']:
            dated_bookings[row['date']].append(row)
    days = {}
    cursor = _date(start)
    while cursor <= _date(end):
        day = cursor.isoformat()
        days[day] = {'day': day, 'planned': [], 'other': [], 'saved_plan': (day in past and day not in waived) or day == today}
        cursor += timedelta(days=1)

    lists = defaultdict(list)
    grouped_lists = defaultdict(list)
    later = {}
    for event in sessions:
        row = event['entry']
        key = _key(row['path'])
        if row['kind'] == 'bloco':
            later[key] = max(later.get(key, ''), row['day'])
        if row['day'] in days and row['kind'] != 'acumulado':
            lists[(row['day'], key)].append(row)
            if row.get('group_block'):
                grouped_lists[(row['day'], _key(row['group_block']))].append(row)
    for day, detail in days.items():
        saved = past.get(day)
        override = context['overrides'].get(day, {})
        if override.get('mode') == 'final_review':
            items = override.get('rows', [])
        elif day not in waived:
            items = saved['plan']['items'] if saved else dated_bookings[day]
        else:
            items = []
        detail['saved_plan'] |= bool(items)
        if day == today:
            # O plano atual contém saldo. A captura recupera blocos que já terminaram.
            items = [*items]
            ids = {item['topic_id'] for item in items}
            items.extend({**item, 'questions': item['questions'] + _measure(lists[(day, _key(item['path']))])['volume']}
                         for item in view['plan']['items'] if item['topic_id'] not in ids)
        for item in items:
            tid = item['topic_id']
            key = _key(item['path'])
            groups = lists.pop((day, key), [])
            children = grouped_lists.pop((day, key), [])
            for child in children:
                raw = lists[(day,_key(child['path']))]
                if child in raw:
                    raw.remove(child)
                    groups.append(child)
            values = _measure(groups)
            supply = item.get('planner_supply') or {}
            target = min(item['questions'], supply.get('planner_total', item['questions']))
            remaining = max(0, target - values['volume'])
            reschedule = tid in overdue
            current_due = booked.get(tid)
            relevant = backlog.get(tid, {})
            recovery = None
            if not remaining and values['volume']:
                status = 'done'
            elif (day, key) in closed:
                status = 'closed'
            elif not remaining:
                status = 'waived'
            elif day == today:
                status = 'pending'
            elif later.get(key, '') > day and day not in relevant.get('source_days', []):
                status = 'later'
            elif current_due:
                status, recovery = 'rescheduled', current_due
            elif relevant.get('original_due') == day or day in relevant.get('source_days', []):
                status = 'overdue'
            else:
                status = 'missed'
            detail['planned'].append({'path': item['path'], 'topic_id': tid if tid in practice_ids else None,
                                      'planned': target, 'remaining': remaining, **values,
                                      'status': status, 'new_date': recovery, 'reschedule': status == 'overdue' and reschedule,
                                      'subtopics': [{'path':r['path'],**_measure([r])} for r in children],
                                      'manual': status in {'missed', 'overdue'} and not reschedule and tid in current_topics})
    for (day, _), rows in lists.items():
        if not rows: continue
        tid = stable_topic_id(rows[0]['path'])
        days[day]['other'].append({'path': rows[0]['path'], 'topic_id': tid if tid in practice_ids else None,
                                   'kind': 'list' if any(r['kind'] == 'bloco' for r in rows) else 'contact', **_measure(rows)})
    for event in exams:
        row = event['exam']
        if row['day'] in days:
            days[row['day']]['other'].append({'path': [row['name']], 'kind': 'area' if row.get('practice_id') else 'exam',
                                              'exam_key': event['exam_key'],
                                              'practice_id': row.get('practice_id'), **_measure([row])})
    completed_area = {r['exam']['practice_id']: r['exam'] for r in exams if r['exam'].get('practice_id')}
    for row in context.get('area_practice', []):
        day = row.get('missed_date') or row['date']
        if day not in days:
            continue
        detail = days[day]
        detail['saved_plan'] = True
        result = completed_area.get(row['id'])
        same_day = result is not None and result['day'] == day
        if same_day:
            detail['other'] = [r for r in detail['other'] if r.get('practice_id') != row['id']]
        recovery = row['date'] if row['date'] >= today and row['date'] != day and result is None else None
        status = ('done' if same_day else 'later' if result else 'rescheduled' if recovery
                  else 'pending' if day == today else 'overdue')
        detail['planned'].append({'path': [row['institution'], row['area']], 'kind': 'area', 'planned': row['questions'],
                                  **_measure([result] if same_day else []), 'status': status, 'new_date': recovery})
    schedule = next((r for r in reversed(context['active']) if r.get('scope') == 'mock_schedule'), {})
    for row in schedule.get('occurrences', []):
        day = row['date']
        original = row.get('recovered_from')
        if original in days and original != day:
            days[original]['saved_plan'] = True
            days[original]['planned'].append({
                'path':[row.get('name') or 'Simulado completo'], 'kind':'exam', **_measure([]),
                'status':'later' if any(e['exam']['day']==day and not e['exam'].get('practice_id') for e in exams)
                         else 'rescheduled' if day>=today else 'overdue', 'new_date':day})
        if row['status'] != 'reserved' or day not in days:
            continue
        detail = days[day]
        detail['saved_plan'] = True
        name = row.get('name')
        results = [r for r in detail['other'] if r['kind'] == 'exam']
        match = next((r for r in results if name and _key(r['path']) == _key([name])), None)
        if match is None and len(results) == 1:
            match = results[0]
        if match:
            detail['other'].remove(match)
        detail['planned'].append({'path': [name or 'Simulado completo'], 'kind': 'exam',
                                  **(_measure([]) if not match else match),
                                  'status': 'done' if match else 'pending' if day == today else 'overdue'})
    from .training_recovery import rplus_pending
    rp_results = RPlusService(service).results()
    for row in rplus_pending(service.agenda.records(), rp_results, today):
        for original in set(row['history'] + [row['origin']]):
            if original in days:
                target = row['due'] if row['due'] >= today else None
                days[original]['saved_plan'] = True
                days[original]['planned'].append({'path':row['path'], 'kind':'rplus',
                    'planned':row['quantity'], **_measure([]), 'new_date':target,
                    'status':'rescheduled' if target else 'overdue'})
    for row in rp_results:
        if row['day'] in days:
            days[row['day']]['other'].append({'path': row['path'], 'kind': 'rplus', **_measure([row])})
    cards = defaultdict(int)
    for row in ErrorCardsService(service.repository).history():
        if row['day'] in days and not row.get('voided'):
            cards[row['day']] += row['covered'] + row['repeats']
    for day, detail in days.items():
        detail['questions'] = sum(r['volume'] for r in detail['planned'] + detail['other'])
        detail['cards'] = cards[day]
    return {'today': today, 'days': list(reversed(days.values()))}
