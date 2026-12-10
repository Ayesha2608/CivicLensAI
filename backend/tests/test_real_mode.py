from fastapi.testclient import TestClient
from app.main import create_app
from tests.helpers import authenticate_operator


def test_empty_database_has_no_seed_records(tmp_path):
    with TestClient(create_app(f"sqlite:///{tmp_path / 'empty.db'}", tmp_path/'uploads')) as client:
        authenticate_operator(client,'admin')
        assert client.get('/api/dashboard').json()['total'] == 0
        assert client.get('/api/incidents').json()['items'] == []
        assert client.get('/api/health').json()['ai_mode'] == 'disabled'
        assert client.get('/api/intelligence').status_code == 503


def test_unconfigured_ai_never_writes_a_fake_assessment(tmp_path):
    with TestClient(create_app(f"sqlite:///{tmp_path / 'ai.db'}", tmp_path/'uploads')) as client:
        authenticate_operator(client,'admin')
        record = client.post('/api/incidents', json={
            'title':'Test fixture', 'description':'Temporary test observation',
            'source':'inspection','latitude':0,'longitude':0,
        }).json()
        assert client.post(f"/api/incidents/{record['id']}/assess").status_code == 503
        saved = client.get(f"/api/incidents/{record['id']}").json()
        assert saved['assessment'] is None
        assert saved['category'] == 'unclassified'
        assert saved['version'] == 1


def test_ownership_history_survives_reassignment_and_reopening(tmp_path):
    with TestClient(create_app(f"sqlite:///{tmp_path / 'audit.db'}", tmp_path/'uploads')) as client:
        authenticate_operator(client,'admin')
        record = client.post('/api/incidents', json={
            'title':'Test fixture','description':'Temporary test observation',
            'source':'inspection','latitude':0,'longitude':0,
        }).json()
        url = f"/api/incidents/{record['id']}/lifecycle"
        for version, (status, owner) in enumerate([
            ('triaged',None),('assigned','Test team A'),
            ('in_progress','Test team B'),('triaged',None),
        ],1):
            response = client.patch(url,json={'status':status,'assignee':owner,'reason':'Test transition','version':version})
            assert response.status_code == 200
        result = response.json()
        assert result['assignee'] is None
        assert [(e['previous_assignee'],e['assignee']) for e in result['events'][2:]] == [
            (None,'Test team A'),('Test team A','Test team B'),('Test team B',None),
        ]
