"""Admin-reviewed discovery and import of public guidance from official sites."""
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
import re
import time
from typing import Literal
from urllib.parse import unquote,urljoin,urlsplit,urlunsplit

import httpx
from fastapi import APIRouter,Depends,HTTPException,Request
from pydantic import Field
from sqlalchemy import delete
from sqlalchemy.orm import Session

from ..administration.observability import recorder
from ..auth import admin,throttle
from ..database import session
from ..models import User
from ..schemas import Input
from .models import GuidanceCandidate
from .providers import ProviderClient,ProviderError
from .routes import index_document,ingest,live
from .schemas import KnowledgeCreate,KnowledgeOut

router=APIRouter(tags=['Guidance discovery'])
PUBLISHERS={
    'pwasa.punjab.gov.pk':'Punjab Water and Sanitation Authority',
    'wasa.punjab.gov.pk':'Water and Sanitation Agency',
    'wasalda.punjab.gov.pk':'WASA Lahore',
    'www.wasalda.punjab.gov.pk':'WASA Lahore',
    'epd.punjab.gov.pk':'Environment Protection Department, Punjab',
    'lgcd.punjab.gov.pk':'Local Government and Community Development Department, Punjab',
    'nha.gov.pk':'National Highway Authority',
    'www.nha.gov.pk':'National Highway Authority',
    'suthraapi.punjab.gov.pk':'Suthra Punjab',
    'cda.gov.pk':'Capital Development Authority',
    'www.cda.gov.pk':'Capital Development Authority',
    'newkwsc.kwsc.gos.pk':'Karachi Water and Sewerage Corporation',
    'www.lgkp.gov.pk':'Local Government Department, Khyber Pakhtunkhwa',
    'qwasa.gob.pk':'Quetta Water and Sanitation Authority',
    'www.qwasa.gob.pk':'Quetta Water and Sanitation Authority',
    'www.ndma.gov.pk':'National Disaster Management Authority',
}
TOPICS={
    'drainage':('drainage','sewer','stormwater','waterlogging','drain'),
    'roads':('pothole','pavement','road maintenance','road repair','patching'),
    'lighting':('streetlight','street light','public lighting','lighting maintenance'),
    'waste':('solid waste','sanitation','waste collection','garbage'),
}
MAX_DOWNLOAD=8*1024*1024
MAX_CANDIDATES=4
PREVIEW_SECONDS=30*60
OFFICIAL_STARTING_POINTS={
    ('lahore','drainage'):('https://pwasa.punjab.gov.pk/lahore',),
    ('punjab','waste'):('https://suthraapi.punjab.gov.pk/index.php',),
    ('pakistan','roads'):('https://nha.gov.pk/uploads/topics/16389470316461.pdf#page=40',),
    ('islamabad','lighting'):('https://www.cda.gov.pk/engineeringWing',),
    ('karachi','drainage'):('https://newkwsc.kwsc.gos.pk/',),
    ('peshawar','drainage'):('https://www.lgkp.gov.pk/public/pages/wssc',),
    ('peshawar','waste'):('https://www.lgkp.gov.pk/public/pages/wssc',),
    ('quetta','drainage'):('https://www.qwasa.gob.pk/index.html',),
}


class GuidanceSearch(Input):
    category: Literal['drainage','roads','lighting','waste']
    region: str = Field(min_length=2,max_length=100,pattern=r"^[\p{L}][\p{L}\p{M}\p{N} .,'’()\-]*$")


class GuidanceApproval(Input):
    confirm_source: Literal[True]
    jurisdiction: str|None=Field(default=None,min_length=2,max_length=120)


def official_link(value):
    try:
        url=urlsplit(value)
        allowed=(url.scheme=='https' and url.hostname in PUBLISHERS and url.port in (None,443)
                 and url.username is None and url.password is None and '\\' not in value and len(value)<=1000)
        if allowed:
            fragment=url.fragment if re.fullmatch(r'page=[1-9][0-9]{0,4}',url.fragment) else ''
            return urlunsplit(('https',url.hostname,url.path or '/',url.query,fragment))
    except ValueError:
        pass
    return None


