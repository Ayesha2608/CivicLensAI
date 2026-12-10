import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from tests.helpers import authenticate_operator,jpeg_bytes,wav_bytes


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(f"sqlite:///{tmp_path / 'test.db'}", tmp_path / 'uploads')) as c:
        authenticate_operator(c,'admin')
        yield c


def report(client, source='citizen'):
    r = client.post('/api/incidents', json=dict(title='Broken road surface', description='Large pothole outside library', source=source, latitude=24.86, longitude=67.01))
    assert r.status_code == 201
    return r.json()


def test_report_and_inspection_are_persistent_inputs(client):
    a, b = report(client), report(client, 'inspection')
    assert client.get('/api/incidents/' + a['id']).json()['description'] == 'Large pothole outside library'
    assert client.get('/api/incidents', params={'source':'inspection'}).json()['items'][0]['id'] == b['id']
    assert client.get('/api/dashboard').json()['total'] == 2


@pytest.mark.parametrize('change', [{'title':'  '}, {'latitude':91}, {'longitude':-181}, {'source':'bot'}, {'description':''}])
def test_invalid_inputs(client, change):
    data = dict(title='Issue', description='Observed damage', source='citizen', latitude=0, longitude=0)
    assert client.post('/api/incidents', json=data | change).status_code == 422


def test_assessment_requires_real_configuration(client):
    a = report(client)
    assert client.post(f"/api/incidents/{a['id']}/assess").status_code == 503
    assert client.get(f"/api/incidents/{a['id']}").json()['assessment'] is None


def test_lifecycle_stale_updates_and_audit(client):
    a = report(client)
    url = f"/api/incidents/{a['id']}/lifecycle"
    assert client.patch(url, json={'status':'resolved','reason':'skip','version':1}).status_code == 409
    for version, status in enumerate(['triaged','assigned','in_progress','resolved'], 1):
        r = client.patch(url, json={'status':status,'reason':'Verified by operator','version':version,'assignee':'Roads team'})
        assert r.status_code == 200
    assert len(r.json()['events']) == 5
    assert client.patch(url, json={'status':'triaged','reason':'Reopen','version':1}).status_code == 409
    assert client.get('/api/dashboard').json()['resolved'] == 1


def test_assignment_requires_owner(client):
    a = report(client)
    url = f"/api/incidents/{a['id']}/lifecycle"
    client.patch(url, json={'status':'triaged','reason':'Reviewed','version':1})
    assert client.patch(url, json={'status':'assigned','reason':'Allocate','version':2}).status_code == 422


def test_upload_validation_and_missing_incident(client):
    a = report(client)
    url = f"/api/incidents/{a['id']}/evidence"
    assert client.post(url, files={'file':('photo.jpg',jpeg_bytes(),'image/jpeg')}).status_code == 201
    assert client.post(url, files={'file':('voice.wav',wav_bytes(),'audio/wav')}).json()['processing_status'] == 'pending_adapter'
    assert client.post(url, files={'file':('bad.html',b'<script>','text/html')}).status_code == 415
    assert client.post(url, files={'file':('empty.jpg',b'','image/jpeg')}).status_code == 422
    assert client.post(url, files={'file':('large.jpg',b'x'*(10*1024*1024+1),'image/jpeg')}).status_code == 413
    assert client.get('/api/incidents/absent').status_code == 404


def test_geojson_and_intelligence_use_real_records(client):
    report(client)
    feature = client.get('/api/incidents/geojson').json()['features'][0]
    assert feature['geometry']['coordinates'] == [67.01,24.86]
    assert client.get('/api/dashboard').json()['total'] == 1
    assert client.get('/api/intelligence').status_code == 503


def test_persistence_across_app_restart(tmp_path):
    db = f"sqlite:///{tmp_path / 'persistent.db'}"
    with TestClient(create_app(db, tmp_path/'files')) as c:
        authenticate_operator(c,'admin')
        a = report(c)
        authorization=c.headers['Authorization']
    with TestClient(create_app(db, tmp_path/'files')) as c:
        c.headers['Authorization']=authorization
        assert c.get('/api/incidents/'+a['id']).status_code == 200


def test_live_mode_fails_closed(tmp_path, monkeypatch):
    monkeypatch.delenv('GROQ_API_KEY',raising=False)
    monkeypatch.delenv('HF_TOKEN',raising=False)
    monkeypatch.setenv('AI_MODE','live')
    with pytest.raises(ValueError, match='not configured'):
        create_app(f"sqlite:///{tmp_path / 'live.db'}", tmp_path/'files')
