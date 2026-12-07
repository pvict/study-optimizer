from datetime import timedelta
from uuid import uuid4

import pytest

pytest.importorskip('fastapi')
pytest.importorskip('cachecontrol')
pytest.importorskip('google.auth')
pytest.importorskip('httpx2')
from fastapi.testclient import TestClient

from osler import run_web
from osler.adaptive_service import AdaptiveService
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