class GuidanceHTML(HTMLParser):
    ignored={'script','style','noscript','nav','header','footer','aside','svg','form','template'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skipped=[]
        self.title=[]
        self.text=[]
        self.in_title=False

    def handle_starttag(self,tag,attrs):
        if tag in self.ignored:
            self.skipped.append(tag)
        if tag=='title':
            self.in_title=True

    def handle_endtag(self,tag):
        if self.skipped and self.skipped[-1]==tag:
            self.skipped.pop()
        if tag=='title':
            self.in_title=False

    def handle_data(self,data):
        if not self.skipped:
            (self.title if self.in_title else self.text).append(data)


def clean_text(value):
    return ' '.join(value.replace('\x00',' ').split())


def pdf_passage(payload,url,terms):
    from pypdf import PdfReader
    reader=PdfReader(BytesIO(payload))
    total=len(reader.pages)
    hint=urlsplit(url).fragment
    pages=list(range(min(total,30)))
    if hint:
        index=int(hint.removeprefix('page='))-1
        if 0<=index<total and index not in pages:
            pages.insert(0,index)
    matches=[]
    for index in pages:
        text=clean_text(reader.pages[index].extract_text() or '')
        score=sum(term in text.lower() for term in terms)
        if score and len(text)>=100:
            matches.append((score,index,text))
    if not matches:
        return None
    _,page,text=max(matches,key=lambda match:match[0])
    title=reader.metadata.title if reader.metadata else None
    return title,text,page+1


def download_guidance(client,url,category):
    url=official_link(url)
    if url is None:return None
    for _ in range(3):
        with client.stream('GET',url) as response:
            if response.is_redirect:
                url=official_link(urljoin(url,response.headers.get('location','')))
                if not url:return None
                continue
            if response.status_code!=200:return None
            mime=response.headers.get('content-type','').split(';')[0].lower()
            payload=bytearray()
            for chunk in response.iter_bytes():
                payload.extend(chunk)
                if len(payload)>MAX_DOWNLOAD:return None
            encoding=response.encoding or 'utf-8'
        break
    else:
        return None

    terms=TOPICS[category]
    parsed=urlsplit(url)
    if payload.startswith(b'%PDF-'):
        from pypdf.errors import PyPdfError
        try:passage=pdf_passage(payload,url,terms)
        except PyPdfError:
            return None
        if passage is None:return None
        title,text,page=passage
        url=urlunsplit(parsed._replace(fragment=f'page={page}'))
    elif mime in ('text/html','application/xhtml+xml'):
        parser=GuidanceHTML()
        parser.feed(payload.decode(encoding,errors='replace'))
        title,text,page=' '.join(parser.title),clean_text(' '.join(parser.text)),None
        url=urlunsplit(parsed._replace(fragment=''))
    else:
        return None

    title=clean_text(title or unquote(parsed.path.rstrip('/').rsplit('/',1)[-1]) or PUBLISHERS[parsed.hostname])
    text=text[:40000].strip()
    if len(text)<100 or not any(term in text.lower() for term in terms):return None
    return KnowledgeCreate(
        title=(title if len(title)>=3 else PUBLISHERS[parsed.hostname])[:200],
        publisher=PUBLISHERS[parsed.hostname],source_url=url,category=category,jurisdiction='Pakistan',
        page=page,text=text,revision='Web snapshot '+sha256(text.encode()).hexdigest()[:20]
    )


@router.post('/knowledge/discovery')
def discover_guidance(data: GuidanceSearch,request: Request,db: Session=Depends(session),user: User=Depends(admin)):
    settings=live(request)
    if settings.provider!='groq':
        raise HTTPException(503,'Official guidance search requires Groq browser search')
    throttle(db,'guidance-discovery:'+user.id,5,300)
    provider=ProviderClient(settings,observer=recorder(request.app.state.sessions))
    query=(f'Find guidance relevant to {data.region}, Pakistan, for {data.category}: '
           f'{", ".join(TOPICS[data.category])}. Prefer official operating, inspection or maintenance documents covering this area.')
    search_error=None
    try:
        links=provider.search_guidance(query,list(PUBLISHERS)).content['links']
    except ProviderError as error:
        links=''
        search_error=error.code
    urls=list(dict.fromkeys(url for match in re.findall(r'https://[^\s<>\[\]()"\']+',links)
                            if (url:=official_link(match.rstrip('.,;')))))[:MAX_CANDIDATES]
    expires=int(time.time())+PREVIEW_SECONDS
    candidates=[]
    skipped=0
    seen=set()
    used_fallback=False
    with httpx.Client(timeout=httpx.Timeout(7,connect=4),trust_env=False,follow_redirects=False) as client:
        for fallback,source_list in ((False,urls),(True,OFFICIAL_STARTING_POINTS.get((data.region.casefold(),data.category),()))):
            if fallback and candidates:break
            for url in source_list:
                if url in seen:continue
                seen.add(url)
                if fallback:used_fallback=True
                try:
                    document=download_guidance(client,url,data.category)
                except (httpx.HTTPError,ValueError,LookupError,ImportError,OSError):
                    document=None
                if document is None:
                    skipped+=1
                    continue
                payload=document.model_dump(mode='json')
                if any(candidate.document['source_url']==payload['source_url'] for candidate in candidates):
                    continue
                candidates.append(GuidanceCandidate(created_by=user.id,expires_at=expires,document=payload))
    db.execute(delete(GuidanceCandidate).where(GuidanceCandidate.expires_at<=int(time.time())))
    db.add_all(candidates)
    db.commit()
    return {'candidates':[{'id':candidate.id,**candidate.document} for candidate in candidates],
            'skipped':skipped,'searched_area':data.region,'used_fallback':used_fallback,'search_error':search_error}


@router.post('/knowledge/discovery/{candidate_id}/approve',response_model=KnowledgeOut)
def approve_guidance(candidate_id: str,data: GuidanceApproval,request: Request,db: Session=Depends(session),user: User=Depends(admin)):
    candidate=db.get(GuidanceCandidate,candidate_id)
    if candidate is None or candidate.created_by!=user.id or candidate.expires_at<=int(time.time()):
        raise HTTPException(404,'Discovery preview expired or unavailable. Run a new search.')
    details=candidate.document
    if data.jurisdiction:
        details=details|{'jurisdiction':data.jurisdiction}
    document=ingest(KnowledgeCreate.model_validate(details),db,user)
    if not document.active:
        raise HTTPException(409,'This source snapshot is inactive; review its existing library record')
    if document.index_status=='indexed':
        return document
    return index_document(document.id,request,db,user)
