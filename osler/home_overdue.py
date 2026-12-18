"""Pendências com data conhecida e prévia de remanejamento dentro da carga."""
from datetime import timedelta

from .mock_exams import MockExams
from .mock_feedback import pending_feedback, schedule_feedback
from .planning import _date
from .planner_service import today_local, valid_date
from .study_models import AdaptiveProfile


CARD_LIMIT = 4
MAX_REPLAN_DAYS = 90


def overdue_activities(service, view, results=None):
    day = view['date']
    plan = view['plan']
    if plan.get('not_started'):
        return []
    context = service.replanning(day, view=view)
    bookings = {r['topic_id']: r for r in context['rows']}
    today_ids = {r['topic_id'] for r in plan['items'] + plan.get('optional_items', [])}
    entries = []
    for row in context['backlog']:
        tid = row['topic_id']
        booking = bookings.get(tid, {})
        if (tid in today_ids or booking.get('date', '') >= day or row['questions'] <= 0 or
                any(booking.get(key) for key in ('manual_date', 'swap_return', 'return_unavailable', 'final_review'))):
            continue
        urgent = bool(booking.get('correction') or row.get('pending_due') or row.get('priority') == 'urgente')
        entries.append((0 if urgent else 1, min(5, row['risk']), {
            'id': 'review:' + tid, 'topic_id': tid, 'kind': 'review', 'path': row['path'],
            'label': 'Reforço de prova' if booking.get('correction') else 'Revisão',
            'due': booking.get('date', row['original_due']), 'quantity': row['questions'],
        }))
    records = service.agenda.records()
    if results is None:
        results = MockExams(service.repository).active()
    completed_area = {r['exam'].get('practice_id') for r in results}
    for row in context.get('area_practice', []):
        missed = row.get('missed_date')
        if not missed or missed >= day or row['id'] in completed_area:
            continue
        entries.append((0, 1, {
            'id': 'area:' + row['id'], 'kind': 'area', 'path': [row['institution'], row['area']],
            'label': 'Treino por área', 'due': missed, 'quantity': row['questions'],
            'recovery_date': row['date'] if row['date'] >= day else None,
        }))
    for row in pending_feedback(records, results, day):
        if row['date'] < day:
            entries.append((0, min(5, row.get('weight', 0)), {
                'id': 'feedback:' + row['feedback_id'], 'kind': 'feedback', 'path': row['path'],
                'label': 'Correção de gabarito', 'due': row['date'], 'exam': row['name'],
            }))
    return [item for _, _, item in sorted(entries, key=lambda entry: (
        entry[0], -entry[1], -_date(entry[2]['due']).toordinal(), entry[2]['path'], entry[2]['id']))]


def overdue_card(items):
    shown = items[:CARD_LIMIT]
    first_area = next((r for r in items if r['kind'] == 'area'), None)
    if first_area and first_area not in shown:
        shown[-1] = first_area
    return {'items': shown, 'total': len(items)}


def preview_overdue(service, start, selected):
    valid_date(start)
    day = today_local().isoformat()
    tomorrow = (_date(day) + timedelta(days=1)).isoformat()
    view = service.overview(day)
    profile = AdaptiveProfile(**view['profile'])
    horizon = (_date(day) + timedelta(days=547)).isoformat()
    if not max(tomorrow, profile.start_date or tomorrow) <= start <= min(profile.exam_date, horizon):
        raise ValueError('Escolha uma data a partir de amanhã, dentro da preparação.')
    available = {item['id']: item for item in overdue_activities(service, view) if item['kind'] != 'area'}
    if not selected or len(selected) != len(set(selected)) or set(selected) - available.keys():
        raise ValueError('A lista de atrasos mudou. Confira novamente os itens selecionados.')
    chosen = [item for key, item in available.items() if key in selected]
    reviews = [item['topic_id'] for item in chosen if item['kind'] == 'review']
    days = min(MAX_REPLAN_DAYS, (_date(profile.exam_date) - _date(start)).days + 1,
               548 - (_date(start) - _date(day)).days)
    end = (_date(start) + timedelta(days=days - 1)).isoformat()
    question_plan = service.preview_replan(start, days, 'balanced', selected=reviews, extra_questions=0) if reviews else {}
    bookings = {r['topic_id']: r for r in view['agenda']['rows']}
    rows = []
    for row in question_plan.get('rows', []):
        original = bookings.get(row['topic_id'], {})
        # O saldo mantém o vínculo com a prova e o teto de correções.
        provenance = {k: original[k] for k in ('correction', 'source_exam_key', 'source_exam_keys',
                      'reinforcement_policy', 'correction_daily_limit', 'shared_reservation', 'weight') if k in original}
        rows.append({**row, **provenance})
    selected_feedback = {item['id'].split(':', 1)[1] for item in chosen if item['kind'] == 'feedback'}
    feedback_rows = []
    if selected_feedback:
        feedback = pending_feedback(service.agenda.records(), MockExams(service.repository).active(), day)
        feedback_rows, _ = schedule_feedback(
            [r for r in feedback if r['feedback_id'] in selected_feedback], start, profile, service.store.days(),
            view['agenda']['overrides'], reserved=[r for r in feedback if r['feedback_id'] not in selected_feedback], days=days)
    dates = {'review:' + r['topic_id']: r['date'] for r in rows}
    dates.update({'feedback:' + r['feedback_id']: r['date'] for r in feedback_rows})
    entries = [{**item, 'date': dates.get(item['id'])} for item in chosen]
    if len(dates) == len(chosen):
        end = max(dates.values())
    if service.agenda.token() != view['planning_token']:
        raise ValueError('O plano mudou. Recalcule a prévia.')
    return {'start': start, 'end': end, 'selected_ids': selected, 'entries': entries,
            'token': view['planning_token'], 'created_day': day, 'rows': rows, 'feedback_rows': feedback_rows}


def apply_overdue(service, preview):
    if preview['token'] != service.agenda.token():
        raise ValueError('O plano mudou. Recalcule a prévia antes de aplicar.')
    fresh = preview_overdue(service, preview['start'], preview['selected_ids'])
    if fresh != preview or not (fresh['rows'] or fresh['feedback_rows']):
        raise ValueError('Nenhuma vaga válida nesta prévia. Confira as datas novamente.')
    return service.agenda.append({
        'kind': 'reschedule.apply', 'scope': 'home_overdue', 'mode': 'balanced',
        'created_day': fresh['created_day'], 'start': fresh['start'], 'rows': fresh['rows'],
        'feedback_rows': fresh['feedback_rows'], 'selected': [r['topic_id'] for r in fresh['rows']],
        'cutoff': max((r['id'] for r in service.store.events()), default=0),
    }, fresh['token'])
