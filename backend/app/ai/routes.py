import hashlib
import importlib.util
import json
import os
import logging
from uuid import UUID
from fastapi import APIRouter,Depends,Header,HTTPException,Query,Request,Response
from pydantic import ValidationError
from sqlalchemy import func,select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..auth import admin,staff
from ..database import session
from ..media import canonical_wav
from ..models import User,Incident,Evidence,AuditRecord,now
from ..routes import find,commit
from ..schemas import IncidentOut
from .models import KnowledgeDocument,KnowledgeChunk,AssessmentRun,MediaAnalysis
from .schemas import KnowledgeCreate,KnowledgeOut,AssessRequest,Consent,Review,RunOut,MediaOut,VisionOutput
from .knowledge import split_text,ChromaKnowledge,DependencyUnavailable,retrieval_mode
from .providers import ProviderClient,ProviderError
from .workflow import build_graph,execute_graph,DraftError
from ..administration.observability import recorder

router=APIRouter(tags=['AI and knowledge'])

def live(request):
    settings=request.app.state.ai_settings
    if settings.mode!='live':raise HTTPException(503,'AI is disabled; configure a real provider and model during setup')
    return settings

def index_for(request):
    try:return ChromaKnowledge(request.app.state.ai_settings.chroma_path)
    except DependencyUnavailable as error:raise HTTPException(503,str(error)) from None

def run_graph(request,db,observation,jurisdiction,category=None):
    index=index_for(request)
    settings=live(request)
    planning=settings.for_planning()
    observer=recorder(request.app.state.sessions)
    provider=ProviderClient(planning,observer=observer)
    search_provider=provider if planning is settings else ProviderClient(settings,observer=observer)
    area=jurisdiction.strip()
    scope='Pakistan' if area.casefold()=='pakistan' else area
    if scope!='Pakistan':
        indexed_scope=db.scalar(select(KnowledgeDocument.jurisdiction).where(
            KnowledgeDocument.active.is_(True),KnowledgeDocument.index_status=='indexed',
            func.lower(KnowledgeDocument.jurisdiction)==area.lower(),
        ).order_by((KnowledgeDocument.jurisdiction!=area),KnowledgeDocument.jurisdiction).limit(1))
        scope=indexed_scope or scope
    automatic=os.getenv('CIVICLENS_AUTOMATIC_GUIDANCE','false').lower()=='true'
    retrieval_failed=False
    citation_rejected=False

    def retrieve(query, target, **filters):
        nonlocal retrieval_failed
        try:
            return index.retrieve(db,query,target,category=category,**filters)
        except HTTPException:
            raise
        except Exception as error:
            if not automatic:
                raise
            retrieval_failed=True
            logging.getLogger(__name__).warning('Automatic guidance retrieval unavailable (%s)',type(error).__name__)
            return []

    def execute_candidate(graph,target):
        nonlocal citation_rejected
        try:
            return execute_graph(graph,observation,target,requested_jurisdiction=area)
        except DraftError as error:
            if error.code!='invalid_assessment_citation':
                raise
            citation_rejected=True
            logging.getLogger(__name__).warning('Assessment omitted a citation that failed source verification')
            return {'jurisdiction':target,'usage':[]}

    def scoped_run(graph, target):
        result=execute_candidate(graph,target)
        if not result.get('draft') and target!='Pakistan':
            fallback=execute_candidate(graph,'Pakistan')
            fallback['usage']=result.get('usage',[])+fallback.get('usage',[])
            return fallback
        return result

    result=None
    if automatic:
        from .automatic_guidance import assessment_topics,index_documents,live_documents,pdf_documents
        topics=assessment_topics(observation,category)
        live_ids=index_documents(db,index,live_documents(search_provider,area,topics))
        if live_ids:
            graph=build_graph(lambda query,scope:retrieve(query,scope,source_ids=live_ids),provider)
            result=scoped_run(graph,'Pakistan')
        if not result or not result.get('draft'):
            pdf_ids=index_documents(db,index,pdf_documents(area,topics))
            if pdf_ids:
                graph=build_graph(lambda query,scope:retrieve(query,scope,source_ids=pdf_ids),provider)
                pdf_result=scoped_run(graph,scope)
                pdf_result['usage']=(result or {}).get('usage',[])+pdf_result.get('usage',[])
                result=pdf_result
    if not result or not result.get('draft'):
        graph=build_graph(lambda query,scope:retrieve(query,scope),provider)
        fallback=scoped_run(graph,scope)
        fallback['usage']=(result or {}).get('usage',[])+fallback.get('usage',[])
        result=fallback
    if not result.get('draft') and automatic:
        reference_ids=index_documents(db,index,pdf_documents(area,topics,reference_only=True))
        indexed_pdfs=select(KnowledgeDocument.id).where(
            KnowledgeDocument.active.is_(True),KnowledgeDocument.index_status=='indexed',
            KnowledgeDocument.page.is_not(None),
            func.lower(KnowledgeDocument.jurisdiction).not_in({scope.lower(),'pakistan'}),
            KnowledgeDocument.category.in_(topics),
        ).order_by(KnowledgeDocument.created_at.desc()).limit(40)
        reference_ids.update(db.scalars(indexed_pdfs).all())
        if reference_ids:
            scopes=db.scalars(select(KnowledgeDocument.jurisdiction).where(
                KnowledgeDocument.id.in_(reference_ids)).distinct().order_by(KnowledgeDocument.jurisdiction)).all()
            def reference_lookup(query,_):
                return [
                    dict(chunk, reference_only=True)
                    for source_scope in scopes
                    for chunk in retrieve(query,source_scope,limit=3,source_ids=reference_ids)
                ][:5]
            references=build_graph(reference_lookup,provider)
            reference_result=execute_candidate(references,scope)
            if reference_result.get('draft'):
                reference_result['usage']=result.get('usage',[])+reference_result.get('usage',[])
                result=reference_result
    if citation_rejected and not result.get('draft'):
        result.setdefault('evaluation',{})['reason']=(
            'The generated citations did not match the retrieved source text. '
            'No cited assessment was saved. Staff can review an inspection-only plan.'
        )
    elif retrieval_failed and not result.get('draft'):
        result.setdefault('evaluation',{})['reason']='Guidance retrieval was unavailable. Staff can review an inspection-only plan.'
    if result.get('draft'):
        result['draft']['guidance_jurisdiction']=result['jurisdiction']
        result['draft']['guidance_fallback']=result['jurisdiction']!=scope
    return result

