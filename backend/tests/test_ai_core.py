"""Isolated protocol fixtures, never application knowledge or runtime mock mode."""
import json
import httpx
import pytest
from app.ai.providers import ProviderClient,ProviderError
from app.ai.settings import AISettings
from app.ai.knowledge import split_text,lexical_embedding
from app.ai.workflow import validate_draft,DraftError

def settings(**changes):
    return AISettings(mode='live',provider='groq',api_key='test-transport-only',chat_model='test-model',**changes)

def test_provider_sends_authenticated_real_protocol_and_validates_json():
    def handle(request):
        assert request.url==httpx.URL('https://api.groq.com/openai/v1/chat/completions')
        assert request.headers['authorization']=='Bearer test-transport-only'
        payload=json.loads(request.content)
        assert payload['model']=='test-model'
        assert payload['response_format']=={'type':'json_object'}
        return httpx.Response(200,json={'choices':[{'message':{'content':'{"sufficient":true}'}}],'usage':{'total_tokens':12}})
    with httpx.Client(transport=httpx.MockTransport(handle)) as transport:
        result=ProviderClient(settings(),transport).chat([{'role':'user','content':'Protocol fixture'}])
    assert result.content=={'sufficient':True}
    assert result.usage=={'total_tokens':12}


def test_groq_oss_uses_requested_strict_schema_and_bounded_output():
    schema={'type':'object','properties':{'summary':{'type':'string'}},'required':['summary'],'additionalProperties':False}
    def handle(request):
        payload=json.loads(request.content)
        assert payload['max_tokens']==4096 and payload['reasoning_effort']=='low'
        assert payload['include_reasoning'] is False
        assert payload['response_format']['json_schema']['schema']==schema
        assert payload['response_format']['json_schema']['strict'] is True
        return httpx.Response(200,json={'choices':[{'message':{'content':'{"summary":"Protocol check"}'}}]})
    with httpx.Client(transport=httpx.MockTransport(handle)) as transport:
        provider=ProviderClient(AISettings(mode='live',api_key='test-only',chat_model='openai/gpt-oss-20b'),transport)
        assert provider.chat([],schema=schema).content['summary']=='Protocol check'

@pytest.mark.parametrize('status',[401,429,500])
def test_provider_errors_do_not_expose_upstream_content(status):
    with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(status,text='secret upstream response'))) as transport:
        with pytest.raises(ProviderError) as error:
            ProviderClient(settings(),transport).chat([])
    assert 'secret' not in str(error.value)


def test_groq_chat_retries_once_after_a_short_cooldown(monkeypatch):
    waits=[]
    monkeypatch.setattr('app.ai.providers.time.sleep',waits.append)
    responses=iter([
        httpx.Response(429,headers={'Retry-After':'2'}),
        httpx.Response(200,json={'choices':[{'message':{'content':'{"supported":true}'}}]})
    ])
    def handle(request):
        assert json.loads(request.content)['max_tokens']==900
        return next(responses)
    with httpx.Client(transport=httpx.MockTransport(handle)) as transport:
        assert ProviderClient(settings(),transport).chat([],max_tokens=900).content=={'supported':True}
    assert waits==[2]


def test_groq_chat_surfaces_long_cooldown_without_waiting(monkeypatch):
    monkeypatch.setattr('app.ai.providers.time.sleep',lambda _:pytest.fail('Do not hold the request open'))
    with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(429,headers={'Retry-After':'60'}))) as transport:
        with pytest.raises(ProviderError) as error:
            ProviderClient(settings(),transport).chat([])
    assert error.value.code=='rate_limited' and error.value.retry_after==60


def test_groq_receives_explicit_urdu_language_without_leaking_prompt():
    def handle(request):
        assert b'name="language"\r\n\r\nur\r\n' in request.content
        assert b'name="prompt"' not in request.content
        return httpx.Response(200,json={'text':'سڑک پر پانی کھڑا تھا'})
    with httpx.Client(transport=httpx.MockTransport(handle)) as transport:
        result=ProviderClient(settings(speech_model='whisper-large-v3'),transport).transcribe(b'fixture',language='ur')
    assert result.content['text']=='سڑک پر پانی کھڑا تھا'

