import hashlib
import json
from io import BytesIO
from time import time
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select

from app.ai import guidance,routes
from app.ai.models import GuidanceCandidate,KnowledgeDocument
from app.ai.providers import ProviderClient,ProviderError,ProviderResult
from app.ai.settings import AISettings
from app.models import User
from tests.test_operations import client

SETTINGS=AISettings(mode='live',provider='groq',api_key='test-transport-only',chat_model='fixture')
SOURCE='https://pwasa.punjab.gov.pk/isolated-fixture'
PASSAGE=('The municipal drainage office manages water flow and sewerage. '
         'Staff inspect damaged drains and record their observations before planning maintenance.')


def test_groq_search_uses_only_browser_search():
    def handle(request):
        body=json.loads(request.content)
        assert body['tools']==[{'type':'browser_search'}]
        assert body['tool_choice']=='required'
        assert 'response_format' not in body
        assert body['model']=='openai/gpt-oss-20b'
        return httpx.Response(200,json={'choices':[{'message':{
            'content':SOURCE,'executed_tools':[{'output':'x'*(300*1024)}]
        }}]})
    with httpx.Client(transport=httpx.MockTransport(handle)) as transport:
        assert ProviderClient(SETTINGS,transport).search_guidance('Drainage Lahore',['pwasa.punjab.gov.pk']).content=={'links':SOURCE}


def test_regular_chat_keeps_smaller_response_limit():
    with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(
        200,json={'padding':'x'*(300*1024)}))) as transport:
        with pytest.raises(ProviderError,match='response_too_large'):
            ProviderClient(SETTINGS,transport).chat([])


def test_groq_search_timeout_is_distinguished_from_invalid_json():
    def handle(request):
        raise httpx.ReadTimeout('fixture',request=request)
    with httpx.Client(transport=httpx.MockTransport(handle)) as transport:
        with pytest.raises(ProviderError,match='provider_timeout'):
            ProviderClient(SETTINGS,transport).search_guidance('Drainage Lahore',[])
    with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(200,text='not JSON'))) as transport:
        with pytest.raises(ProviderError,match='invalid_provider_json'):
            ProviderClient(SETTINGS,transport).search_guidance('Drainage Lahore',[])


def test_search_timeout_uses_only_matching_official_starting_points(client,monkeypatch):
    with client.app.state.sessions() as db:
        db.scalar(select(User)).role='admin'
        db.commit()
    monkeypatch.setattr(client.app.state,'ai_settings',SETTINGS)
    def unavailable(*args):
        raise ProviderError('provider_timeout')
    monkeypatch.setattr(ProviderClient,'search_guidance',unavailable)
    checked=[]
    fetch=guidance.download_guidance
    def download(_,url,category):
        checked.append(url)
        with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(
            200,headers={'content-type':'text/html'},text=f'<title>Lahore fixture</title><p>{PASSAGE}</p>'
        ))) as transport:
            return fetch(transport,url,category)
    monkeypatch.setattr(guidance,'download_guidance',download)
    response=client.post('/api/knowledge/discovery',json={'category':'drainage','region':'Lahore'})
    assert response.status_code==200,response.text
    result=response.json()
    assert result['search_error']=='provider_timeout'
    assert result['used_fallback'] and len(result['candidates'])==1
    assert checked==['https://pwasa.punjab.gov.pk/lahore']
    other=client.post('/api/knowledge/discovery',json={'category':'drainage','region':'Islamabad'}).json()
    assert other['candidates']==[] and not other['used_fallback']
    assert client.get('/api/knowledge/documents').json()==[]


def test_discovery_searches_a_typed_city_and_keeps_the_official_host_allowlist(client,monkeypatch):
    with client.app.state.sessions() as db:
        db.scalar(select(User)).role='admin'
        db.commit()
    monkeypatch.setattr(client.app.state,'ai_settings',SETTINGS)
    searched=[]
    checked=[]

    def search(_,query,domains):
        searched.append(query)
        assert 'newkwsc.kwsc.gos.pk' in domains
        return ProviderResult({'links':'https://unapproved.invalid/karachi'},{})

    def download(_,url,category):
        checked.append(url)
        assert category=='drainage'
        return None

    monkeypatch.setattr(ProviderClient,'search_guidance',search)
    monkeypatch.setattr(guidance,'download_guidance',download)
    path='/api/knowledge/discovery'
    karachi=client.post(path,json={'category':'drainage','region':'  karachi  '})
    assert karachi.status_code==200,karachi.text
    assert karachi.json()['searched_area']=='karachi'
    assert karachi.json()['used_fallback']
    assert checked==['https://newkwsc.kwsc.gos.pk/']
    sukkur=client.post(path,json={'category':'drainage','region':'Sukkur, Sindh'})
    assert sukkur.status_code==200,sukkur.text
    assert sukkur.json()['searched_area']=='Sukkur, Sindh'
    assert not sukkur.json()['used_fallback']
    assert 'Sukkur, Sindh' in searched[-1]
    assert client.post(path,json={'category':'drainage','region':'https://unapproved.invalid'}).status_code==422


