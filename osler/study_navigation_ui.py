"""Navegação principal e subseções do Ritmo R1."""
from functools import lru_cache
import os
from pathlib import Path
import re

import streamlit as st


MAIN = {'Plano de questões', 'Diminuir revisões', 'Ferramentas', 'Atualizar dados'}
PROGRESS = {'Evolução', 'Temas em atenção', 'Temas e estatísticas', 'Mentor', 'Registrar resultados'}
CONFIG = {'Ajustes', 'Agrupamentos'}


@lru_cache(maxsize=1)
def brand_markup():
    symbol = (Path(__file__).resolve().parents[1] / 'static' / 'ritmo-r1.svg').read_text(encoding='utf-8')
    symbol = re.sub(r'role="img" aria-label="[^"]+"', 'aria-hidden="true"', symbol)
    return f'<div class="o-brand">{symbol}<strong>Ritmo R1</strong></div>'


def go_view(main, adaptive=None):
    if main not in MAIN:
        raise ValueError('Tela desconhecida.')
    if st.session_state.get('main_view') == 'Atualizar dados' and main != 'Atualizar dados':
        from .data_updates_ui import preserve_updates_drafts
        preserve_updates_drafts()
    st.session_state['main_view'] = main
    if adaptive is not None:
        st.session_state['adaptive_view'] = adaptive


def register_view():
    from .adaptive_ui import _go_record
    go_view('Plano de questões', st.session_state.get('adaptive_view') or 'Meu dia')
    _go_record(None, 20)


def show_records():
    go_view('Plano de questões', 'Registrar resultados')
    st.session_state['study_quick'] = False
    st.session_state.pop('study_saved',None)


def _destination(label, key, icon, main, view=None, *, active=None):
    if active is None:
        active = st.session_state['main_view'] == main and (
            view is None or st.session_state['adaptive_view'] == view
        )
    with st.container(key=('nav_active_' if active else 'nav_idle_') + key):
        st.button(label, key='nav_'+key, icon=icon, on_click=go_view, args=(main, view), width='stretch')


def render_navigation():
    from .study_style import render_theme_toggle

    if st.session_state.get('main_view') not in MAIN:
        st.session_state['main_view'] = 'Plano de questões'
    st.session_state.setdefault('adaptive_view', 'Meu dia')
    main, view = st.session_state['main_view'], st.session_state['adaptive_view']
    if st.session_state.get('study_quick') and view=='Registrar resultados':
        view=st.session_state.get('study_origin','Meu dia')
    with st.sidebar, st.container(key='bento_sidebar'):
        st.markdown(brand_markup(), unsafe_allow_html=True)
        st.caption('Estudo')
        _destination('Hoje', 'today', ':material/home:', 'Plano de questões', 'Meu dia',
                     active=main=='Plano de questões' and view=='Meu dia')
        _destination('Agenda', 'calendar', ':material/calendar_month:', 'Plano de questões', 'Calendário',
                     active=main=='Plano de questões' and view=='Calendário')
        _destination('Provas', 'mocks', ':material/assignment:', 'Plano de questões', 'Simulados',
                     active=main=='Plano de questões' and view=='Simulados')
        _destination('Progresso', 'evolution', ':material/monitoring:', 'Plano de questões', 'Evolução',
                     active=main=='Plano de questões' and view in PROGRESS)
        st.caption('Ferramentas')
        _destination('Flashcards', 'flashcards', ':material/style:', 'Diminuir revisões')
        _destination('Configuração e dados', 'settings', ':material/tune:', 'Plano de questões', 'Ajustes',
                     active=main in {'Ferramentas','Atualizar dados'} or main=='Plano de questões' and view in CONFIG)
    with st.sidebar, st.container(key='sidebar_appearance'):
        render_theme_toggle()
    return main


def _section_button(label, key, callback, current=False, args=()):
    st.button(label,key=key,type='primary' if current else 'tertiary',on_click=callback,args=args)


def render_progress_nav(view):
    with st.container(key='ritmo_progress_nav',horizontal=True,gap='small'):
        for label,key,route in (
            ('Evolução','progress_evolution','Evolução'),
            ('Em atenção','nav_attention','Temas em atenção'),
            ('Temas','nav_topics','Temas e estatísticas'),
            ('Mentor','nav_mentor','Mentor'),
        ):
            _section_button(label,key,go_view,view==route,('Plano de questões',route))
        _section_button('Registros','progress_records',show_records,view=='Registrar resultados')


def open_library(section):
    st.session_state['advanced_view']=section
    go_view('Ferramentas')


def render_config_nav(main, view=None):
    screen=st.session_state.get('advanced_view')
    with st.container(key='ritmo_config_nav',horizontal=True,gap='small'):
        _section_button('Rotina','config_routine',go_view,view=='Ajustes',('Plano de questões','Ajustes'))
        _section_button('Importar','nav_updates',go_view,main=='Atualizar dados',('Atualizar dados',))
        _section_button('Agrupamentos','nav_grouping',go_view,view=='Agrupamentos',('Plano de questões','Agrupamentos'))
        _section_button('Biblioteca','nav_files',open_library,main=='Ferramentas' and screen!='Backup e restauração',('Dados e classificação',))
        _section_button('Backup','open_backup',open_library,main=='Ferramentas' and screen=='Backup e restauração',('Backup e restauração',))


def render_app_preferences():
    with st.expander('Interface e acesso'):
        st.toggle('Mostrar explicações', key='show_explanations', value=False)
        online=os.environ.get('OSLER_CLOUD')=='1'
        st.caption(('Seus dados ficam no seu armazenamento online privado.' if online else 'Tudo fica no seu computador.')
                   +' As ações na Osler continuam sendo feitas por você.')
        if online and st.session_state.get('_cloud_auth_mode','password')=='password' and st.button(
            'Sair do aplicativo',key='cloud_sign_out'
        ):
            st.session_state.clear()
            st.rerun()