def test_provider_rejects_malformed_json_and_no_network_without_key():
    with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(200,json={'choices':[{'message':{'content':'not JSON'}}]}))) as transport:
        with pytest.raises(ProviderError):
            ProviderClient(settings(),transport).chat([])
    with pytest.raises(ValueError):
        ProviderClient(AISettings(mode='live',provider='groq',chat_model='test-model')).chat([])

def test_chunks_retain_exact_offsets_and_embeddings_use_real_words():
    content='Temporary protocol fixture text. '*100
    chunks=split_text(content)
    assert all(content[c['start']:c['end']]==c['text'] for c in chunks)
    assert chunks[0]['start']==0 and chunks[-1]['end']==len(content)
    assert lexical_embedding('road drainage')==lexical_embedding('road drainage')
    assert lexical_embedding('road drainage')!=lexical_embedding('lighting')

def test_citations_must_reference_retrieved_chunks_and_verbatim_text():
    chunk={'id':'fixture-chunk','text':'This temporary test passage contains no municipal policy.','source_id':'fixture-doc','title':'Test fixture','source_url':'https://example.org/test','revision':'test','start':0,'end':57}
    raw={'category':'roads','priority':'unassessed','explanation':'Fixture explanation','citations':[{'chunk_id':'fixture-chunk','quote':'This temporary test passage'}]}
    result=validate_draft(raw,[chunk])
    assert result['citations'][0]['source_id']=='fixture-doc'
    with pytest.raises(DraftError):
        validate_draft(raw|{'citations':[{'chunk_id':'invented','quote':'This temporary test passage'}]},[chunk])
    with pytest.raises(DraftError):
        validate_draft(raw|{'citations':[{'chunk_id':'fixture-chunk','quote':'An invented policy passage'}]},[chunk])
    with pytest.raises(DraftError):
        validate_draft(raw|{'citations':[]},[chunk])

def test_huggingface_uses_router_and_no_credential_leaks_in_settings():
    config=AISettings(mode='live',provider='huggingface',api_key='transport-secret',chat_model='selected-test-model')
    assert 'transport-secret' not in repr(config)
    def handle(request):
        assert request.url==httpx.URL('https://router.huggingface.co/v1/chat/completions')
        return httpx.Response(200,json={'choices':[{'message':{'content':'{}'}}]})
    with httpx.Client(transport=httpx.MockTransport(handle)) as transport:
        assert ProviderClient(config,transport).chat([]).content=={}

def test_groq_speech_and_vision_transport_contracts():
    def handle(request):
        if request.url.path.endswith('/audio/transcriptions'):
            assert b'evidence.wav' in request.content
            return httpx.Response(200,json={'text':'Isolated transport transcription'})
        payload=json.loads(request.content)
        assert payload['model']=='vision-test-model'
        assert payload['messages'][1]['content'][1]['image_url']['url'].startswith('data:image/jpeg;base64,')
        return httpx.Response(200,json={'choices':[{'message':{'content':'{"summary":"Isolated protocol observation","limitations":["Not real analysis"]}'}}]})
    with httpx.Client(transport=httpx.MockTransport(handle)) as transport:
        provider=ProviderClient(settings(speech_model='speech-test-model',vision_model='vision-test-model'),transport)
        assert provider.transcribe(b'transport-fixture').content['text']=='Isolated transport transcription'
        assert provider.inspect_image(b'transport-fixture','image/jpeg').content['limitations']==['Not real analysis']

def test_retrieval_refinement_is_bounded_and_empty_evidence_never_calls_model():
    from app.ai.workflow import AssessmentNodes
    from app.ai.providers import ProviderResult
    def forbidden(*_,**kwargs):raise AssertionError('No model call without passages')
    empty=AssessmentNodes(lambda *_:[],forbidden)
    state={'query':'Test query','jurisdiction':'test','attempts':0,'observation':'Test observation'}
    state.update(empty.retrieve_node(state));state.update(empty.evaluate_node(state))
    assert empty.route(state)=='finish'
    nodes=AssessmentNodes(lambda *_:[{'id':'test','text':'Test passage'}],lambda _,**kwargs:ProviderResult({'sufficient':False,'refined_query':'refined words','reason':'Needs more evidence'},{}))
    state.update(nodes.retrieve_node(state));state.update(nodes.evaluate_node(state))
    assert state['attempts']==2 and nodes.route(state)=='finish'