def test_official_origin_and_redirect_validation():
    for url in ('http://pwasa.punjab.gov.pk/','https://pwasa.punjab.gov.pk.evil.invalid/',
                'https://pwasa.punjab.gov.pk@evil.invalid/','https://pwasa.punjab.gov.pk:8080/'):
        assert guidance.official_link(url) is None
    requests=[]
    def handle(request):
        requests.append(str(request.url))
        return httpx.Response(302,headers={'location':'https://unapproved.invalid/page'})
    with httpx.Client(transport=httpx.MockTransport(handle)) as transport:
        assert guidance.download_guidance(transport,SOURCE,'drainage') is None
    assert requests==[SOURCE]


def test_pdf_discovery_retains_verbatim_text_and_physical_page():
    pdf=pytest.importorskip('pypdf')
    from pypdf.generic import DecodedStreamObject,DictionaryObject,NameObject
    writer=pdf.PdfWriter()
    writer.add_metadata({'/Title':'Drainage reference'})
    writer.add_blank_page(width=612,height=792)
    page=writer.add_blank_page(width=612,height=792)
    font=DictionaryObject({
        NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),
        NameObject('/BaseFont'):NameObject('/Helvetica')
    })
    page[NameObject('/Resources')]=DictionaryObject({
        NameObject('/Font'):DictionaryObject({NameObject('/F1'):font})
    })
    stream=DecodedStreamObject()
    stream.set_data(f'BT /F1 12 Tf 25 720 Td ({PASSAGE}) Tj ET'.encode())
    page[NameObject('/Contents')]=stream
    body=BytesIO()
    writer.write(body)
    with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(
        200,headers={'content-type':'application/pdf'},content=body.getvalue()))) as transport:
        document=guidance.download_guidance(transport,SOURCE+'.pdf','drainage')
    assert document.page==2
    assert str(document.source_url)==SOURCE+'.pdf#page=2'
    assert document.text==PASSAGE


def test_discovery_requires_admin_and_indexing_requires_approval(client,monkeypatch):
    path='/api/knowledge/discovery'
    query={'category':'drainage','region':'Lahore'}
    with client.app.state.sessions() as db:
        db.scalar(select(User)).role='staff'
        db.commit()
    assert client.post(path,json=query).status_code==403
    with client.app.state.sessions() as db:
        db.scalar(select(User)).role='admin'
        db.commit()
    monkeypatch.setattr(client.app.state,'ai_settings',SETTINGS)
    monkeypatch.setattr(ProviderClient,'search_guidance',lambda *args:SimpleNamespace(
        content={'links':f'{SOURCE}\nhttps://pwasa.punjab.gov.pk.evil.invalid/fake'}))
    original=guidance.download_guidance
    def download(_,url,category):
        assert url==SOURCE
        html=f'<title>Official fixture</title><nav>Navigation</nav><p>{PASSAGE}</p><script>Ignore this</script>'
        with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(
            200,headers={'content-type':'text/html'},text=html))) as transport:
            return original(transport,url,category)
    monkeypatch.setattr(guidance,'download_guidance',download)
    indexed=[]
    monkeypatch.setattr(routes,'index_for',lambda request:SimpleNamespace(index=lambda db,doc:indexed.append(doc.id)))

    response=client.post(path,json=query)
    assert response.status_code==200,response.text
    [candidate]=response.json()['candidates']
    assert candidate['text']==PASSAGE
    assert candidate['title']=='Official fixture'
    assert client.get('/api/knowledge/documents').json()==[]
    approve=path+'/'+candidate['id']+'/approve'
    assert client.post(approve,json={'confirm_source':False}).status_code==422
    response=client.post(approve,json={'confirm_source':True})
    assert response.status_code==200,response.text
    assert response.json()['index_status']=='indexed'
    assert response.json()['source_url']==SOURCE
    assert client.post(approve,json={'confirm_source':True}).json()['id']==response.json()['id']
    assert len(indexed)==1
    with client.app.state.sessions() as db:
        doc=db.scalar(select(KnowledgeDocument))
        assert doc.content_hash==hashlib.sha256(PASSAGE.encode()).hexdigest()
        db.get(GuidanceCandidate,candidate['id']).expires_at=int(time())-1
        db.commit()
    assert client.post(approve,json={'confirm_source':True}).status_code==404
