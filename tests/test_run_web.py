from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from time import sleep
from uuid import uuid4

import pytest

pytest.importorskip('fastapi')
pytest.importorskip('cachecontrol')
pytest.importorskip('google.auth')
pytest.importorskip('httpx2')
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from osler import run_web
from osler.adaptive_service import AdaptiveService
from osler.extraction import extract_pdf
from osler.planner_service import today_local
from osler.storage import Repository
from scripts.check_bento_tools import seed_cards
from scripts.seed_demo_data import seed_demo_data


@pytest.fixture
def scenario(tmp_path):
    folder = tmp_path/'synthetic'
    seed_demo_data(folder, today_local())
    seed_cards(folder)
    return folder


def test_publish_today_saves_visible_plan_once_without_recording_questions(scenario):
    from osler.study_models import AdaptiveProfile

    service=AdaptiveService(Repository(scenario))
    profile=service.store.profile()
    service.store.save_profile(AdaptiveProfile(**{**profile['profile'],'review_strategy':'coverage_v3'}),profile['id'])
    day=today_local().isoformat()
    with TestClient(run_web.create_app(run_web.Config(local=scenario, allow_writes=True))) as client:
        shown=client.get('/api/today').json()
        assert shown['can_publish_day']
        before=len(service.store.active(day))
        headers={'X-Ritmo-Request':'1'}
        args={'day':day,'token':shown['planning_token']}
        response=client.post('/api/today/publish',params=args,json={},headers=headers)
        assert response.status_code==200,response.text
        after=client.get('/api/today').json()
        assert not after['can_publish_day'] and after['blocks']==shown['blocks']
        again=client.post('/api/today/publish',params={**args,'token':after['planning_token']},json={},headers=headers)
        assert again.status_code==200
        assert len([r for r in service.agenda.daily_plans() if r['plan']['date']==day])==1
        assert len(service.store.active(day))==before

def test_cloud_api_rejects_unsigned_wrong_issuer_and_other_account(monkeypatch, tmp_path):
    with TestClient(run_web.create_app(run_web.Config(audience='service', owner='owner@example.com'))) as client:
        assert client.get('/api/today').status_code == 401
        assert client.get('/api/today', headers={'X-Goog-Authenticated-User-Email': 'owner@example.com'}).status_code == 401
        monkeypatch.setattr(run_web.id_token, 'verify_token', lambda *args, **kwargs: {'iss':'wrong', 'email':'owner@example.com'})
        assertion = {'X-Goog-IAP-JWT-Assertion': 'test-token'}
        assert client.get('/api/today', headers=assertion).status_code == 403
        monkeypatch.setattr(run_web.id_token, 'verify_token', lambda *args, **kwargs: {'iss':run_web.IAP_ISSUER, 'email':'guest@example.com'})
        assert client.get('/api/today', headers=assertion).status_code == 403
    monkeypatch.setenv('RITMO_LOCAL_DATA', str(tmp_path))
    monkeypatch.setenv('K_SERVICE', 'ritmo-r1')
    assert run_web.Config.environment().local is None


def test_complete_portal_guards_http_and_websocket(monkeypatch):
    pytest.importorskip('streamlit')
    from streamlit.runtime import Runtime
    from osler import run_cloud

    # O Streamlit mantém um runtime por processo, inclusive após o shutdown.
    monkeypatch.setattr(Runtime, '_instance', None)
    config = run_web.Config(audience='service', owner='owner@example.com')
    token = {'X-Goog-IAP-JWT-Assertion': 'test-token'}
    claims = {'iss': run_web.IAP_ISSUER, 'email': 'guest@example.com'}
    monkeypatch.setattr(run_web.id_token, 'verify_token', lambda *args, **kwargs: claims)
    with TestClient(run_cloud.create_cloud_app(config)) as client:
        assert client.get('/', follow_redirects=False).status_code == 401
        assert client.get('/completo/').status_code == 401
        assert client.get('/completo/_stcore/health', headers=token).status_code == 403
        with pytest.raises(WebSocketDisconnect) as denied:
            with client.websocket_connect('/completo/_stcore/stream', headers=token):
                pytest.fail('Uma conta sem acesso abriu a conexão.')
        assert denied.value.code == 1008

        claims['email'] = config.owner
        start = client.get('/', headers=token, follow_redirects=False)
        assert start.headers['location'] == '/completo/'
        assert client.get('/completo/', headers=token).status_code == 200
        assert client.get('/completo/_stcore/health', headers=token).status_code == 200
        assert client.get('/agenda?mes=2026-12', headers=token,
                          follow_redirects=False).headers['location'] == '/painel/agenda?mes=2026-12'