def test_grounding_repairs_invalid_evaluation_once():
    from app.ai.workflow import AssessmentNodes
    from app.ai.providers import ProviderResult
    calls=[]
    def invoke(messages,*,schema):
        assert set(schema['required'])==set(schema['properties'])
        assert schema['additionalProperties'] is False
        assert 'default' not in schema['properties']['scope']
        calls.append(messages)
        return ProviderResult({'sufficient':'yes'} if len(calls)==1 else {
            'sufficient':False,'refined_query':'','reason':'No applicable guidance'
        },{'total_tokens':1})

    result=AssessmentNodes(None,invoke).evaluate_node({'chunks':[{'id':'test'}],'observation':'Test'})
    assert result['evaluation']['sufficient'] is False
    assert len(result['usage'])==len(calls)==2
    assert 'JSON boolean' in calls[1][0]['content']


def test_context_only_guidance_is_cited_without_a_technical_conclusion():
    from app.ai.workflow import build_graph,execute_graph
    from app.ai.providers import ProviderResult
    passage='The agency operates and maintains the municipal drainage system.'
    chunk={'id':'drainage-remit','text':passage,'source_id':'fixture','title':'Agency remit',
           'source_url':'https://example.org/remit#page=3','revision':'test','start':0,
           'end':len(passage),'page':3,'publisher':'Fixture publisher'}

    class Provider:
        def chat(self,messages,*,schema,max_tokens):
            prompt=messages[0]['content']
            if 'Evaluate whether' in prompt:
                assert schema['properties']['sufficient']['type']=='boolean'
                return ProviderResult({'sufficient':True,'refined_query':'','reason':'Relevant agency remit',
                                       'scope':'context','supports_priority':True,'supports_repairs':True},{})
            assert schema['properties']['passage_ids']['items']['type']=='string'
            return ProviderResult({'category':'drainage','priority':'high','explanation':'Unsupported repairs are required.',
                                   'passage_ids':['P1']},{})

    graph=build_graph(lambda *_:[chunk],Provider())
    result=execute_graph(graph,'Citizen reports water near a drain','Pakistan')['draft']
    assert result['guidance_scope']=='context'
    assert result['category']=='unclassified' and result['priority']=='unassessed'
    assert result['supports_priority'] is False and result['supports_repairs'] is False
    assert 'Unsupported repairs' not in result['explanation']
    assert result['citations'][0]['quote']==passage
    assert result['citations'][0]['page']==3


@pytest.mark.parametrize('repair_succeeds',[True,False])
def test_grounding_repair_only_accepts_supplied_passage_ids(repair_succeeds):
    from app.ai.workflow import AssessmentNodes
    from app.ai.providers import ProviderResult
    passage='This temporary test passage contains no municipal policy.'
    chunk={'id':'test','text':passage,'source_id':'source','title':'Fixture',
           'source_url':'https://example.org/test','revision':'test','start':0,'end':len(passage)}
    calls=[]
    def invoke(messages,*,schema):
        calls.append(messages)
        passage_id='P1' if repair_succeeds and len(calls)==2 else 'invented'
        return ProviderResult({'category':'drainage','priority':'unassessed','explanation':'Fixture assessment',
                               'passage_ids':[passage_id]},{})

    nodes=AssessmentNodes(None,invoke)
    state={'chunks':[chunk],'observation':'Test'}
    if repair_succeeds:
        assert nodes.draft_node(state)['draft']['citations'][0]['quote']==passage
    else:
        with pytest.raises(DraftError) as error:
            nodes.draft_node(state)
        assert error.value.code=='invalid_assessment_citation'
    assert len(calls)==2
    assert 'listed in the supplied sources' in calls[1][0]['content']

