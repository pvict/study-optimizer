"""Recuperações por ocorrência. Projeção, reserva e resultado são fatos distintos."""
from datetime import date, timedelta

from .models import normalize_path
from .study_models import AdaptiveProfile
from .study_replanning import effective_routine


def moves(records, day):
    return {m['id']: m for event in records
            if event.get('kind') == 'training.recover' and event['created_day'] <= day
            for m in event['moves']}


def apply_dates(applies, records, results, day, overrides):
    """Projeta remarcações sobre as séries ativas, sem editar eventos históricos."""
    changes = moves(records, day)
    if not changes:
        return
    full_days = {r['exam']['day'] for r in results if not r['exam'].get('practice_id')}
    for plan in applies:
        scope = plan.get('scope')
        if scope not in ('mock_schedule', 'area_practice'):
            continue
        for row in plan.get('occurrences', []):
            if not row.get('date') or row.get('status') in ('blocked', 'removed'):
                continue
            area = scope == 'area_practice'
            key = 'area:' + row['id'] if area else 'mock:' + row['occurrence_id']
            change = changes.get(key)
            if not change or row['date'] != change['origin']:
                continue
            target = change['date']
            if not area:
                if row['date'] in full_days or any(d in full_days for d in change['history']):
                    continue
                if target not in full_days and overrides.get(target, {}).get('mode'):
                    continue
                if target not in full_days:
                    overrides[target] = {'mode':'mock_reserved', 'occurrence_id':row['occurrence_id'],
                                         'label':'Recuperação de simulado'}
                plan.setdefault('request', {}).setdefault('exceptions', {})[row['occurrence_id']] = target
            else:
                if any(r['exam'].get('practice_id') == row['id'] for r in results):
                    continue
                row['missed_date'] = change['origin']
                row['confirmed_recovery'] = True
            row.update(date=target, recovered_from=change['origin'], recovery_history=change['history'])


def rplus_pending(records, results, day):
    """Usa o último plano publicado por data. Um não registro não prova ausência."""
    slots = {}
    skip = {r['day'] for r in records if r.get('kind') == 'rplus.skip'}
    offered = {}
    for row in records:
        if row.get('kind') == 'rplus.settings':
            slots = {d:s for d,s in slots.items() if d < row['created_day']}
        if row.get('kind') != 'daily_schedule':
            continue
        published = row['plan']['date']
        if published > day:
            continue
        saved = (row.get('daily_activities') or {}).get('rplus')
        if saved is None:
            continue
        if 'through' in saved:
            slots = {d:s for d,s in slots.items() if not published <= d <= saved['through']}
            for slot in saved.get('upcoming', []):
                if not slot.get('recovery_id'):
                    slots[slot['date']] = slot
        slots.pop(published, None)
        if (saved.get('slot') or {}).get('recovery_id'):
            offered[saved['slot']['recovery_id']] = published
        if saved.get('slot') and not saved['slot'].get('recovery_id'):
            slots[published] = saved['slot']
    changes = moves(records, day)
    for key,m in changes.items():
        if key.startswith('rplus:'):
            slots.pop(m['date'], None)
            slots[m['origin']] = m['slot']
    remaining = [r for r in results if r['day'] <= day]
    pending = []
    for origin, slot in sorted(slots.items()):
        if origin >= day:
            continue
        key = 'rplus:' + origin
        move = changes.get(key, {})
        dates = {origin, *move.get('history', []), move.get('date')}
        if skip.intersection(dates) or offered.get(key) in skip:
            continue
        # Um registro em outra data do mesmo tema também encerra uma única pendência.
        match = next((r for r in remaining if r['day'] in dates
                      and normalize_path(r['path']) == normalize_path(slot['path'])), None)
        if not match:
            match = next((r for r in reversed(remaining) if r['day'] > origin and r['day'] not in slots
                          and normalize_path(r['path']) == normalize_path(slot['path'])), None)
        if match:
            remaining.remove(match)
            continue
        pending.append(dict(id=key, kind='rplus', path=slot['path'], quantity=slot['questions'],
                            label='R+', due=move.get('date', origin), origin=origin, slot=slot,
                            history=move.get('history', [])))
    return pending