def test_cold_today_and_agenda_share_the_same_workspace(monkeypatch, tmp_path):
    secret = tmp_path/'fake.toml'
    secret.write_text('[cloud]\nhost="unused"\nuser="unused"\npassword="unused"\n', encoding='utf-8')
    barrier = Barrier(2)
    creations = []

    def new_workspace(*args):
        sleep(0.05)
        value = object()
        creations.append(value)
        return value

    monkeypatch.setattr(run_web, 'SupabasePostgres', lambda *_: None)
    monkeypatch.setattr(run_web, 'CloudWorkspace', new_workspace)

    def startup():
        barrier.wait(timeout=3)
        return run_web._workspace(str(secret))

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.submit(startup), pool.submit(startup)
            assert first.result(timeout=3) is second.result(timeout=3)
        assert len(creations) == 1
    finally:
        run_web._cached_workspace.cache_clear()


def test_today_and_agenda_reflect_actual_planner_without_recording(scenario):
    service = AdaptiveService(Repository(scenario))
    day = today_local().isoformat()
    expected = service.overview(day)['plan']
    token = service.agenda.token()
    with TestClient(run_web.create_app(run_web.Config(local=scenario))) as client:
        response = client.get('/api/today')
        assert response.status_code == 200
        assert response.headers['cache-control'] == 'private, no-store'
        current = response.json()
        assert current['target'] == expected['target_questions']
        assert [i['id'] for i in current['blocks']] == [i['topic_id'] for i in expected['items']]
        assert not current['writes']
        month = client.get('/api/agenda').json()
        assert any('flashcard' in row for item in month['days'] if item['day']==day for row in item['activities'])
        assert any(item['day']>day and item['activities'] for item in month['days'])
        assert any(item['blocks'] for item in month['days'])
        previous = (today_local().replace(day=1)-timedelta(days=1)).strftime('%Y-%m')
        assert client.get('/api/agenda', params={'month': previous}).json()['month'] == f'{previous}-01'
        assert client.get('/api/agenda', params={'month': '2030-01'}).status_code == 422
        assert client.get('/api/agenda', params={'month': '2026-13'}).status_code == 422
        assert service.agenda.token() == token


def test_home_overdue_limits_the_card_and_confirms_future_dates(scenario):
    from osler.mock_exams import MockExam, MockExams

    service = AdaptiveService(Repository(scenario))
    today = today_local()
    day = today.isoformat()
    missed = (today - timedelta(days=1)).isoformat()
    tomorrow = (today + timedelta(days=1)).isoformat()
    theme = next(t for t in service.overview(day)['planning_states'] if t['last_contact'] and t['total'] >= 20)
    exams = MockExams(service.repository)
    exam = exams.save(MockExam(missed, 10, 4, name='Simulado de teste'))
    feedback = [{'date': missed, 'exam_key': exam['exam_key'], 'exam_version': exam['version'],
                 'annotation_id': 0, 'name': 'Simulado de teste', 'path': theme['path'], 'errors': 2,
                 'feedback_id': 'original-legacy'}]
    reinforcement = {'topic_id': theme['topic_id'], 'path': theme['path'], 'date': missed,
                     'original_due': missed, 'questions': 20, 'new_topic': False, 'correction': True,
                     'source_exam_key': exam['exam_key']}
    cutoff = max(row['id'] for row in service.store.events())
    service.agenda.append({'kind': 'reschedule.apply', 'scope': 'mock_correction', 'created_day': day,
                           'rows': [reinforcement], 'feedback_rows': feedback, 'cutoff': cutoff}, service.agenda.token())
    service.configure_day(day, 50, 'descanso', 0)
    service.configure_day(tomorrow, 50, 'descanso', 0)
    service.remember_day(service.overview(day))
    token = service.agenda.token()
    original_plan = service.overview(day)['plan']
    headers = {'X-Ritmo-Request': '1'}
    with TestClient(run_web.create_app(run_web.Config(local=scenario, allow_writes=True))) as client:
        shown = client.get('/api/today').json()['overdue']
        full = client.get('/api/study/overdue').json()['items']
        assert shown['total'] == len(full) and shown['items'] == full[:4]
        assert all(r['kind'] == 'review' for r in full)
        assert 'feedback' not in client.get('/api/study/exams').json()
        review = next(r for r in full if r['topic_id'] == theme['topic_id'])
        assert review['label'] == 'Reforço de prova'
        response = client.post('/api/study/overdue/preview', json={
            'start': tomorrow, 'selected': [review['id']],
        }, headers=headers)
        assert response.status_code == 200, response.text
        preview = response.json()
        assert all(r['date'] > tomorrow for r in preview['entries'])
        assert token == service.agenda.token()
        response = client.post('/api/study/overdue/apply', json={'preview': preview['preview']}, headers=headers)
        assert response.status_code == 200, response.text
        assert all(r['id'] != review['id'] for r in client.get('/api/study/overdue').json()['items'])
    assert any(r.get('feedback_rows') == feedback for r in service.agenda.records())
    booking = next(r for r in service.overview(day)['agenda']['rows'] if r['topic_id'] == theme['topic_id'])
    assert booking['correction'] and booking['source_exam_key'] == exam['exam_key']
    result = service.overview(day)['plan']
    assert result['items'] == original_plan['items']