def test_assessment_preserves_exact_passages_from_long_sources():
    from app.ai.workflow import source_passages,validate_passage_draft
    first='General notes about public infrastructure. '*18
    second='Report standing water and inspect whether the storm drain is obstructed.'
    text=first+'\n'+second
    chunk={'id':'long','text':text,'source_id':'source','title':'Fixture guide',
           'source_url':'https://example.org/source#page=8','revision':'test',
           'start':0,'end':len(text),'page':8,'jurisdiction':'Pakistan'}

    passages=source_passages([chunk])
    assert len(passages)>1
    assert all(passage['text'] in text and len(passage['text'])<=500
               for passage,_ in passages.values())
    passage_id=next(key for key,(passage,_) in passages.items() if second in passage['text'])
    draft=validate_passage_draft({
        'category':'unclassified','priority':'unassessed','explanation':'Drainage inspection context',
        'passage_ids':[passage_id,passage_id],
    },passages,[chunk])
    assert len(draft['citations'])==1
    assert second in draft['citations'][0]['quote']
    assert draft['citations'][0]['page']==8


def test_assessment_falls_back_to_pakistan_only_without_a_local_draft(monkeypatch):
    from types import SimpleNamespace
    from app.ai import routes

    visits=[]
    def execute(graph,observation,scope,*,requested_jurisdiction):
        assert requested_jurisdiction=='Karachi'
        visits.append(scope)
        result={'jurisdiction':scope,'usage':[scope]}
        if scope=='Pakistan':
            result['draft']={'category':'drainage'}
        return result

    monkeypatch.setattr(routes,'index_for',lambda _:object())
    monkeypatch.setattr(routes,'live',lambda _:settings())
    monkeypatch.setattr(routes,'build_graph',lambda *args:object())
    monkeypatch.setattr(routes,'execute_graph',execute)
    request=SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(sessions=None)))
    db=SimpleNamespace(scalar=lambda _:None)
    result=routes.run_graph(request,db,'Standing water','Karachi')
    assert visits==['Karachi','Pakistan']
    assert result['usage']==visits
    assert result['draft']['guidance_jurisdiction']=='Pakistan'
    assert result['draft']['guidance_fallback'] is True

    def local_only(graph,observation,scope,*,requested_jurisdiction):
        assert scope==requested_jurisdiction=='Karachi'
        return {'jurisdiction':scope,'draft':{'category':'drainage'}}

    monkeypatch.setattr(routes,'execute_graph',local_only)
    result=routes.run_graph(request,db,'Standing water','Karachi')
    assert result['draft']['guidance_jurisdiction']=='Karachi'
    assert result['draft']['guidance_fallback'] is False

def test_gemini_planning_uses_its_own_model_and_leaves_intake_on_groq():
    requests=[]
    config=AISettings(mode='live',api_key='fixture-groq',chat_model='openai/gpt-oss-20b',
                      vision_api_key='fixture-gemini',plan_gemini_model='gemini-3.8-flash')

    def respond(request):
        requests.append(request)
        return httpx.Response(200,json={'candidates':[{'content':{'parts':[{'text':'{"status":"ok"}'}]}}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as transport:
        result=ProviderClient(config.for_planning(),transport).chat([
            {'role':'system','content':'Return JSON.'},{'role':'user','content':'Isolated fixture.'}
        ])
    assert result.content=={'status':'ok'}
    assert config.provider=='groq' and config.chat_model=='openai/gpt-oss-20b'
    request=requests[0]
    assert request.url.path=='/v1beta/models/gemini-3.8-flash:generateContent'
    assert request.headers['x-goog-api-key']=='fixture-gemini'
    assert 'authorization' not in request.headers
    assert b'responseMimeType' in request.content

def test_groq_planning_override_does_not_change_intake_model():
    config=AISettings(mode='live',api_key='fixture',chat_model='openai/gpt-oss-20b',
                      plan_groq_model='openai/gpt-oss-120b')
    assert config.for_planning().provider=='groq'
    assert config.for_planning().chat_model=='openai/gpt-oss-120b'
    assert config.chat_model=='openai/gpt-oss-20b'