@router.get('/ai/capabilities')
def capabilities(request: Request,user: User=Depends(staff)):
    settings=request.app.state.ai_settings
    return {'mode':settings.mode,'provider':settings.provider,'chat_configured':bool(settings.api_key and settings.chat_model),
            'vision_configured':bool(settings.api_key and settings.vision_model),'speech_configured':bool(settings.provider=='groq' and settings.api_key and settings.speech_model),
            'missing_dependencies':[name for name in ('langchain_core','langgraph','chromadb') if importlib.util.find_spec(name) is None],
            'retrieval':'local_minilm_semantic' if retrieval_mode()=='semantic' else 'lexical_feature_hashing','semantic_embeddings':retrieval_mode()=='semantic','requires_external_processing_consent':True}

@router.post('/knowledge/documents',response_model=KnowledgeOut,status_code=201)
def ingest(data: KnowledgeCreate,db: Session=Depends(session),user: User=Depends(admin)):
    return store_knowledge(data,db,user)


def store_knowledge(data,db,user,*,automated=False):
    digest=hashlib.sha256(data.text.encode()).hexdigest()
    query=select(KnowledgeDocument).where(KnowledgeDocument.source_url==str(data.source_url),KnowledgeDocument.revision==data.revision,KnowledgeDocument.jurisdiction==data.jurisdiction)
    def existing_result(existing):
        if existing.content_hash!=digest or existing.title!=data.title:
            raise HTTPException(409,'Revision already exists with different content/metadata; supply a new revision')
        return existing
    existing=db.scalar(query)
    if existing:return existing_result(existing)
    document=KnowledgeDocument(**data.model_dump(exclude={'source_url'}),source_url=str(data.source_url),content_hash=digest,created_by=user.id)
    try:
        db.add(document);db.flush()
        for position,chunk in enumerate(split_text(document.text)):
            db.add(KnowledgeChunk(id=document.id+':'+str(position),document_id=document.id,**chunk))
        db.add(AuditRecord(actor=user.id,action='knowledge_imported_automatically' if automated else 'knowledge_ingested',target_id=document.id,details={'revision':document.revision}))
        db.commit()
    except IntegrityError:
        db.rollback();existing=db.scalar(query)
        if existing:return existing_result(existing)
        raise HTTPException(409,'Document could not be stored')
    return document

