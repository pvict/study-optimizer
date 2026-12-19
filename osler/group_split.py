"""Divisão pontual de um bloco em reservas por subtema."""
from collections import defaultdict
from copy import deepcopy
from datetime import timedelta

from .exam_goals import active_exams
from .models import normalize_path
from .planning import _date
from .planner_service import today_local, valid_date
from .study_allocation import new_topic_priority
from .study_agenda import flexible_reservation


DAYS = 28
PROTECTED_MODES = {'mock_day', 'mock_reserved', 'final_rest', 'final_review', 'external_day'}


def can_split(view, item):
    if len(item.get('group_members', [])) < 2 or item.get('review_kind') != 'theme':
        return False
    if any(item.get(key) for key in ('added_by_user', 'correction', 'rescheduled', 'manual_pending', 'day_swap_id')):
        return False
    if view['plan'].get('kind') == 'descanso' or view['plan'].get('routine_override', {}).get('mode') in PROTECTED_MODES:
        return False
    path = normalize_path(item['path'])
    return not any(s['entry']['kind'] == 'bloco' and s['entry']['day'] == view['date']
                   and normalize_path(s['entry']['path']) == path for s in view['sessions'])


def _ordered_members(view, item):
    by_id = {row['topic_id']: row for row in view['states'] if not row.get('historical_aggregate')}
    members = [by_id[key] for key in item['group_members'] if key in by_id]
    if len(members) != len(item['group_members']) or any(row['total'] <= 0 for row in members):
        raise ValueError('Alguns subtemas ficaram sem acervo identificado. Confira o catálogo antes de dividir.')
    reserved = {row['topic_id'] for row in view['agenda']['rows']}
    swapped = {row['topic_id'] for row in view['agenda']['swaps']}
    if any(row['topic_id'] in reserved | swapped or row.get('pending_reviews') for row in members):
        raise ValueError('Há subtemas com retornos ou reservas próprios. Confira a agenda antes de dividir.')
    ranks = {'urgente': 0, 'alta': 1, 'normal': 2}
    return sorted(members, key=lambda r: (ranks[r['priority']], *new_topic_priority(r), r['path']))


def _fixed_dates(view):
    dates = defaultdict(dict)
    for row in view['agenda']['rows']:
        if not flexible_reservation(row):
            dates[row['date']][row['topic_id']] = row['remaining']
    return dates


def _assign(service, view, item, members, baseline, start, dose, daily_limit):
    by_date = defaultdict(list)
    remaining = [{'topic_id': row['topic_id'], 'path': row['path'], 'questions': min(dose, row['total']),
                  'limited_bank': row['total'] < dose} for row in members]
    exam_days = {row['target']['exam_date'] for row in active_exams(service.repository)}
    profile = view['profile']
    fixed = _fixed_dates(view)
    origin = view['date']
    for plan in baseline:
        day = plan['date']
        if not remaining or day < start or day in exam_days or plan.get('kind') == 'descanso':
            continue
        if plan.get('routine_override', {}).get('mode') in PROTECTED_MODES:
            continue
        if day == origin:
            protected = [r for r in plan['items'] if r['topic_id'] != item['topic_id']]
            room = item['questions']
            occupied = len(protected)
        else:
            protected = {**fixed[day]}
            for r in plan['items']:
                if r.get('day_swap_id') or r.get('added_by_user') and not r.get('manual_pending'):
                    protected[r['topic_id']] = max(r['questions'], protected.get(r['topic_id'], 0))
            room = plan.get('ordinary_target_questions', plan['target_questions']) - sum(protected.values())
            occupied = len(protected)
        slots = min(daily_limit, profile['max_topics'] - occupied)
        for row in remaining[:]:
            if slots <= 0:
                break
            if row['questions'] <= room:
                by_date[day].append({**row, 'date': day})
                slots -= 1
                room -= row['questions']
                remaining.remove(row)
    return by_date, remaining


def _plan_event(view, item, assigned, members):
    day = view['date']
    return {'kind': 'reschedule.apply', 'scope': 'group_split', 'mode': 'custom',
            'created_day': day, 'start': min(assigned, default=day),
            'cutoff': max((s['id'] for s in view['sessions']), default=0),
            'split_group': {'topic_id': item['topic_id'], 'path': item['path']},
            'preserved_today': [{'topic_id':r['topic_id'],'path':r['path'],
                                 'questions':max(0,r['questions']-r.get('extra_pending',0))}
                                for r in view['plan']['items'] if r['topic_id'] != item['topic_id']],
            'selected': [r['topic_id'] for r in members],
            'rows': [{**row, 'original_due': date, 'group_split': item['path'], 'manual_date': True}
                     for date, rows in assigned.items() for row in rows]}