def test_rescheduler_joint_preview_is_atomic_and_cannot_be_replayed(scenario):
    from osler.error_cards_service import ErrorCardsService
    service = AdaptiveService(Repository(scenario))
    cards = ErrorCardsService(service.repository)
    today = today_local()
    day = today.isoformat()
    missed = (today - timedelta(days=1)).isoformat()
    rest = (today + timedelta(days=1)).isoformat()
    service.configure_day(day, 50, 'descanso', 0)
    service.configure_day(rest, 50, 'descanso', 0)
    view = service.overview(day)
    theme = next(t for t in view['planning_states'] if t['last_contact'] and t['total'] >= 20)
    row = dict(topic_id=theme['topic_id'], path=theme['path'], date=missed, original_due=missed,
               questions=12, new_topic=False, correction=True, source_exam_key='test')
    service.agenda.append(dict(kind='reschedule.apply', scope='mock_correction', created_day=day,
                               rows=[row], cutoff=max(i['id'] for i in service.store.events())), service.agenda.token())
    queue = cards.overview()
    item = queue['ranked'][0]
    cards._append(dict(kind='error_cards.daily_plan', day=missed, snapshot_id=queue['snapshot_id'],
                       settings_id=queue['settings']['id'], recovery_id=None,
                       items=[dict(topic_id=item['topic_id'], planned=item['remaining'], covered=0)]), cards.token())
    prefix = '/api/study/rescheduler'
    headers = {'X-Ritmo-Request':'1'}
    with TestClient(run_web.create_app(run_web.Config(local=scenario,allow_writes=True))) as client:
        info=client.get(prefix).json()
        assert info['reviews'] and info['decks']
        args=dict(start=rest,selected=[r['id'] for r in info['reviews']],cards=True,preserve_dates=True,token=info['token'])
        assert client.post(prefix+'/preview',json=args).status_code==403
        assert client.post(prefix+'/preview',json={**args,'selected':['review:unknown']},headers=headers).status_code==422
        def preview():
            response=client.post(prefix+'/preview',json=args,headers=headers)
            assert response.status_code==200,response.text
            return response.json()
        def apply(p):
            return client.post(prefix+'/apply',json={'preview':p['preview']},headers=headers)
        stale=preview()
        assert service.agenda.token()==args['token']
        cards.configure(190,{},cards.token())
        changed=service.agenda.token()
        assert apply(stale).status_code==422
        assert service.agenda.token()==changed
        args['token']=changed
        p=preview()
        assert p['can_apply'] and p['moves'] and p['schedule']
        assert all(i['date']>rest for i in p['schedule'])
        assert all(i['date']>rest for i in p['reviews'] if i['date'])
        assert apply(p).status_code==200
        assert [r['kind'] for r in service.agenda.records()[-2:]]==['reschedule.apply','error_cards.reschedule']
        saved=service.agenda.token()
        assert apply(p).status_code>=400 and service.agenda.token()==saved
        assert service.store.active(day)==view['sessions']
        assert not client.get(prefix).json()['decks']


