"""Previsão compacta do calendário de Hoje, usando as mesmas agendas do app."""
from calendar import Calendar
from functools import lru_cache
from pathlib import Path

import streamlit as st

from .home_calendar import calendar_activity
from .study_dashboard import date_label


_MONTHS = ('janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho',
           'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro')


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
        notes, rest_days, _, _ = calendar_activity(service, view, today, (days[-1]-today).days+1, mock_dates, results)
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