def retain_original_doses(reservations, split, sessions):
    from .study_agenda import booking_completed

    limits = {r['topic_id']: max(0, r['questions'] - booking_completed(
        {**r,'date':split['created_day'],'created_day':split['created_day'],'cutoff':split['cutoff']}, sessions))
              for r in split['preserved_today']}
    return [{**row,'remaining':min(row['remaining'],limits.get(row['topic_id'],0))}
            if not row.get('group_split') else row for row in reservations]


def _simulate(service, view, item, event, horizon):
    day = view['date']
    agenda = service.agenda.active(view['sessions'], day, proposed=event)
    candidate = service.overview(day, _agenda_override=agenda)
    by_id = {r['topic_id']: r for r in candidate['planning_states']}
    plan = deepcopy(view['plan'])
    plan['items'] = [r for r in plan['items'] if r['topic_id'] != item['topic_id']]
    for row in event['rows']:
        if row['date'] != day or row['topic_id'] not in by_id:
            continue
        state = by_id[row['topic_id']]
        available = min(row['questions'], state['available_new'])
        plan['items'].append({**state, **row, 'new_questions': available,
                              'repeat_questions': row['questions']-available, 'rescheduled': True})
    candidate['plan'] = plan
    return service.calendar(horizon, view=candidate)


def preview_split(service, group_id, start, dose, daily_limit):
    day = today_local().isoformat()
    start = start or day
    valid_date(start)
    view = service.overview(day)
    item = next((r for r in view['plan']['items'] if r['topic_id'] == group_id), None)
    if not item or not can_split(view, item):
        raise ValueError('Este agrupamento não está mais disponível para divisão no plano de hoje.')
    end = min(_date(day) + timedelta(days=DAYS-1), _date(view['profile']['exam_date']))
    if not _date(day) <= _date(start) <= end:
        raise ValueError('Escolha uma data dentro das próximas quatro semanas e antes do fim da preparação.')
    horizon = (end - _date(day)).days + 1
    members = _ordered_members(view, item)
    baseline = service.calendar(horizon, view=view)
    assigned, unassigned = _assign(service, view, item, members, baseline, start, dose, daily_limit)
    event = _plan_event(view, item, assigned, members)
    simulated = _simulate(service, view, item, event, horizon) if assigned else baseline
    rows = []
    conflicts = []
    split_ids = {r['topic_id'] for r in event['rows']}
    changed_dates = []
    for before, after in zip(baseline, simulated):
        date = before['date']
        previous = {r['topic_id']: r for r in before['items']}
        projected = {r['topic_id']: r['questions'] for r in after['items']}
        booked = assigned.get(date, [])
        for row in booked:
            if projected.get(row['topic_id']) != row['questions']:
                conflicts.append(row)
        other_changes = [r['path'] for key, r in previous.items() if key not in split_ids | {group_id}
                         and projected.get(key) != r['questions']]
        if booked or date == day:
            rows.append({'date':date, 'items':booked, 'changes':other_changes,
                         'before':sum(r['questions'] for r in before['items']),
                         'after':sum(r['questions'] for r in after['items'])})
        elif other_changes:
            changed_dates.append(date)
        for key, row in previous.items():
            if key not in split_ids | {group_id} and date == day:
                if projected.get(key) != row['questions']:
                    conflicts.append({'path':row['path'],'date':date,'questions':row['questions']})
        if {r['id'] for r in after.get('area_tasks', [])} != {r['id'] for r in before.get('area_tasks', [])}:
            conflicts.append({'path':['Treino por área'],'date':date})
    return {'event':event, 'token':view['planning_token'], 'rows':rows, 'conflicts':conflicts, 'changed_dates':changed_dates,
            'unassigned':unassigned, 'before':item['questions'], 'after':sum(min(dose, row['total']) for row in members),
            'can_apply':not unassigned and not conflicts and bool(assigned)}


def apply_split(service, preview):
    from .rplus import RPlusService

    day = today_local().isoformat()
    event = preview['event']
    if not preview['can_apply'] or event['created_day'] != day or preview['token'] != service.agenda.token():
        raise ValueError('A divisão ou o plano mudou. Confira uma nova prévia.')
    view = service.overview(day)
    anchor = None if view['plan'].get('daily_anchor_id') else service.agenda.daily_payload(
        view, rplus=RPlusService(service).daily_commitment(view))
    return service.agenda.append(event, preview['token'], before=(anchor,) if isinstance(anchor, dict) else ())
