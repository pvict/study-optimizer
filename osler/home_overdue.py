"""Pendências com data conhecida e prévia de remanejamento dentro da carga."""
from datetime import timedelta

from .mock_exams import MockExams
from .planning import _date
from .planner_service import today_local, valid_date
from .study_models import AdaptiveProfile


CARD_LIMIT = 4
MAX_REPLAN_DAYS = 90


def overdue_activities(service, view, results=None, *, context=None, include_today=False):
    day = view['date']
    plan = view['plan']
    if plan.get('not_started'):
        return []
    if context is None:
        context = service.replanning(day, view=view)
    bookings = {r['topic_id']: r for r in context['rows']}
    today = {r['topic_id']: r for r in plan.get('optional_items', []) + plan['items']}
    entries = []
    for row in context['backlog']:
        tid = row['topic_id']
        booking = bookings.get(tid, {})
        current = today.get(tid)
        published = bool(row.get('published_balance'))
        if booking.get('date', '') >= day or row['questions'] <= 0:
            continue
        if current and (not include_today or not (published or booking)
                        or current.get('added_by_user') or current.get('extra_pending')):
            continue
        if (booking.get('manual_date') and not published and not booking.get('published_recovery')
                or any(booking.get(key) for key in ('swap_return', 'return_unavailable', 'final_review'))):
            continue
        urgent = bool(booking.get('correction') or row.get('pending_due') or row.get('priority') == 'urgente')
        entries.append((0 if urgent else 1, min(5, row['risk']), {
            'id': 'review:' + tid, 'topic_id': tid, 'kind': 'review', 'path': row['path'],
            'label': ('Reforço de prova' if booking.get('correction') else
                      'Primeiro contato' if row.get('is_new_for_day') else 'Revisão'),
            'due': max(row['source_days']) if published else booking.get('date', row['original_due']),
            'quantity': row['questions'],
            **({'recovery_date': day, 'today_quantity': current['questions']} if current else {}),
        }))
    if results is None:
        results = MockExams(service.repository).active()
    completed_area = {r['exam'].get('practice_id') for r in results}
    for row in context.get('area_practice', []):
        if row.get('confirmed_recovery') and not row.get('recovery'):
            continue
        missed = row.get('missed_date')
        if not missed or missed >= day or row['id'] in completed_area:
            continue
        entries.append((0, 1, {
            'id': 'area:' + row['id'], 'kind': 'area', 'path': [row['institution'], row['area']],
            'label': 'Treino por área', 'due': missed, 'quantity': row['questions'],
            'recovery_date': row['date'] if row['date'] >= day else None,
        }))
    return [item for _, _, item in sorted(entries, key=lambda entry: (
        entry[0], -entry[1], -_date(entry[2]['due']).toordinal(), entry[2]['path'], entry[2]['id']))]


def overdue_card(items):
    shown = items[:CARD_LIMIT]
    first_area = next((r for r in items if r['kind'] == 'area'), None)
    if first_area and first_area not in shown:
        shown[-1] = first_area
    return {'items': shown, 'total': len(items)}


def preview_overdue(service, start, selected, *, context=None, protected=(), original_context=None):
    valid_date(start)
    day = today_local().isoformat()
    tomorrow = (_date(day) + timedelta(days=1)).isoformat()
    view = context['view'] if context is not None else service.overview(day)
    profile = AdaptiveProfile(**view['profile'])
    horizon = (_date(day) + timedelta(days=547)).isoformat()
    if not max(tomorrow, profile.start_date or tomorrow) <= start <= min(profile.exam_date, horizon):
        raise ValueError('Escolha uma data a partir de amanhã, dentro da preparação.')
    source = original_context or context
    available = {item['id']: item for item in overdue_activities(
        service, source['view'] if source else view, context=source, include_today=original_context is not None
    ) if item['kind'] == 'review'}
    if not selected or len(selected) != len(set(selected)) or set(selected) - available.keys():
        raise ValueError('A lista de atrasos mudou. Confira novamente os itens selecionados.')
    chosen = [item for key, item in available.items() if key in selected]
    reviews = [item['topic_id'] for item in chosen]
    days = min(MAX_REPLAN_DAYS, (_date(profile.exam_date) - _date(start)).days + 1,
               548 - (_date(start) - _date(day)).days)
    end = (_date(start) + timedelta(days=days - 1)).isoformat()
    question_plan = service.preview_replan(start, days, 'balanced', selected=reviews, extra_questions=0,
                                           context=context, prioritize=context is not None, protected=protected)
    bookings = {r['topic_id']: r for r in view['agenda']['rows']}
    rows = []
    for row in question_plan['rows']:
        original = bookings.get(row['topic_id'], {})
        # O saldo mantém o vínculo com a prova e o teto de correções.
        provenance = {k: original[k] for k in ('correction', 'source_exam_key', 'source_exam_keys',
                      'reinforcement_policy', 'correction_daily_limit', 'shared_reservation', 'weight',
                      'doubt_only','source_doubt_keys','source_counts','group_split','published_recovery') if k in original}
        rows.append({**row, **provenance})
    dates = {'review:' + r['topic_id']: r['date'] for r in rows}
    entries = [{**item, 'date': dates.get(item['id'])} for item in chosen]
    if len(dates) == len(chosen):
        end = max(dates.values())
    if service.agenda.token() != view['planning_token']:
        raise ValueError('O plano mudou. Recalcule a prévia.')
    return {'start': start, 'end': end, 'selected_ids': selected, 'entries': entries,
            'token': view['planning_token'], 'created_day': day, 'rows': rows}


def apply_overdue(service, preview):
    if preview['token'] != service.agenda.token():
        raise ValueError('O plano mudou. Recalcule a prévia antes de aplicar.')
    fresh = preview_overdue(service, preview['start'], preview['selected_ids'])
    if fresh != preview or not fresh['rows']:
        raise ValueError('Nenhuma vaga válida nesta prévia. Confira as datas novamente.')
    return service.agenda.append(overdue_event(service, fresh), fresh['token'])


def overdue_event(service, fresh):
    return {
        'kind': 'reschedule.apply', 'scope': 'home_overdue', 'mode': 'balanced',
        'created_day': fresh['created_day'], 'start': fresh['start'], 'rows': fresh['rows'],
        'selected': [r['topic_id'] for r in fresh['rows']],
        'move_today': [i['topic_id'] for i in fresh['entries'] if i['date'] and i.get('recovery_date')],
        'cutoff': max((r['id'] for r in service.store.events()), default=0),
    }
