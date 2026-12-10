"""Isolated test records; no external model is used and no application data is seeded."""
import hashlib
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import create_app
from app.models import User
from app.ai.models import KnowledgeDocument,KnowledgeChunk,AssessmentRun
from tests.helpers import authenticate_operator

@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(f"sqlite:///{tmp_path/'ai.db'}",tmp_path/'files')) as c:
        authenticate_operator(c,'admin')
        yield c

def admin(client):
    with client.app.state.sessions() as db:
        user=db.scalar(select(User));user.role='admin';db.commit()

def knowledge(client):
    admin(client)
    return client.post('/api/knowledge/documents',json={'title':'Isolated test source','source_url':'https://example.org/fixture','revision':'test-1','jurisdiction':'test-scope',
        'text':'This is an isolated testing passage, not municipal policy. '*5})

def incident(client):
    return client.post('/api/incidents',json={'title':'Temporary test incident','description':'Temporary observation for an isolated test','source':'citizen','latitude':0,'longitude':0}).json()

def pending_run(client):
    document=knowledge(client).json();record=incident(client)
    with client.app.state.sessions() as db:
        doc=db.get(KnowledgeDocument,document['id']);doc.index_status='indexed'
        chunk=db.scalar(select(KnowledgeChunk).where(KnowledgeChunk.document_id==doc.id))
        actor=db.scalar(select(User))
        run=AssessmentRun(incident_id=record['id'],created_by=actor.id,request_key=str(uuid4()),request_hash='test-only',incident_version=record['version'],jurisdiction='test-scope',provider='test-transport',model='test-contract',status='awaiting_review',
            result={'category':'roads','priority':'unassessed','explanation':'Isolated contract fixture, not an AI assessment',
                    'citations':[{'source_id':doc.id,'chunk_id':chunk.id,'quote':chunk.text[:40],'content_hash':doc.content_hash,'revision':doc.revision}]})
        db.add(run);db.commit();return run.id,run.version,record,doc.id

def test_knowledge_requires_admin_and_preserves_revision_provenance(client):
    body={'title':'Isolated test source','source_url':'https://example.org/fixture','revision':'test-1','jurisdiction':'test-scope','text':'An isolated test passage with no actual municipal guidance. '*5}
    with client.app.state.sessions() as db:
        db.scalar(select(User)).role='staff'
        db.commit()
    assert client.post('/api/knowledge/documents',json=body).status_code==403
    admin(client)
    first=client.post('/api/knowledge/documents',json=body)
    assert first.status_code==201
    assert first.json()['index_status']=='pending'
    assert client.post('/api/knowledge/documents',json=body).json()['id']==first.json()['id']
    assert client.post('/api/knowledge/documents',json=body|{'text':body['text']+' changed'}).status_code==409
    with client.app.state.sessions() as db:
        document=db.get(KnowledgeDocument,first.json()['id'])
        assert document.content_hash==hashlib.sha256(body['text'].strip().encode()).hexdigest()
        assert db.scalar(select(KnowledgeChunk)).text in document.text

def test_no_credentials_cannot_produce_assessments(client):
    record=incident(client)
    assert client.post('/api/incidents/'+record['id']+'/assess').status_code==503
    assert client.get('/api/incidents/'+record['id']+'/assessments').json()==[]
    assert client.get('/api/ai/capabilities').json()['mode']=='disabled'

def test_approval_requires_human_review_and_is_single_use(client):
    run_id,version,record,_=pending_run(client)
    assert client.get('/api/incidents/'+record['id']).json()['assessment'] is None
    response=client.post('/api/assessments/'+run_id+'/review',json={'decision':'approve','reason':'Test review decision','version':version})
    assert response.status_code==200
    saved=client.get('/api/incidents/'+record['id']).json()
    assert saved['category']=='roads' and saved['status']=='submitted'
    assert saved['assessment']['mode']=='live'
    assert client.post('/api/assessments/'+run_id+'/review',json={'decision':'approve','reason':'Repeated test decision','version':version}).status_code==409


def test_approving_context_only_guidance_preserves_existing_classification(client):
    run_id,version,record,_=pending_run(client)
    with client.app.state.sessions() as db:
        from app.models import Incident
        saved=db.get(Incident,record['id'])
        saved.category='drainage'
        db.flush()
        run=db.get(AssessmentRun,run_id)
        run.incident_version=saved.version
        run.result=run.result|{'guidance_scope':'context','category':'unclassified','supports_repairs':False}
        db.commit()
        version=run.version
    response=client.post('/api/assessments/'+run_id+'/review',json={
        'decision':'approve','reason':'Record verified context only','version':version})
    assert response.status_code==200,response.text
    saved=client.get('/api/incidents/'+record['id']).json()
    assert saved['category']=='drainage'
    assert saved['assessment']['guidance_scope']=='context'
    assert saved['assessment']['citations']

