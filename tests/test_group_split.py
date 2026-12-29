from copy import deepcopy
from datetime import timedelta

import pytest

from osler.adaptive_service import AdaptiveService
from osler.group_split import apply_split, preview_split
from osler.models import stable_topic_id
from osler.planner_service import today_local
from osler.storage import Repository
from osler.study_models import AdaptiveProfile, StudyDay, StudyEntry


@pytest.fixture
def split_setup(tmp_path, monkeypatch):
    current = today_local()
    day = current.isoformat()
    parent = ['Clínica Médica', 'Reumatologia', 'Artropatias de teste']
    paths = [parent + [name] for name in ('Artrite A', 'Artrite B', 'Artrite C', 'Artrite D')]
    other = ['Clínica Médica', 'Cardiologia', 'Outro tema']
    def topic(path, total, leaf=True):
        return {'topic_id':stable_topic_id(path), 'path':path, 'total':total, 'answered_pdf':0, 'report_date':day,
                'pdf_accuracy':{'value':None,'operator':None,'raw':'—'}, 'studied_cards':None, 'is_leaf':leaf,
                'is_practice_unit':leaf}
    catalog = [topic(parent,61,False), *(topic(path,n) for path,n in zip(paths,(20,20,20,1))), topic(other,30)]
    monkeypatch.setattr(AdaptiveService, 'catalog', lambda self, day, include_parents=False: (
        deepcopy(catalog if include_parents else catalog[1:]), {'qbank':None,'flashcards':None}))
    service = AdaptiveService(Repository(tmp_path))
    data = [{'id':1,'observed_date':day,'institutions':['USP'],'unit':'questoes',
             'rows':[{'path':parent,'value':4}, *({'path':path,'value':1} for path in paths), {'path':other,'value':4}]}]
    monkeypatch.setattr(type(service.guide), 'datasets', lambda self: deepcopy(data))
    profile = AdaptiveProfile(review_strategy='coverage_v3', grouping_mode='balanced', workload_mode='adaptive',
                              institution_weights={'USP':1}, max_questions=80, max_topics=6, new_share=.65,
                              start_date=day, exam_date=(current+timedelta(days=45)).isoformat())
    service.store.save_profile(profile,0)
    rest = (current+timedelta(days=1)).isoformat()
    service.store.save_day(rest,StudyDay(kind='descanso'),0)
    return service, day, rest, stable_topic_id(parent), stable_topic_id(other)


@pytest.mark.parametrize('over_limit', [False, True])
def test_extra_subtopic_preserves_published_group_and_other_topics(split_setup, over_limit):
    service, day, _, group, _ = split_setup
    original = service.overview(day)
    service.remember_day(original)
    items = original['plan']['items']
    member = next(row for row in items if row['topic_id'] == group)['group_members'][0]
    service.add_topic(day, member, 5, 0, over_limit=over_limit)
    view = service.overview(day)
    plan = view['plan']
    expected = {row['topic_id']:row['questions'] for row in items}
    assert {row['topic_id']:row['questions'] for row in plan['items']} == {**expected, member:5}
    assert not plan['optional_items']
    service.remember_day(view)
    child = next(row for row in plan['items'] if row['topic_id'] == member)
    service.save_entry(StudyEntry(child['path'], day, 9, 6), 'extra-child')
    after = service.overview(day)['plan']
    assert {row['topic_id']:row['questions'] for row in after['items']} == expected
    assert not after['optional_items']


@pytest.mark.parametrize('remembered', [False, True])
def test_split_reserves_individual_blocks_and_keeps_todays_other_blocks(split_setup, remembered):
    service, day, rest, group, other = split_setup
    before = service.overview(day)
    assert group in {r['topic_id'] for r in before['plan']['items']}
    assert other in {r['topic_id'] for r in before['plan']['items']}
    if remembered:
        service.remember_day(before)
    token = service.agenda.token()
    preview = preview_split(service,group,day,8,2)
    assert service.agenda.token() == token
    assert preview['can_apply'], preview
    assert preview['after'] == 25
    assert rest not in [r['date'] for r in preview['event']['rows']]
    event_id = apply_split(service,preview)
    with pytest.raises(ValueError,match='nova prévia'):
        apply_split(service,preview)
    after = service.overview(day)
    assert group not in {r['topic_id'] for r in after['plan']['items']}
    expected_other = next(r['questions'] for r in before['plan']['items'] if r['topic_id']==other)
    assert next(r['questions'] for r in after['plan']['items'] if r['topic_id']==other)==expected_other
    projection = service.calendar(10,view=after)
    scheduled = {(p['date'], r['topic_id']):r['questions'] for p in projection for r in p['items'] if r.get('group_split')}
    assert scheduled == {(r['date'],r['topic_id']):r['questions'] for r in preview['event']['rows']}
    assert not service.store.events()
    service.cancel_replan(event_id)
    assert group in {r['topic_id'] for r in service.overview(day)['plan']['items']}


def test_planned_group_records_individual_accuracy_and_credits_the_block_once(split_setup):
    from osler.grouped_extra import record_grouped_extra
    from osler.progress_report import history

    service, day, _, group, _ = split_setup
    before = service.overview(day)
    slot = next(row for row in before['plan']['items'] if row['topic_id']==group)
    a,b = slot['group_members'][:2]
    n = slot['questions']
    saved = record_grouped_extra(service,group,{a:(n-1,n-2,None),b:(1,1,None)},day,'mistas',
                                 'planned',before['planning_token'],planned=True)
    assert saved['grouped']
    after = service.overview(day)
    assert all(row['topic_id']!=group for row in after['plan']['items'])
    assert after['plan']['done_questions']==n
    children = {row['topic_id']:row for row in after['states'] if row['topic_id'] in {a,b}}
    assert (children[a]['performance']['exact_n'],children[a]['performance']['exact_correct'])==(n-1,n-2)
    assert children[b]['performance']['exact_n']==1
    assert len(service.store.active(day))==2
    details = history(service,day,day,day)['days'][0]
    assert details['questions']==n
    assert next(row for row in details['planned'] if row['topic_id']==group)['status']=='done'
