from datetime import datetime,timedelta,timezone
from sqlalchemy import select
from app.models import User,Evidence,AuditRecord
from tests.test_api import client,report
from tests.helpers import jpeg_bytes

def setup_evidence(client):
    incident=report(client)
    evidence=client.post('/api/incidents/'+incident['id']+'/evidence',files={'file':('old.jpg',jpeg_bytes(),'image/jpeg')}).json()
    with client.app.state.sessions() as db:
        db.scalar(select(User)).role='admin'
        db.get(Evidence,evidence['id']).created_at=(datetime.now(timezone.utc)-timedelta(days=400)).isoformat()
        db.commit()
    return evidence

def test_retention_preview_does_not_delete_and_apply_is_audited(client):
    evidence=setup_evidence(client)
    preview=client.get('/api/administration/retention?days=365').json()
    assert preview['total']==1
    assert client.get('/api/evidence/'+evidence['id']+'/download').status_code==200
    body={'days':365,'items':[{'id':v['id'],'version':v['version']} for v in preview['items']],'reason':'Isolated retention test','confirm_permanent_deletion':True}
    result=client.post('/api/administration/retention',json=body)
    assert result.status_code==200 and result.json()['purged']==1
    assert client.get('/api/evidence/'+evidence['id']+'/download').status_code==404
    assert client.get('/api/administration/retention').json()['total']==0
    assert client.post('/api/administration/retention',json=body).status_code==409
    with client.app.state.sessions() as db:
        assert db.scalar(select(AuditRecord).where(AuditRecord.action=='evidence_bytes_purged')).actor==db.scalar(select(User)).id

def test_retention_requires_confirmation_and_current_versions(client):
    evidence=setup_evidence(client)
    item=client.get('/api/administration/retention').json()['items'][0]
    body={'days':365,'items':[{'id':item['id'],'version':item['version']}],'reason':'Isolated regression','confirm_permanent_deletion':False}
    assert client.post('/api/administration/retention',json=body).status_code==422
    body['confirm_permanent_deletion']=True;body['items'][0]['version']+=1
    assert client.post('/api/administration/retention',json=body).status_code==409
    assert client.get('/api/evidence/'+evidence['id']+'/download').status_code==200

def test_retention_admin_only(client):
    with client.app.state.sessions() as db:
        db.scalar(select(User)).role='staff'
        db.commit()
    assert client.get('/api/administration/retention').status_code==403
    assert client.post('/api/administration/retention',json={}).status_code==403

def test_retention_partial_storage_failure_can_be_retried(client,monkeypatch):
    evidence=setup_evidence(client)
    preview=client.get('/api/administration/retention').json()
    body={'days':365,'items':[{'id':v['id'],'version':v['version']} for v in preview['items']],'reason':'Retry test','confirm_permanent_deletion':True}
    original=client.app.state.storage.delete
    def fail(_):raise OSError('Isolated failure')
    monkeypatch.setattr(client.app.state.storage,'delete',fail)
    result=client.post('/api/administration/retention',json=body).json()
    assert result['purged']==0 and result['failed_ids']==[evidence['id']]
    assert client.get('/api/evidence/'+evidence['id']+'/download').status_code==404
    monkeypatch.setattr(client.app.state.storage,'delete',original)
    body['items']=[{'id':v['id'],'version':v['version']} for v in client.get('/api/administration/retention').json()['items']]
    assert client.post('/api/administration/retention',json=body).json()['purged']==1