def test_today_shows_completed_flashcards_and_missed_area_practice(tmp_path):
    from osler.daily_excess import day_policy
    from osler.error_cards_service import ErrorCardsService
    from osler.mock_exams import MockExam, MockExams
    from osler.recovery import RecoveryService
    from osler.study_agenda import daily_agenda_revision
    from osler.study_models import StudyEntry

    today = today_local()
    day = today.isoformat()
    yesterday = today - timedelta(days=1)
    missed = yesterday.isoformat()
    end = (today + timedelta(days=7)).isoformat()
    folder = tmp_path / 'synthetic'
    seed_demo_data(folder, yesterday)
    repo = Repository(folder)
    service = AdaptiveService(repo)
    bank, _ = service.catalog(day)
    service.save_entry(StudyEntry(bank[0]['path'], missed, 10, 6, cards_created=50), 'qa-create-cards')
    cards = ErrorCardsService(repo)
    card_view = cards.overview(day)
    item = card_view['items'][0]
    cards.record(item['topic_id'], day, 20, 80, None, 'qa-card-workload', card_view['token'])

    def occurrence(key, date, area):
        return {'id': key, 'original_date': date, 'date': date, 'institution': 'FMUSP',
                'area': area, 'questions': 20}

    completed = (today - timedelta(days=3)).isoformat()
    MockExams(repo).save(MockExam(completed, 20, 16, name='FMUSP', institution='FMUSP',
                                practice_id='area-completed',
                                areas=[{'area': 'Pediatria', 'questions': 20, 'correct': 16}]))
    service.agenda.append({'kind': 'reschedule.apply', 'scope': 'area_practice', 'created_day': day,
                           'rows': [], 'cutoff': 0, 'occurrences': [
                               occurrence('area-completed', completed, 'Pediatria'),
                               occurrence('area-missed', missed, 'Clínica Médica'),
                               occurrence('area-today', day, 'Preventiva & Social'),
                           ], 'request': {'end': end}}, service.agenda.token())
    recovery = RecoveryService(repo)
    recovery.save(100, 10, 60, 50, 70, day, service.agenda.token())
    view = service.overview(day)
    service.agenda.append({'kind': 'daily_schedule', 'plan': {'date': day, 'items': []},
                           'base_questions': 0, 'profile_id': view['plan']['profile_id'],
                           'day_policy': {**day_policy(view['day']['settings'], view['plan']['routine_override']),
                                          'recovery_id': recovery.settings()['id']},
                           'agenda_revision': daily_agenda_revision(view['agenda'], day)}, service.agenda.token())

    token = service.agenda.token()
    with TestClient(run_web.create_app(run_web.Config(local=folder))) as client:
        response = client.get('/api/today')
        assert response.status_code == 200, response.text
        current = response.json()
        assert current['flashcard_status'] == {'active': True, 'done_today': 100}
        assert current['flashcards'] == []
        assert current['has_external_reviews']
        assert current['target'] == 120 and current['theme_capacity'] == 100
        assert current['blocks'] and current['area_tasks'][0]['questions'] == 20
        external = client.get('/api/study/recovery').json()
        assert external['reserved'] == 10 and external['current']['due_now'] == 100
        assert any(row['kind'] == 'area' for row in current['overdue']['items'])
        full = client.get('/api/study/overdue').json()['items']
        late = [row for row in full if row['kind'] == 'area']
        assert [row['id'] for row in late] == ['area:area-missed']
        assert late[0]['due'] == missed and late[0]['recovery_date'] is None
    assert service.agenda.token() == token


def test_react_screens_share_storage_and_require_authenticated_writes(scenario):
    config = run_web.Config(local=scenario, allow_writes=True)
    with TestClient(run_web.create_app(config)) as client:
        for route in ('catalog', 'day', 'results', 'cards', 'cards/forecast', 'exams', 'rplus', 'attention',
                      'performance', 'evolution', 'mentor', 'errors', 'replan', 'profile', 'institutions',
                      'targets', 'groupings', 'planner/import', 'library', 'reduction', 'recovery', 'topics'):
            response = client.get('/api/study/' + route)
            assert response.status_code == 200, (route, response.text)
            assert response.headers['cache-control'] == 'private, no-store'
        assert client.post('/api/study/targets/void', json={'key': 'example', 'version': 1}).status_code == 403
    with TestClient(run_web.create_app(run_web.Config(audience='service', owner='owner@example.com'))) as client:
        assert client.get('/api/study/backup').status_code == 401
        assert client.post('/api/study/library/preview', json={}).status_code == 401


