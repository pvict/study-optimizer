"""Estilos compartilhados e fonte local; sem scripts ou recursos remotos."""
from functools import lru_cache
from pathlib import Path
import streamlit as st
from .bento import area_styles


@lru_cache(maxsize=1)
def _stylesheet():
    folder=Path(__file__).parent
    styles=[(folder/name).read_text(encoding='utf-8') for name in ('study.css','bento.css')]
    styles.extend((area_styles(), (folder/'ritmo.css').read_text(encoding='utf-8')))
    return '<style>'+'\n'.join(styles)+'</style>'


def apply_study_style():
    st.html(_stylesheet())
    if st.context.theme.type=='dark':
        st.html('<style>body>[data-testid="stDialog"]{color-scheme:dark}</style>')


@lru_cache(maxsize=1)
def _theme_toggle():
    folder=Path(__file__).parent
    return st.components.v2.component(
        'ritmo_theme_toggle',html=(folder/'theme_toggle.html').read_text(encoding='utf-8'),
        js=(folder/'theme_toggle.js').read_text(encoding='utf-8'),isolate_styles=False,
    )


def render_theme_toggle():
    _theme_toggle()(key='ritmo_theme_toggle',width='content',height='content')
