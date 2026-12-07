from osler.study_models import StudyEntry
from osler.planner_service import today_local
from test_daily_excess import configured


def _optional(plan):
    return {i['topic_id']:i['questions'] for i in plan['optional_items']}


def test_overage_keeps_original_unfinished_topics_optional_and_future(tmp_path,monkeypatch):
    s=configured(tmp_path,monkeypatch)
    day=today_local().isoformat()
    initial=s.overview(day);s.remember_day(initial)
    original=initial['plan']['items']
    assert len(original)==6 and initial['plan']['target_questions']==120
    for k,item in enumerate(original[:4]):
        s.save_entry(StudyEntry(item['path'],day,30,25),f'block-{k}')
        s.remember_day(s.overview(day))
    view=s.overview(day);p=view['plan']
    assert p['done_questions']==120 and p['questions']==0 and not p['items']
    assert _optional(p)=={i['topic_id']:i['questions'] for i in original[4:]}
    assert p['optional_questions']==40
    assert p['target_questions']==120
    calendar=s.calendar(30,view=view)
    assert not calendar[0]['items']
    assert {i['topic_id'] for i in original[4:]} <= {i['topic_id'] for d in calendar[1:] for i in d['items']}
    s.save_entry(StudyEntry(original[4]['path'],day,original[4]['questions'],17),'manual-optional')
    after=s.overview(day)['plan']
    assert after['done_questions']==140 and after['target_questions']==120 and not after['items']
    assert _optional(after)=={original[5]['topic_id']:original[5]['questions']}


def test_partially_funded_block_retains_original_dose_as_optional_balance(tmp_path,monkeypatch):
    s=configured(tmp_path,monkeypatch)
    day=today_local().isoformat()
    before=s.overview(day);s.remember_day(before)
    first=before['plan']['items'][0]
    s.save_entry(StudyEntry(first['path'],day,first['questions']+5,20),'first')
    p=s.overview(day)['plan']
    assert p['done_questions']+p['questions']==120
    assert p['optional_questions']==5
    optional=p['optional_items'][0]
    mandatory=next(i for i in p['items'] if i['topic_id']==optional['topic_id'])
    assert mandatory['questions']==15 and mandatory['optional_questions']==5
    assert optional['questions']==5 and optional['original_remaining']==20


def test_explicit_rest_removes_optional_blocks(tmp_path,monkeypatch):
    s=configured(tmp_path,monkeypatch)
    day=today_local().isoformat()
    before=s.overview(day);s.remember_day(before)
    s.save_entry(StudyEntry(before['plan']['items'][0]['path'],day,120,100),'large')
    assert s.overview(day)['plan']['optional_items']
    s.configure_day(day,120,'descanso',0)
    assert s.overview(day)['plan']['optional_items']==[]

def test_today_shows_original_optional_blocks_with_direct_registration(tmp_path,monkeypatch):
    from streamlit.testing.v1 import AppTest
    from osler.adaptive_service import AdaptiveService
    from test_adaptive_planning import topic
    s=configured(tmp_path,monkeypatch)
    day=today_local().isoformat()
    before=s.overview(day);s.remember_day(before)
    original=before['plan']['items']
    for k,item in enumerate(original[:4]):
        s.save_entry(StudyEntry(item['path'],day,30,25),f'block-{k}')
    topics=[{**topic(name),'is_leaf':True} for name in 'ABCDEF']
    monkeypatch.setattr(AdaptiveService,'catalog',lambda *args,**kwargs:(topics,{}))
    monkeypatch.setenv('OPTIONAL_ROOT',str(tmp_path))
    app=AppTest.from_string("""
import os
import streamlit as st
from osler.storage import Repository
from osler.adaptive_service import AdaptiveService
from osler.study_day_ui import render_study_day
def register(topic,quantity,mode):
    st.session_state['registration']=(topic,quantity,mode)
st.session_state.setdefault('today_blocks_tab','Opcionais')
render_study_day(AdaptiveService(Repository(os.environ['OPTIONAL_ROOT'])),register,lambda *args:None)
""",default_timeout=60).run()
    assert not app.exception
    assert any('Opcionais do plano original' in h.value for h in app.subheader)
    for item in original[4:]:
        assert app.button(key='today_optional_'+item['topic_id']).label=='Registrar opcional'
    app.button(key='today_optional_'+original[4]['topic_id']).click().run()
    assert not app.exception
    assert app.session_state['registration'][:2]==(original[4]['topic_id'],original[4]['questions'])

def test_optional_questions_answered_within_original_dose_are_not_extra_excess(tmp_path,monkeypatch):
    s=configured(tmp_path,monkeypatch)
    day=today_local().isoformat()
    initial=s.overview(day);s.remember_day(initial)
    first, *others=initial['plan']['items']
    s.save_entry(StudyEntry(first['path'],day,first['questions']+5,20),'first')
    after=s.overview(day);s.remember_day(after)
    last=others[-1]
    assert _optional(after['plan'])=={last['topic_id']:5}
    s.save_entry(StudyEntry(last['path'],day,last['questions'],15),'full-original')
    assert s.overview(day)['plan']['excess_done_questions']==5

def test_optional_review_not_fictitious_overdue_when_user_closes_after_last_result(tmp_path,monkeypatch):
    from datetime import timedelta
    s=configured(tmp_path,monkeypatch)
    today=today_local()
    day=today.isoformat()
    prior=(today-timedelta(days=14)).isoformat()
    # Known contacts ensure the backlog checks the daily proposal (rather
    # than skipping unopened themes).
    for name in 'ABCDEF':
        s.save_entry(StudyEntry(['Área',name],prior,20,8),f'prior-{name}')
    before=s.overview(day)
    # Revisions-only day so these known themes make up its plan.
    from dataclasses import replace
    from osler.study_models import AdaptiveProfile
    record=s.store.profile()
    s.store.save_profile(replace(AdaptiveProfile(**record['profile']),new_share=0),record['id'])
    before=s.overview(day);s.remember_day(before)
    assert len(before['plan']['items'])>1
    first=before['plan']['items'][0]
    s.save_entry(StudyEntry(first['path'],day,120,90),'oversize')
    assert s.overview(day)['plan']['optional_items']
    # Simulate closing immediately without a new daily capture.
    tomorrow=(today+timedelta(days=1)).isoformat()
    backlog=s.replanning(tomorrow)['backlog']
    optional_ids={i['topic_id'] for i in s.overview(day)['plan']['optional_items']}
    for row in backlog:
        if row['topic_id'] in optional_ids:
            assert row['missed_questions']==0 and day not in row['source_days']

def test_explicitly_closed_theme_is_not_resurrected_as_optional(tmp_path,monkeypatch):
    from test_planner_completion import setup_plan
    s,_=setup_plan(tmp_path,monkeypatch)
    day=today_local().isoformat()
    before=s.overview(day);s.remember_day(before)
    s.skip_planner_complement(day,'A',s.agenda.token())
    p=s.overview(day)['plan']
    assert 'A' not in _optional(p)
    assert 'A' not in {i['topic_id'] for i in p['items']}
