"""Isolated workflow contracts; never seeds application data or calls a real provider."""
from uuid import uuid4
from sqlalchemy import select,func
from app.models import User,Incident
from app.ai.assistant import AssistantRun
from app.ai.providers import ProviderResult,ProviderError
from tests.test_api import client
from tests.helpers import jpeg_bytes,wav_bytes
import pytest

@pytest.fixture
def ai(monkeypatch):
    class Provider:
        calls=0
        def chat(self,messages,**kwargs):
            self.calls+=1
            schema=kwargs.get('schema',{})
            if 'supported' in schema.get('properties',{}):return ProviderResult({'supported':True,'concerns':[]},{})
            if 'title' in schema.get('properties',{}):return ProviderResult({'title':'Isolated drainage draft','description':'Temporary test observation requiring inspection.','uncertainties':['Location needs confirmation']},{})
            return ProviderResult({'summary':'Inspect the reported issue before planning repairs.','work_order_title':'Inspect reported drainage issue','checklist':['Verify the reported condition on site.'],'citizen_update':'The report awaits staff review.','limitations':['No engineering severity has been established.']},{})
        def transcribe(self,payload):return ProviderResult({'text':'Temporary spoken test observation'},{})
        def inspect_image(self,*args):return ProviderResult({'summary':'Temporary image test observation','limitations':['Test image only']},{})
    provider=Provider();monkeypatch.setattr('app.ai.assistant.provider',lambda request:provider)
    monkeypatch.setattr('app.ai.assistant.run_graph',lambda *args:{'evaluation':{'reason':'No applicable test guidance'}})
    return provider

def draft(client,**kwargs):
    return client.post('/api/ai/report-drafts',headers={'Idempotency-Key':str(uuid4())},data={'notes':'Isolated observation','allow_external_processing':'true'},**kwargs)

def confirmed(client):
    run=draft(client).json()
    body={'title':run['result']['title'],'description':run['result']['description'],'source':'citizen','latitude':0,'longitude':0}
    response=client.post('/api/ai/report-drafts/'+run['id']+'/submit',json=body)
    assert response.status_code==200,response.text
    return run,body,response.json()

def plan(client,incident):
    response=client.post('/api/incidents/'+incident['id']+'/ai-assist',headers={'Idempotency-Key':str(uuid4())},json={'version':incident['version'],'allow_external_processing':True})
    assert response.status_code==201,response.text
    return response.json()

def test_multimodal_draft_does_not_create_incident_until_confirmed(client,ai):
    response=draft(client,files={'image':('test.jpg',jpeg_bytes(),'image/jpeg'),'audio':('test.wav',wav_bytes(),'audio/wav')})
    assert response.status_code==201,response.text
    result=response.json();assert result['status']=='draft' and result['result']['transcript']
    with client.app.state.sessions() as db:assert db.scalar(select(func.count()).select_from(Incident))==0

def test_consent_validation_and_duplicate_generation(client,ai):
    url='/api/ai/report-drafts';headers={'Idempotency-Key':str(uuid4())};body={'notes':'Temporary test','allow_external_processing':'true'}
    assert client.post(url,headers=headers,data={'notes':'test'}).status_code==422
    first=client.post(url,headers=headers,data=body).json();second=client.post(url,headers=headers,data=body).json()
    assert first['id']==second['id'] and ai.calls==1
    assert client.post(url,headers=headers,data=body|{'notes':'changed'}).status_code==409
    assert draft(client,files={'audio':('bad.wav',b'not audio','audio/wav')}).status_code==422

def test_submit_is_idempotent_and_confirmed_text_is_preserved(client,ai):
    run,body,incident=confirmed(client)
    assert client.post('/api/ai/report-drafts/'+run['id']+'/submit',json=body).json()['id']==incident['id']
    assert client.post('/api/ai/report-drafts/'+run['id']+'/submit',json=body|{'title':'Changed title'}).status_code==409
    with client.app.state.sessions() as db:assert db.scalar(select(func.count()).select_from(Incident))==1

def test_plan_approval_and_generated_work_order_are_human_controlled(client,ai):
    _,_,incident=confirmed(client);run=plan(client,incident)
    assert run['status']=='awaiting_review' and run['result']['assessment'] is None
    actor=client.get('/api/auth/me').json()['id']
    work={'title':run['result']['plan']['work_order_title'],'instructions':'Human-reviewed inspection instructions','assignee_id':actor}
    url='/api/ai/assistance/'+run['id']
    assert client.post(url+'/work-order',json=work).status_code==409
    approved=client.post(url+'/approve',json={'version':run['version'],'reason':'Reviewed isolated plan'})
    assert approved.status_code==200,approved.text
    assert client.get('/api/incidents/'+incident['id']).json()['status']=='triaged'
    order=client.post(url+'/work-order',json=work)
    assert order.status_code==200,order.text
    assert client.post(url+'/work-order',json=work).json()['id']==order.json()['id']