def test_progress_history_distinguishes_completion_partial_and_no_saved_plan(scenario):
    from osler.study_models import StudyEntry

    service = AdaptiveService(Repository(scenario))
    now = today_local()
    day = (now-timedelta(days=1)).isoformat()
    empty_day = (now-timedelta(days=120)).isoformat()
    topics = service.catalog(now.isoformat())[0][:3]
    service.agenda.append({'kind':'daily_schedule', 'plan':{'date':day, 'items': [
        {'topic_id': row['topic_id'], 'questions':10, 'path':row['path']} for row in topics[:2]
    ]}},service.agenda.token())
    service.store.save_batch([(f'progress-list-{i}', StudyEntry(topic['path'],day,n,correct=n-1), 0)
                              for i, (topic, n) in enumerate(zip(topics, (12, 4, 3)))])
    token = service.agenda.token()
    with TestClient(run_web.create_app(run_web.Config(local=scenario))) as client:
        response = client.get('/api/study/progress/history', params={'day':day})
        assert response.status_code == 200, response.text
        row, = response.json()['days']
        assert row['saved_plan']
        assert [(p['planned'],p['volume'],p['remaining']) for p in row['planned']] == [(10,12,0),(10,4,6)]
        assert row['planned'][0]['status'] == 'done'
        assert row['planned'][1]['status'] != 'done'
        assert any(item['path'] == topics[2]['path'] for item in row['other'])
        unrecorded, = client.get('/api/study/progress/history', params={'day':empty_day}).json()['days']
        assert not unrecorded['saved_plan'] and not unrecorded['planned']
        assert client.get('/api/study/progress/history?period=week&offset=7').status_code == 200
    assert service.agenda.token() == token


def test_progress_accuracy_uses_exact_questions_and_counts_mock_once(tmp_path):
    from osler.mock_exams import MockExam, MockExams
    from osler.study_models import StudyEntry

    repo = Repository(tmp_path)
    service = AdaptiveService(repo)
    day = today_local().isoformat()
    topic = ['Clínica Médica', 'Tema de teste']
    service.store.save_batch([
        ('small', StudyEntry(topic,day,1,correct=0), 0),
        ('large', StudyEntry(topic,day,99,correct=90), 0),
        ('approximate', StudyEntry(topic,day,20,percent=80), 0),
        ('mock-converted', StudyEntry(topic,day,5,correct=2), 0),
    ])
    MockExams(repo).save(MockExam(day,40,30,topics=[{'path':topic,'questions':5,'correct':2}]))
    with TestClient(run_web.create_app(run_web.Config(local=tmp_path))) as client:
        summary = client.get('/api/study/progress/summary?source=all&days=365').json()['current']
        assert summary == {'volume':160,'n':140,'correct':120,'errors':20,'accuracy':pytest.approx(12000/140)}
        rows = client.get('/api/study/progress/breakdown?dimension=topic&order=errors').json()['rows']
        row, = rows
        assert row['n'] == 105 and row['correct'] == 92 and row['errors'] == 13
        assert client.get('/api/study/progress/breakdown?order=contact').status_code == 200


def test_area_institution_preview_changes_only_the_selected_training(scenario):
    service = AdaptiveService(Repository(scenario))
    today = today_local()
    day = today.isoformat()
    tomorrow = (today + timedelta(days=1)).isoformat()
    rows = [{'id': 'area-test-' + date, 'date': date, 'original_date': date, 'institution': 'FMUSP',
             'area': 'Clínica Médica', 'questions': 20} for date in (day, tomorrow)]
    service.agenda.append({'kind': 'reschedule.apply', 'scope': 'area_practice', 'created_day': day,
                           'rows': [], 'cutoff': 0, 'occurrences': rows,
                           'request': {'end': tomorrow, 'institutions': ['FMUSP']}}, service.agenda.token())
    token = service.agenda.token()
    headers = {'X-Ritmo-Request': '1'}
    path = '/api/study/exams/area/institution/'
    with TestClient(run_web.create_app(run_web.Config(local=scenario, allow_writes=True))) as client:
        response = client.post(path + 'preview', json={'occurrence_id': rows[0]['id'], 'institution': 'UNESP'}, headers=headers)
        assert response.status_code == 200, response.text
        preview = response.json()
        assert preview['previous_institution'] == 'FMUSP' and preview['date'] == day
        assert service.agenda.token() == token
        response = client.post(path + 'apply', json={'preview': preview['preview']}, headers=headers)
        assert response.status_code == 200, response.text
        area = client.get('/api/study/exams').json()['area']
        assert area['request']['institutions'] == ['FMUSP']
        assert area['occurrences'] == [{**rows[0], 'institution': 'UNESP'}, rows[1]]
        assert client.get('/api/today').json()['area_tasks'][0]['institution'] == 'UNESP'
        cell = next(r for r in client.get('/api/agenda').json()['days'] if r['day'] == day)
        assert 'Treino · UNESP · Clínica Médica' in cell['activities']
        result = client.post('/api/study/exams/area/result', json={
            'occurrence_id': rows[0]['id'], 'day': day, 'questions': 20, 'correct': 16,
            'token': service.agenda.token(),
        }, headers=headers)
        assert result.status_code == 200, result.text
        response = client.post(path + 'preview', json={'occurrence_id': rows[0]['id'], 'institution': 'FMUSP'}, headers=headers)
        assert response.status_code == 422