@router.get('/knowledge/documents',response_model=list[KnowledgeOut])
def documents(jurisdiction: str | None=Query(None,max_length=120),limit: int=Query(50,ge=1,le=100),offset: int=Query(0,ge=0),db: Session=Depends(session),user: User=Depends(staff)):
    query=select(KnowledgeDocument)
    if jurisdiction:query=query.where(KnowledgeDocument.jurisdiction==jurisdiction)
    return db.scalars(query.order_by(KnowledgeDocument.created_at.desc(),KnowledgeDocument.id).offset(offset).limit(limit)).all()

def document_by_id(db,document_id):
    document=db.get(KnowledgeDocument,document_id)
    if document is None:raise HTTPException(404,'Knowledge document not found')
    return document

@router.post('/knowledge/documents/{document_id}/index',response_model=KnowledgeOut)
def index_document(document_id: str,request: Request,db: Session=Depends(session),user: User=Depends(admin)):
    document=document_by_id(db,document_id)
    if not document.active:raise HTTPException(409,'Document is inactive')
    index=index_for(request)
    try:index.index(db,document)
    except Exception:
        document.index_status='failed';db.commit()
        raise HTTPException(503,'Vector indexing failed; document is stored and may be retried') from None
    document.index_status='indexed';commit(db)
    return document

@router.post('/knowledge/documents/{document_id}/deactivate',response_model=KnowledgeOut)
def deactivate(document_id: str,db: Session=Depends(session),user: User=Depends(admin)):
    document=document_by_id(db,document_id);document.active=False
    db.add(AuditRecord(actor=user.id,action='knowledge_deactivated',target_id=document.id,details={}))
    commit(db);return document

def selected_media(db,ids,incident_id,for_approval=False):
    output=[];evidence_records={}
    for identifier in ids:
        analysis=db.get(MediaAnalysis,str(identifier))
        evidence=db.get(Evidence,analysis.evidence_id) if analysis else None
        if not analysis or analysis.status!='approved' or not evidence or evidence.deleted_at or evidence.incident_id!=incident_id:
            raise HTTPException(409,'Selected media must be approved, active and belong to this incident')
        output.append(analysis.output)
        evidence_records[evidence.id]=evidence
    if for_approval:
        for evidence in evidence_records.values():evidence.version+=1
    return output

def verify_sources(db,result):
    if not result or not result.get('citations'):raise HTTPException(409,'Assessment has no verifiable citations')
    documents={}
    for citation in result['citations']:
        document=db.get(KnowledgeDocument,citation.get('source_id'))
        chunk=db.get(KnowledgeChunk,citation.get('chunk_id'))
        if not document or not document.active or document.index_status!='indexed' or not chunk or chunk.document_id!=document.id or document.revision!=citation.get('revision') or document.content_hash!=citation.get('content_hash') or len(citation.get('quote',''))<20 or citation.get('quote','') not in chunk.text:
            raise HTTPException(409,'Knowledge source changed or is unavailable; run a new assessment')
        documents[document.id]=document
    return list(documents.values())

