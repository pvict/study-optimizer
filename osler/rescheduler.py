"""Revisões e decks na mesma prévia. Uma confirmação, uma transação SQLite."""
from datetime import timedelta

from .card_rescheduling import ordered_decks, propose
from .error_cards_service import ErrorCardsService
from .exam_goals import active_exams
from .home_overdue import overdue_activities, overdue_event, preview_overdue
from .planner_service import today_local
from .training_recovery import pending_sessions, propose_sessions, public_item


def _can_add(view):
    plan = view['plan']
    return (not plan.get('not_started') and plan['kind'] != 'descanso'
            and plan.get('routine_override', {}).get('mode') not in {
                'external_day','mock_day','mock_reserved','final_review','final_rest'})


def add_overdue_today(service, *, day, topic_id, token):
    if day != today_local().isoformat() or token != service.agenda.token():
        raise ValueError('O dia ou o plano mudou. Atualize o Reagendador.')
    view = service.overview(day)
    if not _can_add(view) or any(i['topic_id']==topic_id for i in view['plan']['items']+view['plan'].get('optional_items',[])):
        raise ValueError('O tema já está no plano ou o dia está protegido.')
    item = next((i for i in overdue_activities(service,view)
                 if i['kind']=='review' and i['topic_id']==topic_id), None)
    if not item or token != service.agenda.token():
        raise ValueError('Essa pendência mudou. Atualize o Reagendador.')
    return service.add_topic(day, topic_id, item['quantity'], view['day']['revision'],
                             over_limit=True, expected_token=token)


def _context(service):
    day = today_local().isoformat()
    view = service.overview(day)
    context = service.replanning(day, view=view)
    cards = ErrorCardsService(service.repository)
    queue = cards.overview(day, question_view=view)
    if service.agenda.token() != view['planning_token']:
        raise ValueError('Os registros mudaram. Atualize o Reagendador.')
    return context, cards, queue


def status(service):
    context, _, queue = _context(service)
    view = context['view']
    today = today_local()
    items = overdue_activities(service, view, context=context, include_today=True)
    due = {i['topic_id']: i for i in queue['overdue']}
    ranked = ordered_decks(queue['overdue'], queue['overdue'], queue['history'], view['date'])
    return {
        'day': view['date'], 'token': view['planning_token'],
        'can_add_today': _can_add(view),
        'today_volume': view['plan']['done_questions'] + view['plan']['questions'],
        'earliest': max((today + timedelta(days=1)).isoformat(), view['profile']['start_date'] or ''),
        'last': min(view['profile']['exam_date'], (today + timedelta(days=547)).isoformat()),
        'reviews': [i for i in items if i['kind'] == 'review'],
        'trainings': [public_item(r) for r in pending_sessions(service, view)],
        'decks': [{'path': i['path'], 'due': due[i['topic_id']]['due'],
                   'quantity': i['overdue_cards'], 'label': 'Deck'} for i in ranked],
        'cards_available': bool(queue['active'] and queue['remaining']),
        'weekly': view['profile']['weekly_questions'], 'daily_cards': queue['settings']['daily'],
    }


def preview_schedule(service, *, token, start, selected, cards, preserve_dates, trainings=()):
    if not selected and not cards and not trainings:
        raise ValueError('Escolha pelo menos uma atividade para montar a prévia.')
    if token != service.agenda.token():
        raise ValueError('Seu plano mudou. Atualize o Reagendador antes de continuar.')
    context, card_service, queue = _context(service)
    original = context
    view = context['view']
    protected = {exam['target']['exam_date'] for exam in active_exams(service.repository)}
    events = []
    summary = {'reviews': [], 'moves': [], 'schedule': [], 'carry': [], 'trainings': [], 'day': view['date']}
    if trainings:
        entries, event = propose_sessions(service, view, queue, trainings, start)
        summary['trainings'] = entries
        if event['moves']:
            events.append(event)
            if (selected or cards) and any(m['kind']!='rplus' for m in event['moves']):
                agenda = service.agenda.active(view['sessions'], view['date'], proposed=event)
                view = service.overview(view['date'], _agenda_override=agenda)
                context = service.replanning(view['date'], view=view)
                if cards:
                    queue = card_service.overview(view['date'], question_view=view)
    if selected:
        plan = preview_overdue(service, start, selected, context=context, protected=protected, original_context=original)
        summary['reviews'] = plan['entries']
        if plan['rows']:
            event = overdue_event(service, plan)
            initial = original['view']
            if event['move_today'] and not initial['plan'].get('daily_anchor_id'):
                from .rplus import RPlusService
                anchor = service.agenda.daily_payload(initial, rplus=RPlusService(service).daily_commitment(initial))
                if isinstance(anchor, dict):
                    events.insert(0, anchor)
            events.append(event)
    if cards:
        if not queue['active'] or not queue['remaining']:
            raise ValueError('Não há flashcards pendentes nesta passagem.')
        recovery = view['agenda'].get('quantity_recovery')
        def capacity(date):
            return card_service.reschedule_capacity(date, queue['routine'], queue['settings'],
                                                    recovery, queue['snapshot_id'])
        schedule = propose(queue, capacity, preserve_dates=preserve_dates)
        future = [row for row in schedule['rows'] if row['date'] > view['date']]
        summary.update(schedule=future, moves=schedule['moves'], carry=schedule['carry'],
                       cards_end=schedule['end'], unassigned=schedule['unassigned'])
        if future:
            schedule['today_budget'] = max(schedule['today_budget'], sum(i['planned'] for i in queue['items']))
            fields = ('day','end','snapshot_id','settings_id','today_budget','rows','carry')
            events.append({'kind': 'error_cards.reschedule', **{k: schedule[k] for k in fields}})
    if token != service.agenda.token() or today_local().isoformat() != view['date']:
        raise ValueError('A agenda mudou durante o cálculo. Atualize o Reagendador.')
    summary['can_apply'] = bool(events)
    return {'token': token, 'events': events, 'summary': summary}


def apply_schedule(service, plan):
    if plan['summary']['day'] != today_local().isoformat() or plan['token'] != service.agenda.token():
        raise ValueError('O dia ou a agenda mudou. Atualize a página e refaça a prévia.')
    if not plan['events']:
        raise ValueError('Nenhuma vaga disponível para aplicar.')
    # study_plan_runs guarda ambos os tipos. O token inclui a fila de cards,
    # os registros, as reservas e as revisões de configuração dos dias.
    *before, last = plan['events']
    return service.agenda.append(last, plan['token'], before=before)
