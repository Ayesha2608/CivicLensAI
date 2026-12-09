"""Isolated workflow contracts; never seeds application data or calls a real provider."""
from uuid import uuid4
from sqlalchemy import select,func
from app.models import User,Incident
from app.ai.assistant import AssistantRun
from app.ai.providers import ProviderResult,ProviderError
from tests.test_api import client
from tests.helpers import jpeg_bytes,wav_bytes
import json
import pytest

@pytest.fixture
def ai(monkeypatch):
    class Provider:
        calls=0
        def chat(self,messages,**kwargs):
            self.calls+=1
            schema=kwargs.get('schema',{})
            if 'supported' in schema.get('properties',{}):return ProviderResult({'supported':True,'concerns':[]},{})
            if 'title' in schema.get('properties',{}):return ProviderResult({'title':'Isolated drainage draft','description':'Temporary test observation requiring inspection.','follow_up_topics':['extent','access']},{})
            return ProviderResult({'summary':'Inspect the reported issue before planning repairs.','work_order_title':'Inspect reported drainage issue','checklist':['Verify the reported condition on site.'],'citizen_update':'The report awaits staff review.','limitations':['No engineering severity has been established.']},{})
        def transcribe(self,payload,**kwargs):return ProviderResult({'text':'Temporary spoken test observation'},{})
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


def test_revision_reuses_evidence_and_never_repeats_closed_topics(client,ai,monkeypatch):
    run=draft(client,files={'audio':('test.wav',wav_bytes(),'audio/wav')}).json()
    assert run['result']['follow_up']['topic']=='extent'
    inputs=[]
    def revision(messages,**kwargs):
        inputs.append(json.loads(messages[1]['content']))
        return ProviderResult({'title':'Changed by model','description':'Rewritten by the model.',
                               'follow_up_topics':['extent','access','first_observed','visible_condition']},{})
    monkeypatch.setattr(ai,'chat',revision)
    monkeypatch.setattr(ai,'transcribe',lambda *_:pytest.fail('Do not retranscribe evidence on revision'))
    base={'title':'Citizen-edited title','description':'Citizen-edited description to preserve.',
          'allow_external_processing':True}

    def revise(item,**answers):
        return client.post('/api/ai/report-drafts/'+item['id']+'/revise',
            headers={'Idempotency-Key':str(uuid4())},json=base|{'version':item['version']}|answers)

    first=revise(run,answer='I don’t know.')
    assert first.status_code==201,first.text
    first=first.json()
    assert first['result']['clarifications'][0]['unknown'] is True
    assert first['result']['follow_up']['topic']=='access'
    assert first['result']['title']==base['title']
    assert first['result']['description']==base['description']
    second=revise(first,answer='People stepped into the road.').json()
    assert second['result']['follow_up']['topic']=='first_observed'
    assert second['result']['description'].endswith('People stepped into the road.')
    assert [item['topic'] for item in inputs[1]['clarifications']]==['extent','access']
    assert inputs[1]['transcript']=='Temporary spoken test observation'
    third=revise(second,unknown=True,description=second['result']['description']).json()
    assert third['result']['follow_up'] is None
    assert len(third['result']['clarifications'])==3
    submission={'title':base['title'],'description':base['description'],'source':'citizen','latitude':0,'longitude':0}
    assert client.post('/api/ai/report-drafts/'+run['id']+'/submit',json=submission).status_code==409
    assert client.post('/api/ai/report-drafts/'+third['id']+'/submit',json=submission).status_code==200


def test_failed_revision_keeps_previous_draft_and_retry_key_is_idempotent(client,ai,monkeypatch):
    run=draft(client).json()
    url='/api/ai/report-drafts/'+run['id']
    body={'version':run['version'],'title':run['result']['title'],'description':run['result']['description'],
          'unknown':True,'allow_external_processing':True}
    headers={'Idempotency-Key':str(uuid4())}
    monkeypatch.setattr(ai,'chat',lambda *args,**kwargs:(_ for _ in ()).throw(ProviderError('rate_limited')))
    failed=client.post(url+'/revise',json=body,headers=headers).json()
    assert failed['status']=='failed' and failed['error_code']=='rate_limited'
    assert client.post(url+'/revise',json=body,headers=headers).json()['id']==failed['id']
    assert client.get(url).json()['status']=='draft'