def test_calendar_identifies_recorded_rplus_apart_from_general_activities(scenario):
    from osler.rplus import RPlusService

    service = AdaptiveService(Repository(scenario))
    day = today_local().isoformat()
    topic = service.catalog(day)[0][0]['path']
    RPlusService(service).save_result(topic, day, 15, 9, 'Banco de teste', service.agenda.token())
    with TestClient(run_web.create_app(run_web.Config(local=scenario))) as client:
        response = client.get('/api/agenda')
        assert response.status_code == 200, response.text
        days = response.json()['days']
    cell = next(row for row in days if row['day'] == day)
    assert cell['rplus'] == [f'R+ · {topic[-1]} · 15 questões feitas']
    assert cell['rplus'][0] in cell['activities']
    assert sum(bool(row['rplus']) for row in days) == 1


def test_react_topics_separates_due_date_from_calendar_availability(scenario):
    with TestClient(run_web.create_app(run_web.Config(local=scenario))) as client:
        response = client.get('/api/study/topics', params={'search': 'Insuficiência Cardíaca'})
        assert response.status_code == 200, response.text
        data = response.json()
        assert data['total'] == 1
        assert data['coverage'] is None
        scheduled = client.get('/api/study/topics', params={'search': 'Insuficiência Cardíaca', 'calendar': True})
        assert scheduled.status_code == 200, scheduled.text
        assert scheduled.json()['rows'][0]['Revisão devida'] == data['rows'][0]['Próxima revisão']


def test_react_goal_preview_and_edits_use_native_versions(scenario):
    service = AdaptiveService(Repository(scenario))
    day = today_local().isoformat()
    headers = {'X-Ritmo-Request': '1'}
    with TestClient(run_web.create_app(run_web.Config(local=scenario, allow_writes=True))) as client:
        initial = service.agenda.token()
        response = client.post('/api/study/day/goal/preview', json={'day': day, 'questions': 140})
        assert response.status_code == 200, response.text
        preview = response.json()
        assert preview['after']['total'] == 140
        assert service.agenda.token() == initial
        assert client.post('/api/study/groupings/apply', json={'preview': preview['preview']},
                           headers=headers).status_code == 409
        result = client.post('/api/study/day/goal/apply', json={'preview': preview['preview']}, headers=headers)
        assert result.status_code == 200, result.text
        assert service.store.day(day)['settings']['questions'] == 140
        assert client.post('/api/study/day/goal/apply', json={'preview': preview['preview']},
                           headers=headers).status_code == 409

        catalog = client.get('/api/study/catalog').json()
        item = next(row for row in catalog['topics'] if row['registered'] and not row['fragment'])
        payload = {'request_id': str(uuid4()), 'day': day, 'topic_id': item['id'],
                   'kind': 'bloco', 'questions': 10, 'correct': 6, 'confident_correct': 4}
        saved = client.post('/api/study/results', json=payload, headers=headers)
        assert saved.status_code == 200, saved.text
        event = saved.json()['event']
        assert saved.json()['accuracy_pct'] == 60
        retry = client.post('/api/study/results', json=payload, headers=headers)
        assert retry.json()['event']['id'] == event['id']
        assert client.post('/api/study/results', json={**payload, 'correct': 9}, headers=headers).status_code == 409
        assert client.post('/api/study/results/void', json={'key': event['session_id'], 'version': event['version']},
                           headers=headers).status_code == 200