@pytest.mark.parametrize('changed',['incident','source'])
def test_stale_or_withdrawn_evidence_cannot_be_approved(client,changed):
    run_id,version,record,document_id=pending_run(client)
    if changed=='incident':
        client.patch('/api/incidents/'+record['id']+'/classification',json={'category':'other','reason':'Later human change','version':record['version']})
    else:
        assert client.post('/api/knowledge/documents/'+document_id+'/deactivate').status_code==200
    assert client.post('/api/assessments/'+run_id+'/review',json={'decision':'approve','reason':'Test review decision','version':version}).status_code==409
    assert client.get('/api/incidents/'+record['id']).json()['assessment'] is None

def test_rejection_does_not_change_incident(client):
    run_id,version,record,_=pending_run(client)
    assert client.post('/api/assessments/'+run_id+'/review',json={'decision':'reject','reason':'Insufficient support','version':version}).json()['status']=='rejected'
    assert client.get('/api/incidents/'+record['id']).json()['version']==record['version']

def test_runtime_failure_is_persisted_and_redacted(client,monkeypatch):
    from app.ai.settings import AISettings
    client.app.state.ai_settings=AISettings(mode='live',provider='groq',api_key='test-only',chat_model='test-model')
    record=incident(client)
    def fail(*_):raise RuntimeError('sensitive internal details')
    monkeypatch.setattr('app.ai.routes.run_graph',fail)
    headers={'Idempotency-Key':str(uuid4())}
    payload={'jurisdiction':'test-scope','version':1,'allow_external_processing':True}
    response=client.post('/api/incidents/'+record['id']+'/assess',json=payload,headers=headers)
    assert response.status_code==502
    assert 'sensitive' not in response.text
    result=client.get('/api/incidents/'+record['id']+'/assessments').json()
    assert result[0]['status']=='failed'
    assert client.post('/api/incidents/'+record['id']+'/assess',json=payload,headers=headers).json()['id']==result[0]['id']

def test_media_processing_requires_consent_and_review_before_selection(client,monkeypatch):
    import httpx
    from app.ai.settings import AISettings
    from app.ai.providers import ProviderClient
    from tests.helpers import wav_bytes
    config=AISettings(mode='live',provider='groq',api_key='test-only',chat_model='test-model',speech_model='test-speech')
    client.app.state.ai_settings=config
    record=incident(client)
    evidence=client.post('/api/incidents/'+record['id']+'/evidence',files={'file':('test.wav',wav_bytes(),'audio/wav')}).json()
    headers={'Idempotency-Key':str(uuid4())};url='/api/evidence/'+evidence['id']+'/analyze'
    assert client.post(url,json={'allow_external_processing':False},headers=headers).status_code==422
    with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(200,json={'text':'Temporary test transcript'}))) as transport:
        monkeypatch.setattr('app.ai.routes.ProviderClient',lambda settings,**kwargs:ProviderClient(settings,transport,**kwargs))
        first=client.post(url,json={'allow_external_processing':True},headers=headers)
        assert first.status_code==201
        analysis=first.json()
        assert analysis['status']=='awaiting_review'
        assert client.post(url,json={'allow_external_processing':True},headers=headers).json()['id']==analysis['id']
        from app.administration.models import AITrace
        with client.app.state.sessions() as db:
            traces=db.scalars(select(AITrace)).all()
            assert len(traces)==1 and traces[0].metadata_values['operation']=='transcription'
            assert 'Temporary test transcript' not in str(traces[0].metadata_values)
    payload={'jurisdiction':'test-scope','version':1,'allow_external_processing':True,'media_ids':[analysis['id']]}
    assert client.post('/api/incidents/'+record['id']+'/assess',json=payload,headers={'Idempotency-Key':str(uuid4())}).status_code==409
    assert client.post('/api/media-analyses/'+analysis['id']+'/review',json={'decision':'approve','reason':'Test transcript verified','version':analysis['version']}).json()['status']=='approved'
    admin(client)
    assert client.delete('/api/evidence/'+evidence['id']).status_code==200
    assert client.get('/api/evidence/'+evidence['id']+'/analyses').status_code==404

def test_concurrent_source_deactivation_prevents_approval(client):
    from fastapi import HTTPException
    from sqlalchemy import event
    from app.ai.routes import review_assessment,deactivate
    from app.ai.schemas import Review
    run_id,version,record,document_id=pending_run(client)
    actor=client.get('/api/auth/me').json()['id']
    with client.app.state.sessions() as first,client.app.state.sessions() as second:
        user1=first.get(User,actor);user2=second.get(User,actor)
        def remove_source(*_):deactivate(document_id,second,user2)
        event.listen(first,'before_flush',remove_source,once=True)
        with pytest.raises(HTTPException) as error:
            review_assessment(run_id,Review(decision='approve',reason='Test concurrent review',version=version),first,user1)
        assert error.value.status_code==409
    assert client.get('/api/incidents/'+record['id']).json()['assessment'] is None