@router.post('/incidents/{incident_id}/assess',response_model=RunOut,status_code=201)
def assess(incident_id: str,request: Request,response: Response,data: AssessRequest | None=None,idempotency_key: UUID | None=Header(None),db: Session=Depends(session),user: User=Depends(staff)):
    settings=live(request).for_planning()
    if data is None or idempotency_key is None:raise HTTPException(422,'Jurisdiction, version, external-processing consent and Idempotency-Key are required')
    request_hash=hashlib.sha256(json.dumps({'incident_id':incident_id,'request':data.model_dump(mode='json')},sort_keys=True).encode()).hexdigest()
    query=select(AssessmentRun).where(AssessmentRun.created_by==user.id,AssessmentRun.request_key==str(idempotency_key))
    def replay(existing):
        if existing.request_hash!=request_hash:raise HTTPException(409,'Idempotency key already used for another request')
        response.status_code=202 if existing.status=='running' else 200
        return existing
    existing=db.scalar(query)
    if existing:return replay(existing)
    incident=find(db,incident_id,user)
    if incident.version!=data.version:raise HTTPException(409,'Incident changed; reload before assessment')
    media=selected_media(db,data.media_ids,incident_id)
    observation=json.dumps({'title':incident.title,'description':incident.description,'location_description':incident.location_description,'reviewed_media':media},ensure_ascii=False)
    if len(observation)>20000:raise HTTPException(413,'Assessment input exceeds 20,000 characters; select fewer media analyses')
    run=AssessmentRun(incident_id=incident.id,created_by=user.id,request_key=str(idempotency_key),request_hash=request_hash,incident_version=incident.version,
                      jurisdiction=data.jurisdiction,provider=settings.provider,model=settings.chat_model,media_ids=[str(key) for key in data.media_ids])
    try:db.add(run);db.commit()
    except IntegrityError:
        db.rollback();existing=db.scalar(query)
        if existing:return replay(existing)
        raise HTTPException(409,'Assessment request could not be reserved')
    try:
        result=run_graph(request,db,observation,data.jurisdiction,incident.category)
        run.usage=result.get('usage',[])
        if result.get('draft'):
            run.result=result['draft'];run.status='awaiting_review'
        else:
            run.status='insufficient_evidence';run.result={'reason':result.get('evaluation',{}).get('reason','Insufficient evidence')}
        commit(db)
    except Exception as error:
        db.rollback();run=db.get(AssessmentRun,run.id)
        run.status='failed';run.error_code=getattr(error,'code','dependency_unavailable' if isinstance(error,(DependencyUnavailable,HTTPException)) else 'invalid_grounding' if isinstance(error,DraftError) else 'integration_failure')
        db.commit()
        raise HTTPException(503 if run.error_code=='dependency_unavailable' else 502,{'code':run.error_code,'run_id':run.id}) from None
    return run

@router.get('/incidents/{incident_id}/assessments',response_model=list[RunOut])
def runs(incident_id: str,limit: int=Query(50,ge=1,le=100),offset: int=Query(0,ge=0),db: Session=Depends(session),user: User=Depends(staff)):
    find(db,incident_id,user)
    return db.scalars(select(AssessmentRun).where(AssessmentRun.incident_id==incident_id).order_by(AssessmentRun.created_at.desc(),AssessmentRun.id).offset(offset).limit(limit)).all()

@router.post('/assessments/{run_id}/review',response_model=RunOut)
def review_assessment(run_id: str,data: Review,db: Session=Depends(session),user: User=Depends(staff)):
    run=db.get(AssessmentRun,run_id)
    if not run:raise HTTPException(404,'Assessment not found')
    if run.version!=data.version or run.status!='awaiting_review':raise HTTPException(409,'Assessment is not awaiting this review version')
    incident=find(db,run.incident_id,user)
    if data.decision=='approve':
        if incident.version!=run.incident_version:raise HTTPException(409,'Incident changed since assessment; request a new run')
        documents=verify_sources(db,run.result);selected_media(db,run.media_ids,incident.id,for_approval=True)
        for document in documents:document.version+=1
        if run.result.get('guidance_scope')!='context':
            incident.category=run.result['category']
        incident.assessment=run.result|{'mode':'live','requires_human_review':False,'trace_id':run.id,'provider':run.provider,'model':run.model,'approved_by':user.id}
    run.status='approved' if data.decision=='approve' else 'rejected'
    run.reviewer_id=user.id;run.review_note=data.reason;run.reviewed_at=now()
    db.add(AuditRecord(actor=user.id,action='assessment_'+run.status,target_id=run.id,details={'reason':data.reason}))
    commit(db);return run

def active_evidence(db,evidence_id,user):
    evidence=db.get(Evidence,evidence_id,populate_existing=True)
    if not evidence or evidence.deleted_at:raise HTTPException(404,'Evidence not found')
    find(db,evidence.incident_id,user)
    if not evidence.digest:raise HTTPException(409,'Legacy evidence must be validated first')
    return evidence

