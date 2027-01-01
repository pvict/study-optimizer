"""Atividades para o resumo do mês, sem dependências da interface."""
from collections import defaultdict

from .error_cards_service import ErrorCardsService
from .rplus import RPlusService
from .study_feedback import block_label


def _quantity(n, singular, plural):
    return f"{n:,}".replace(',', '.') + ' ' + (singular if n == 1 else plural)


def calendar_activity(service, view, today, horizon, mock_dates, results):
    current = today.isoformat()
    notes = defaultdict(list)
    for row in service.exam_dates(as_of=current):
        notes[row['date']].append(f"{row['label']} · {row['institution']}")
    full_results = {r['exam']['day'] for r in results if not r['exam'].get('practice_id')}
    area_exam_keys = {r['exam_key'] for r in results if r['exam'].get('practice_id')}
    for day, names in mock_dates.items():
        if day >= current and day not in full_results:
            notes[day].extend(names)
    for row in results:
        exam = row['exam']
        label = 'Treino feito' if exam.get('practice_id') else 'Simulado feito'
        notes[exam['day']].append(f"{label} · {exam['name']}")
    for row in service.exam_learning_agenda():
        if row['exam_key'] and row['date'] >= current and (row['needs_details'] or row['stale']):
            notes[row['date']].append('Corrigir · '+row['name'])

    done = defaultdict(int)
    for session in view['sessions']:
        entry = session['entry']
        if entry['kind'] == 'bloco':
            done[entry['day']] += entry['questions']
    for day, n in done.items():
        if n and day <= current:
            notes[day].append(_quantity(n, 'questão feita', 'questões feitas'))

    rest_days = set()
    blocks = {}
    for plan in service.calendar(horizon, view=view):
        day = plan['date']
        mode = plan.get('routine_override', {}).get('mode')
        if mode == 'external_day':
            remaining = plan['routine_override']['external_target'] - plan['routine_override']['external_done']
            if remaining > 0:
                notes[day].append('Osler · '+_quantity(remaining, 'revisão', 'revisões'))
        if mode in {'mock_day', 'mock_reserved'} and not notes[day]:
            notes[day].append('Dia de simulado')
        for task in plan.get('area_tasks', []):
            if not task['completed']:
                notes[day].append(f"Treino · {task['institution']} · {task['area']}")
        items = plan['items']
        total = sum(item['questions'] for item in items)
        if total:
            first = items[0]['path'][-1]
            more = f' +{len(items)-1}' if len(items)>1 else ''
            notes[day].append(f"{_quantity(total, 'questão', 'questões')} · {first}{more}")
            blocks[day] = [(item['path'], item['questions'], block_label(item, area_exam_keys)) for item in items]
        if plan['kind'] == 'descanso':
            rest_days.add(day)

    rplus = RPlusService(service)
    rplus_days = defaultdict(list)
    for row in rplus.plan(view, weeks=min(12, (horizon+12)//7)):
        label = 'R+ · Recuperação' if row.get('missed_date') else 'R+'
        rplus_days[row['date']].append(f"{label} · {row['path'][-1]} · {_quantity(row['questions'], 'questão', 'questões')}")
    for row in rplus.results():
        rplus_days[row['day']].append(f"R+ · {row['path'][-1]} · {_quantity(row['questions'], 'questão feita', 'questões feitas')}")
    for day, activities in rplus_days.items():
        notes[day].extend(activities)

    cards = ErrorCardsService(service.repository)
    card_view = cards.overview(current, question_view=view)
    for row in cards.forecast(card_view, horizon)['days']:
        if row['date'] > current and row['cards']:
            notes[row['date']].append(_quantity(row['cards'], 'flashcard', 'flashcards'))
    pending = sum(item['planned'] for item in card_view['items'])
    if pending:
        notes[current].append(_quantity(pending, 'flashcard', 'flashcards'))
    cards_done = defaultdict(int)
    for row in card_view['history']:
        cards_done[row['day']] += row['covered']+row['repeats']
    for day, n in cards_done.items():
        if n:
            notes[day].append(_quantity(n, 'flashcard feito', 'flashcards feitos'))
    return notes, rest_days, blocks, rplus_days