def test_urdu_selection_and_unedited_draft_preserve_a_missed_observation(client,ai,monkeypatch):
    def transcribe(payload,*,language):
        assert language=='ur'
        return ProviderResult({'text':'سڑک پر پانی کھڑا تھا'},{})
    monkeypatch.setattr(ai,'transcribe',transcribe)
    run=client.post('/api/ai/report-drafts',headers={'Idempotency-Key':str(uuid4())},
        data={'allow_external_processing':'true','audio_language':'ur'},
        files={'audio':('test.wav',wav_bytes(),'audio/wav')}).json()
    assert run['result']['transcript']=='سڑک پر پانی کھڑا تھا'
    answer='Pedestrians stepped into the road.'
    response=client.post('/api/ai/report-drafts/'+run['id']+'/revise',
        headers={'Idempotency-Key':str(uuid4())},json={
            'version':run['version'],'title':run['result']['title'],'description':run['result']['description'],
            'allow_external_processing':True,'answer':answer})
    assert response.status_code==201,response.text
    assert response.json()['result']['description'].endswith(answer)


def test_ai_report_without_pin_can_generate_an_inspection_plan(client,ai):
    run=draft(client).json()
    response=client.post('/api/ai/report-drafts/'+run['id']+'/submit',json={
        'title':run['result']['title'],'description':run['result']['description'],
        'source':'citizen','location_description':'Outside the public market'
    })
    assert response.status_code==200,response.text
    record=response.json()
    assert record['latitude'] is None and record['longitude'] is None
    assert record['location_confidence']=='unverified'
    result=plan(client,record)
    assert result['status']=='awaiting_review'
    assert result['result']['duplicate_candidates']==[]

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


def test_retry_resumes_at_failed_reviewer_without_repeating_agents(client,ai,monkeypatch):
    _,_,incident=confirmed(client)
    calls=[]
    original=ai.chat
    def grounding(*args):
        calls.append('assessment')
        return {'evaluation':{'reason':'No applicable guidance'}}
    def chat(messages,**kwargs):
        if 'supported' in kwargs['schema']['properties']:
            calls.append('review')
            if calls.count('review')==1:raise ProviderError('rate_limited',retry_after=60)
        else:
            calls.append('plan')
        return original(messages,**kwargs)
    monkeypatch.setattr('app.ai.assistant.run_graph',grounding)
    monkeypatch.setattr(ai,'chat',chat)
    failed=plan(client,incident)
    assert failed['status']=='failed'
    assert failed['result']['stage']=='agent_review'
    assert failed['result']['retry_after_seconds']==60
    assert 'checkpoint' not in failed['result']
    resumed=plan(client,incident)
    assert resumed['status']=='awaiting_review'
    assert calls==['assessment','plan','review','review']
    assert client.get('/api/incidents/'+incident['id']).json()['status']=='submitted'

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

def test_repeated_draft_sentences_are_removed_and_included_clarification_is_not_appended(client,ai,monkeypatch):
    monkeypatch.setattr(ai,'chat',lambda *args,**kwargs:ProviderResult({
        'title':'Standing water',
        'description':'Water covered part of the street. No field action is requested. '
                      'Pedestrians stepped into the road. no field action is requested.',
        'follow_up_topics':['extent'],
    },{}))
    run=draft(client,files={'image':('test.jpg',jpeg_bytes(),'image/jpeg')}).json()
    assert run['result']['description'].casefold().count('no field action is requested')==1
    revised=client.post('/api/ai/report-drafts/'+run['id']+'/revise',
        headers={'Idempotency-Key':str(uuid4())},json={
            'version':run['version'],'title':run['result']['title'],'description':run['result']['description'],
            'allow_external_processing':True,'answer':'Pedestrians stepped into the road!',
        }).json()
    assert revised['result']['description'].count('Pedestrians stepped into the road')==1