@router.post('/evidence/{evidence_id}/analyze',response_model=MediaOut,status_code=201)
def analyze_media(evidence_id: str,data: Consent,request: Request,response: Response,idempotency_key: UUID=Header(),db: Session=Depends(session),user: User=Depends(staff)):
    settings=live(request);evidence=active_evidence(db,evidence_id,user)
    query=select(MediaAnalysis).where(MediaAnalysis.created_by==user.id,MediaAnalysis.request_key==str(idempotency_key))
    digest=hashlib.sha256((evidence_id+evidence.digest).encode()).hexdigest()
    def replay(existing):
        if existing.request_hash!=digest:raise HTTPException(409,'Idempotency key was already used for different evidence')
        response.status_code=202 if existing.status=='running' else 200
        return existing
    existing=db.scalar(query)
    if existing:return replay(existing)
    kind='transcript' if evidence.media_type=='audio/wav' else 'vision'
    model=settings.speech_model if kind=='transcript' else settings.vision_model
    if not model or (kind=='transcript' and settings.provider!='groq'):raise HTTPException(503,'Selected provider/media model is not configured or supported')
    path=request.app.state.storage.path(evidence.storage_key)
    try:payload=path.read_bytes()
    except OSError:raise HTTPException(404,'Evidence bytes unavailable') from None
    if hashlib.sha256(payload).hexdigest()!=evidence.digest:raise HTTPException(409,'Stored evidence digest does not match; processing refused')
    analysis=MediaAnalysis(evidence_id=evidence.id,created_by=user.id,request_key=str(idempotency_key),request_hash=digest,provider=settings.provider,model=model,kind=kind,status='running',output={})
    try:db.add(analysis);db.commit()
    except IntegrityError:
        db.rollback();existing=db.scalar(query)
        if existing:return replay(existing)
        raise HTTPException(409,'Media analysis could not be reserved')
    try:
        provider=ProviderClient(settings,observer=recorder(request.app.state.sessions))
        result=provider.transcribe(canonical_wav(payload)) if kind=='transcript' else provider.inspect_image(payload,evidence.media_type)
        output=result.content if kind=='transcript' else VisionOutput.model_validate(result.content).model_dump()
        active_evidence(db,evidence_id,user).version+=1
        analysis.output=output;analysis.usage=result.usage;analysis.status='awaiting_review';commit(db)
    except Exception as error:
        db.rollback();analysis=db.get(MediaAnalysis,analysis.id)
        analysis.status='failed';analysis.error_code=getattr(error,'code','invalid_or_withdrawn_evidence' if isinstance(error,(ValidationError,HTTPException)) else 'integration_failure');db.commit()
        raise HTTPException(502,{'code':analysis.error_code,'analysis_id':analysis.id}) from None
    return analysis

@router.get('/evidence/{evidence_id}/analyses',response_model=list[MediaOut])
def media_analyses(evidence_id: str,limit: int=Query(50,ge=1,le=100),offset: int=Query(0,ge=0),db: Session=Depends(session),user: User=Depends(staff)):
    active_evidence(db,evidence_id,user)
    return db.scalars(select(MediaAnalysis).where(MediaAnalysis.evidence_id==evidence_id).order_by(MediaAnalysis.created_at.desc(),MediaAnalysis.id).offset(offset).limit(limit)).all()

@router.post('/media-analyses/{analysis_id}/review',response_model=MediaOut)
def review_media(analysis_id: str,data: Review,db: Session=Depends(session),user: User=Depends(staff)):
    analysis=db.get(MediaAnalysis,analysis_id)
    if not analysis:raise HTTPException(404,'Media analysis not found')
    evidence=active_evidence(db,analysis.evidence_id,user)
    if analysis.version!=data.version or analysis.status!='awaiting_review':raise HTTPException(409,'Media analysis changed or has already been reviewed')
    evidence.version+=1
    analysis.status='approved' if data.decision=='approve' else 'rejected';analysis.reviewer_id=user.id;analysis.review_note=data.reason
    db.add(AuditRecord(actor=user.id,action='media_'+analysis.status,target_id=analysis.id,details={'reason':data.reason}))
    commit(db);return analysis