def pending_sessions(service, view, *, results=None):
    from .mock_exams import MockExams
    from .rplus import RPlusService
    today = view['date']
    agenda = view['agenda']
    records = service.agenda.records()
    rp = RPlusService(service)
    rows = rplus_pending(records, rp.results(records), today)
    if results is None:
        results = MockExams(service.repository).active()
    done = {r['exam'].get('practice_id') for r in results}
    mock_days = {r['exam']['day'] for r in results if not r['exam'].get('practice_id')}
    for task in agenda.get('area_practice', []):
        due = task.get('missed_date')
        if task['id'] in done or not due or due >= today:
            continue
        if task.get('confirmed_recovery') and not task.get('recovery'):
            continue
        rows.append(dict(id='area:'+task['id'], kind='area', label='Treino por área',
                         path=[task['institution'], task['area']], quantity=task['questions'],
                         due=due, origin=task.get('recovered_from', due), history=task.get('recovery_history', []),
                         recovery_date=task['date'] if task['date'] >= today else None))
    series = next((p for p in reversed(agenda['active']) if p.get('scope') == 'mock_schedule'), {})
    for item in series.get('occurrences', []):
        due = item.get('date')
        if not due or due >= today or item.get('status') != 'reserved' or due in mock_days:
            continue
        if (view['profile'].get('start_date') or '') > due:
            continue
        rows.append(dict(id='mock:'+item['occurrence_id'], kind='mock', label='Simulado',
                         path=[item.get('name') or 'Simulado completo'], quantity=None, due=due,
                         origin=item.get('recovered_from', due), history=item.get('recovery_history', [])))
    return sorted((x for x in rows if x['due'] < today), key=lambda x:x['due'], reverse=True)


def public_item(row):
    return {k:v for k,v in row.items() if k not in {'slot', 'history', 'origin'}}


def propose_sessions(service, view, queue, selected, start):
    from .rplus import RPlusService, PROTECTED
    from .planner_service import valid_date
    day = view['date']
    profile = AdaptiveProfile(**view['profile'])
    begin = valid_date(start)
    end = min(date.fromisoformat(profile.exam_date) - timedelta(days=1), begin + timedelta(days=89))
    if start <= day or start < (profile.start_date or '') or start > profile.exam_date or (begin - date.fromisoformat(day)).days > 547:
        raise ValueError('Escolha uma data futura dentro da preparação.')
    rows = [i for i in pending_sessions(service, view) if i['id'] in selected]
    if not rows or len(rows) != len(selected):
        raise ValueError('Os treinos mudaram. Atualize as pendências.')
    agenda = view['agenda']
    overrides = agenda['overrides']
    settings = service.store.days()
    exams = {r['date'] for r in service.exam_dates() if r['kind']=='exam_date'} | {profile.exam_date}
    busy = exams | {(date.fromisoformat(d)-timedelta(days=1)).isoformat() for d in exams}
    mock_days = {d for d, o in overrides.items() if o.get('mode') in {'mock_reserved','mock_day'}}
    card_dates = {r['date'] for r in (queue.get('card_plan') or {}).get('rows', [])}
    reserved = {r['date'] for r in agenda['rows'] if r['remaining']}
    rp = RPlusService(service)
    ceiling = rp.settings().daily_ceiling
    candidates = rp.plan(view, weeks=12)
    rp_dates = {r['date'] for r in candidates}
    booked = set()
    changes, entries = [], []
    days = [(begin + timedelta(days=n)).isoformat() for n in range((end-begin).days+1)]
    for row in rows:
        target = None
        if row['kind'] == 'rplus':
            # O treino ocupa uma vaga complementar, sem aumentar a cota semanal.
            available = [x for x in candidates if x['date'] in days and x['date'] not in booked
                         and (not x.get('recovery_id') or x['recovery_id']==row['id'])
                         and x['primary_load']+row['quantity'] <= ceiling]
            if available:
                same = [x for x in available if x['path']==row['path']]
                target = (same or available)[0]['date']
                if not same:
                    row = {**row, 'replaces':available[0]['path'][-1]}
        else:
            for d in days:
                cfg = settings.get(d, {'questions':profile.max_questions, 'kind':'normal'})
                over = overrides.get(d, {})
                if (d in busy or d in booked or d in rp_dates or over.get('area_reserved')
                        or cfg['kind'] != 'normal' or cfg.get('extra_topics') or over.get('mode') in PROTECTED):
                    continue
                if row['kind'] == 'mock':
                    if (d in reserved or d in card_dates or d in settings or over.get('mode') or
                            any(abs((date.fromisoformat(d)-date.fromisoformat(other)).days) < 3 for other in mock_days)):
                        continue
                    mock_days.add(d)
                else:
                    _, capacity = effective_routine(profile, cfg, over)
                    committed = sum(i['remaining'] for i in agenda['rows'] if i['date']==d)
                    room = min(capacity, profile.max_questions - over.get('recovery_reserved', 0))
                    if room < row['quantity'] + committed:
                        continue
                target = d
                break
        entries.append({**public_item(row), 'date':target})
        if target:
            booked.add(target)
            changes.append({**row, 'date':target, 'history':[*row['history'],row['due']]})
    return entries, {'kind':'training.recover', 'created_day':day, 'moves':changes}