def test_explicit_demo_report_stays_in_the_workspace(client,ai,monkeypatch):
    _,_,incident=confirmed(client)
    with client.app.state.sessions() as db:
        db.get(Incident,incident['id']).title='[DEMO TEST] Standing water'
        db.commit()
        incident['version']=db.get(Incident,incident['id']).version
    monkeypatch.setattr(ai,'chat',lambda *args,**kwargs:pytest.fail('A demo plan should use simulation steps'))
    run=plan(client,incident)
    result=run['result']
    assert result['demo_only'] and result['approval_available']
    assert 'workspace' in result['plan']['checklist'][0]
    url='/api/ai/assistance/'+run['id']
    approval=client.post(url+'/approve',json={'version':run['version'],'reason':'Simulation reviewed'})
    assert approval.status_code==200,approval.text
    order=client.post(url+'/work-order',json={'title':'Demo inspection','instructions':'Inspect the report'})
    assert order.status_code==409


def test_contradictory_reviewer_output_cannot_be_approved(client,ai,monkeypatch):
    chat=ai.chat

    def respond(messages,**kwargs):
        if 'supported' in kwargs['schema']['properties']:
            return ProviderResult({'supported':True,'concerns':['The plan invents a commitment.']},{})
        return chat(messages,**kwargs)

    monkeypatch.setattr(ai,'chat',respond)
    _,_,incident=confirmed(client)
    run=plan(client,incident)
    assert run['result']['agent_review']['supported'] is False
    assert run['result']['revision_attempts']==1
    assert run['result']['approval_available'] is False
    assert client.post('/api/ai/assistance/'+run['id']+'/approve',json={
        'version':run['version'],'reason':'Attempted conflicting approval',
    }).status_code==409

def test_urdu_float_recording_can_be_corrected_without_regenerating_media(client,ai,monkeypatch):
    import io
    import struct
    import wave

    samples=struct.pack('<80f',*([0.5]*80))
    fmt=struct.pack('<HHIIHH',3,1,8000,32000,4,32)
    chunks=b'WAVEfmt '+struct.pack('<I',len(fmt))+fmt+b'data'+struct.pack('<I',len(samples))+samples
    audio=b'RIFF'+struct.pack('<I',len(chunks))+chunks

    def transcribe(payload,*,language):
        assert language=='ur'
        with wave.open(io.BytesIO(payload)) as decoded:
            assert decoded.getsampwidth()==2 and decoded.getnframes()==80
        return ProviderResult({'text':'غلط متن'},{})

    def chat(messages,**kwargs):
        context=json.loads(messages[1]['content'])
        description='Water covered the road.' if context['transcript']=='درست متن' else 'Water gathered nearby.'
        return ProviderResult({'title':'Standing water','description':description,'follow_up_topics':[]},{})

    monkeypatch.setattr(ai,'transcribe',transcribe)
    monkeypatch.setattr(ai,'chat',chat)
    draft=client.post('/api/ai/report-drafts',headers={'Idempotency-Key':str(uuid4())},
                      data={'audio_language':'ur','allow_external_processing':'true'},
                      files={'audio':('float.wav',audio,'audio/wav')}).json()
    assert draft['status']=='draft' and draft['result']['follow_up'] is None
    monkeypatch.setattr(ai,'transcribe',lambda *args,**kwargs:pytest.fail('Correction must not retranscribe audio'))
    response=client.post('/api/ai/report-drafts/'+draft['id']+'/revise',
        headers={'Idempotency-Key':str(uuid4())},json={
            'version':draft['version'],'title':draft['result']['title'],
            'description':draft['result']['description'],'corrected_transcript':'درست متن',
            'allow_external_processing':True})
    assert response.status_code==201,response.text
    result=response.json()['result']
    assert result['transcript']=='درست متن'
    assert result['original_transcript']=='غلط متن'
    assert result['description']=='Water covered the road.'

def test_written_observation_survives_an_ai_paraphrase(client,ai,monkeypatch):
    notes='Pedestrians stepped into the road to avoid the pooled water.'
    monkeypatch.setattr(ai,'chat',lambda *args,**kwargs:ProviderResult({
        'title':'Standing water','description':'Pedestrians stepped into the wet area.',
        'follow_up_topics':[],
    },{}))
    response=client.post('/api/ai/report-drafts',headers={'Idempotency-Key':str(uuid4())},
        data={'notes':notes,'allow_external_processing':'true'})
    assert response.status_code==201,response.text
    assert response.json()['result']['description']==notes