def test_record_confirmation_retry_and_plan_update(scenario):
    service = AdaptiveService(Repository(scenario))
    before = len(service.store.events())
    with TestClient(run_web.create_app(run_web.Config(local=scenario, allow_writes=True))) as client:
        plan = client.get('/api/today').json()
        item = next(i for i in plan['blocks'] if i['register'])
        payload = {'request_id': str(uuid4()), 'day': plan['day'], 'topic_id': item['id'],
                   'questions': 8, 'correct': 6, 'confident_correct': 5}
        headers = {'X-Ritmo-Request':'1'}
        assert client.post('/api/blocks', json=payload).status_code == 403
        assert client.post('/api/blocks', json={**payload, 'correct': 9}, headers=headers).status_code == 422
        assert len(service.store.events()) == before
        response = client.post('/api/blocks', json=payload, headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()['accuracy'] == 75
        assert response.json()['today']['done'] == plan['done'] + 8
        assert client.post('/api/blocks', json=payload, headers=headers).status_code == 200
        assert client.post('/api/blocks', json={**payload, 'topic_id':'another'}, headers=headers).status_code == 409
        assert len(service.store.events()) == before+1
    with TestClient(run_web.create_app(run_web.Config(local=scenario))) as client:
        assert client.post('/api/blocks', json=payload, headers=headers).status_code == 403


def test_today_completed_record_can_be_corrected_without_duplication(scenario):
    service = AdaptiveService(Repository(scenario))
    headers = {'X-Ritmo-Request': '1'}
    with TestClient(run_web.create_app(run_web.Config(local=scenario, allow_writes=True))) as client:
        plan = client.get('/api/today').json()
        item = next(i for i in plan['blocks'] if i['register'])
        payload = {'request_id': str(uuid4()), 'day': plan['day'], 'topic_id': item['id'],
                   'questions': 8, 'correct': 6, 'confident_correct': 5}
        response = client.post('/api/blocks', json=payload, headers=headers)
        assert response.status_code == 200, response.text
        completed = response.json()['today']['completed']
        row = next(r for r in completed if r['id'] == response.json()['session_id'])
        event = row['event']
        assert row['topic_id'] == item['id']
        assert event['entry']['correct'] == 6
        assert event['entry']['confident_correct'] == 5
        assert event['session_id'] == row['id']
        correction = {**payload, 'request_id': str(uuid4()), 'kind': event['entry']['kind'],
                      'mode': event['entry']['mode'], 'topic_id': row['topic_id'],
                      'questions': 10, 'correct': 9, 'confident_correct': 8,
                      'session_id': event['session_id'], 'version': event['version']}
        saved = client.post('/api/study/results', json=correction, headers=headers)
        assert saved.status_code == 200, saved.text
        updated = client.get('/api/today').json()
        assert updated['done'] == plan['done'] + 10
        assert len(updated['completed']) == len(completed)
        row = next(r for r in updated['completed'] if r['id'] == event['session_id'])
        assert (row['questions'], row['correct']) == (10, 9)
        assert row['event']['version'] == event['version'] + 1
        assert row['event']['entry']['confident_correct'] == 8
        assert len([r for r in service.store.active(plan['day'])
                    if r['session_id'] == event['session_id']]) == 1
        retry = client.post('/api/study/results', json=correction, headers=headers)
        assert retry.status_code == 200, retry.text
        assert retry.json()['event']['version'] == event['version'] + 1
        stale = client.post('/api/study/results', json={**correction, 'correct': 8}, headers=headers)
        assert stale.status_code == 422
        history = [r for r in service.store.events() if r['session_id'] == event['session_id']]
        assert [r['entry']['correct'] for r in history] == [6, 9]


def test_report_tools_compare_saved_sources_and_classify(scenario, sample_pdf):
    repository = Repository(scenario)
    query = {'day': today_local().isoformat()}
    for kind in ('qbank', 'flashcards'):
        content = sample_pdf(kind=kind)
        report = extract_pdf(content, f'{kind}.pdf')
        repository.save_report(report, content)
        query[kind] = report.file_sha256
    with TestClient(run_web.create_app(run_web.Config(local=scenario))) as client:
        assert client.get('/completo/', follow_redirects=False).headers['location'] == '/'
        for route in ('matching', 'classification', 'dashboard', 'audit', 'checklists'):
            params = query if route == 'classification' else {k: query[k] for k in ('qbank','flashcards')} if route in (
                'dashboard','matching') else {}
            response = client.get('/api/study/reports/' + route, params=params)
            assert response.status_code == 200, (route, response.text)
        csv = client.get('/api/study/reports/classification/export', params=query)
        assert csv.status_code == 200
        assert 'registro_id' in csv.text


def test_react_pdf_triage_and_history_use_existing_evidence(scenario, sample_pdf):
    repository = Repository(scenario)
    for kind in ('qbank', 'flashcards'):
        content = sample_pdf(kind=kind)
        repository.save_report(extract_pdf(content, f'{kind}.pdf'), content)
    config = run_web.Config(local=scenario, allow_writes=True)
    headers = {'X-Ritmo-Request': '1'}
    route = '/api/study/reduction/documents'
    with TestClient(run_web.create_app(config)) as client:
        observed = client.get('/api/study/performance?period=4').json()['history']
        assert len(observed['weeks']) == 4
        assert any(row['target'] is not None for row in observed['weeks'])
        result = client.get(route)
        assert result.status_code == 200, result.text
        report = result.json()
        assert report['triage']
        csv = client.get(route, params={'format':'csv'})
        assert csv.status_code == 200, csv.text
        assert 'Feridas' in csv.text
        payload = {**report['criteria'], 'kind':'manter', 'topic_ids':[report['triage'][0]['topic_id']],
                   'day':report['day'], 'signature':report['signature'], 'expected_id':report['event_id']}
        assert client.post(route, json=payload).status_code == 403
        saved = client.post(route, json=payload, headers=headers)
        assert saved.status_code == 200, saved.text
        assert client.get(route).json()['kept_topics'] == report['kept_topics'] + 1


def test_saved_scenario_does_not_change_study_plan(scenario):
    cfg = run_web.Config(local=scenario, allow_writes=True)
    headers = {'X-Ritmo-Request': '1'}
    with TestClient(run_web.create_app(cfg)) as client:
        before = client.get('/api/today').json()
        settings = client.get('/api/study/tools/scenarios').json()
        payload = {'config': {**settings['default'], 'days': 5}, 'name': 'Semana de conferência'}
        response = client.post('/api/study/tools/scenarios/preview', json=payload)
        assert response.status_code == 200, response.text
        assert len(response.json()['days']) == 5
        save = client.post('/api/study/tools/scenarios/save', json=payload, headers=headers)
        assert save.status_code == 200, save.text
        profiles = client.get('/api/study/tools/scenarios').json()['profiles']
        assert profiles[0]['config']['days'] == 5
        guide = client.get('/api/study/tools/guide', params={'kind': 'plantao', 'minutes': 85})
        assert guide.status_code == 200, guide.text
        assert sum(block['minutes'] for block in guide.json()['blocks']) == 45
        after = client.get('/api/today').json()
        assert after['target'] == before['target']
        assert after['blocks'] == before['blocks']


def test_mentor_category_report_is_read_only(scenario):
    service = AdaptiveService(Repository(scenario))
    token = service.agenda.token()
    with TestClient(run_web.create_app(run_web.Config(local=scenario))) as client:
        before = client.get('/api/today').json()
        response = client.get('/api/study/mentor/coverage-categories')
        assert response.status_code == 200, response.text
        category_report = response.json()
        assert category_report['total'] == before['coverage']['total'] > 0
        topics = [topic for category in category_report['categories'] for topic in category['topics']]
        assert len({row['topic_id'] for row in topics}) == category_report['total']
        assert sum(bool(row['reasons']) for row in topics) == category_report['individual']
        assert client.get('/api/today').json() == before
    assert service.agenda.token() == token


def test_coverage_review_strategy_preview_apply_and_reverse(scenario):
    cfg = run_web.Config(local=scenario, allow_writes=True)
    headers = {'X-Ritmo-Request': '1'}
    with TestClient(run_web.create_app(cfg)) as client:
        profile = client.get('/api/study/profile').json()['configured_profile']
        choice = {'strategy': 'coverage_v3', 'return_mode': profile['return_mode'], 'weekly_questions': 425}
        preview = client.post('/api/study/strategy/preview', json=choice)
        assert preview.status_code == 200, preview.text
        assert [r['days'] for r in preview.json()['horizons']] == [30,60,90]
        assert client.get('/api/study/profile').json()['configured_profile'] == profile
        saved = client.post('/api/study/strategy/apply', json={'preview':preview.json()['preview']}, headers=headers)
        assert saved.status_code == 200, saved.text
        mentor = client.get('/api/study/mentor')
        assert mentor.status_code == 200, mentor.text
        assert mentor.json()['weekly_routine']['goal'] == 425
        assert mentor.json()['coverage_cycles']['total'] > 0
        current = client.get('/api/today').json()['coverage']
        report = mentor.json()['exam_coverage']
        assert current['total'] == report['total']
        assert current['practiced'] == report['practiced']
        projection = client.get('/api/study/mentor/coverage-forecast')
        assert projection.status_code == 200, projection.text
        assert [row['days'] for row in projection.json()['horizons']] == [30, 60, 90]
        assert projection.json()['specialties']
        assert all(row['planned_individual']+row['planned_group']+row['unplanned']==
                   row['unpracticed']+row['limited'] for row in projection.json()['specialties'])
        revision = client.post('/api/study/strategy/preview', json={'strategy':profile['review_strategy'], 'return_mode':profile['return_mode']})
        assert revision.status_code == 200, revision.text
        reversed_ = client.post('/api/study/strategy/apply', json={'preview':revision.json()['preview']}, headers=headers)
        assert reversed_.status_code == 200, reversed_.text
        assert client.get('/api/study/profile').json()['configured_profile']['review_strategy'] == profile['review_strategy']