def test_citizens_cannot_review_or_access_another_users_draft(client,ai):
    run,_,incident=confirmed(client);assistance=plan(client,incident)
    with client.app.state.sessions() as db:db.scalar(select(User)).role='citizen';db.commit()
    assert client.post('/api/ai/assistance/'+assistance['id']+'/approve',json={'version':1,'reason':'Not authorized'}).status_code==403
    credentials={'username':'different-citizen','password':'Temporary second user 482!'}
    client.post('/api/auth/register',json=credentials);client.headers['Authorization']='Bearer '+client.post('/api/auth/login',json=credentials).json()['access_token']
    assert client.get('/api/ai/report-drafts/'+run['id']).status_code==404
    assert client.get('/api/incidents/'+incident['id']+'/ai-assistance').status_code==404

def test_provider_failure_is_persisted_without_fabrication(client,ai,monkeypatch):
    monkeypatch.setattr(ai,'chat',lambda *args,**kwargs:(_ for _ in ()).throw(ProviderError('rate_limited')))
    run=draft(client).json();assert run['status']=='failed' and run['error_code']=='rate_limited' and not run['result']

def test_changed_incident_cannot_approve_stale_plan(client,ai):
    _,_,incident=confirmed(client);run=plan(client,incident)
    client.patch('/api/incidents/'+incident['id']+'/lifecycle',json={'status':'triaged','version':incident['version'],'reason':'Manual review first'})
    assert client.post('/api/ai/assistance/'+run['id']+'/approve',json={'version':run['version'],'reason':'Stale approval'}).status_code==409

def test_reject_keeps_incident_unchanged(client,ai):
    _,_,incident=confirmed(client);run=plan(client,incident)
    assert client.post('/api/ai/assistance/'+run['id']+'/reject',json={'version':run['version'],'reason':'Unsupported draft'}).json()['status']=='rejected'
    assert client.get('/api/incidents/'+incident['id']).json()['status']=='submitted'

 
def test_independent_agent_blocks_unsupported_plan(client,ai,monkeypatch):
    generate=ai.chat
    def review(messages,**kwargs):
        if 'supported' in kwargs.get('schema',{}).get('properties',{}):
            return ProviderResult({'supported':False,'concerns':['Unsupported repair']},{})
        return generate(messages,**kwargs)
    monkeypatch.setattr(ai,'chat',review)
    _,_,incident=confirmed(client)
    run=plan(client,incident)
    assert run['result']['agent_review']['concerns']==['Unsupported repair']
    assert run['result']['revision_attempts']==1
    assert run['result']['initial_review']==run['result']['agent_review']
    assert client.post('/api/ai/assistance/'+run['id']+'/approve',
        json={'version':run['version'],'reason':'Attempted approval'}).status_code==409
    assert client.get('/api/incidents/'+incident['id']).json()['status']=='submitted'

def test_one_revision_can_pass_review_without_changing_grounding(client,ai,monkeypatch):
    generate=ai.chat
    reviews=[]
    planning_prompts=[]
    def review(messages,**kwargs):
        if 'supported' in kwargs.get('schema',{}).get('properties',{}):
            reviews.append(messages)
            return ProviderResult({'supported':len(reviews)==2,
                'concerns':[] if len(reviews)==2 else ['Clarify inspection scope']},{})
        if 'checklist' in kwargs.get('schema',{}).get('properties',{}):
            planning_prompts.append(messages[0]['content'])
        return generate(messages,**kwargs)
    monkeypatch.setattr(ai,'chat',review)
    _,_,incident=confirmed(client)
    run=plan(client,incident)
    result=run['result']
    assert result['initial_review']['supported'] is False
    assert result['agent_review']['supported'] is True
    assert result['revision_attempts']==1 and len(reviews)==2
    assert len(planning_prompts)==2
    assert all('Attribute citizen observations' in prompt for prompt in planning_prompts)
    assert all('Leave unknown timelines' in prompt for prompt in planning_prompts)
    assert all('Flag material claims presented as verified without evidence' in messages[0]['content'] for messages in reviews)
    assert all('whether its checks address the material unknowns' in messages[0]['content'] for messages in reviews)
    assert result['assessment'] is None
    assert client.get('/api/incidents/'+incident['id']).json()['status']=='submitted'
