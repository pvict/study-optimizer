"""Previsão compacta do calendário de Hoje, usando as mesmas agendas do app."""
from calendar import Calendar
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import streamlit as st

from .error_cards_service import ErrorCardsService
from .rplus import RPlusService
from .study_dashboard import date_label


_MONTHS = ('janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho',
           'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro')


def _quantity(n, singular, plural):
    return f"{n:,}".replace(',', '.') + ' ' + (singular if n == 1 else plural)


def _calendar_activity(service, view, today, horizon, mock_dates, results):
    current = today.isoformat()
    notes = defaultdict(list)
    for row in service.exam_dates(as_of=current):
        notes[row['date']].append(f"{row['label']} · {row['institution']}")
    full_results = {r['exam']['day'] for r in results if not r['exam'].get('practice_id')}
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
        if plan['kind'] == 'descanso':
            rest_days.add(day)

    rplus = RPlusService(service)
    for row in rplus.plan(view, weeks=(horizon+12)//7):
        notes[row['date']].append(f"R+ · {_quantity(row['questions'], 'questão', 'questões')}")
    for row in rplus.results():
        notes[row['day']].append(f"R+ · {_quantity(row['questions'], 'questão feita', 'questões feitas')}")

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
    return notes, rest_days


@lru_cache(maxsize=1)
def _calendar_component():
    source = Path(__file__).with_name('home_calendar.js').read_text(encoding='utf-8')
    return st.components.v2.component(
        'ritmo_home_calendar', html='<div class="o-ritmo-calendar-month"></div>',
        js=source, isolate_styles=False,
    )


def render_month(service, view, today, mock_dates, results):
    days = list(Calendar().itermonthdates(today.year, today.month))
    stamp = (service.repository.db_path, view['date'], view['planning_token'])
    cached = st.session_state.get('ritmo_home_calendar_preview')
    if not cached or cached[0] != stamp:
        notes, rest_days = _calendar_activity(service, view, today, (days[-1]-today).days+1, mock_dates, results)
        cells = []
        for day in days:
            key = day.isoformat()
            activity = list(dict.fromkeys(notes[key]))
            cells.append({
                'date': key, 'day': day.day, 'label': date_label(key),
                'outside': day.month != today.month, 'today': day == today,
                'heading': f'{day:%d/%m}' + (' · Previsão' if day > today and activity else ''),
                'booked': bool(activity), 'lines': activity or ['Descanso' if key in rest_days else 'Sem atividades'],
            })
        cached = (stamp, {'title': f'{_MONTHS[today.month-1]} de {today.year}', 'cells': cells})
        st.session_state['ritmo_home_calendar_preview'] = cached
    _calendar_component()(data=cached[1], key='ritmo_home_calendar_preview', height='content')
