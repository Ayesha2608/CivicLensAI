import hashlib
import importlib.util
import json
import logging
from datetime import datetime,timedelta,timezone
from uuid import UUID
from fastapi import APIRouter,Depends,Header,HTTPException,Query,Request,Response
from pydantic import AwareDatetime,BaseModel,ConfigDict,Field,model_validator
from sqlalchemy import select,func,text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError
from ..auth import staff,admin
from ..database import session
from ..models import User,AuditRecord,now
from ..routes import commit
from ..ai.schemas import Consent,Review
from ..ai.models import AssessmentRun,MediaAnalysis
from ..ai.providers import ProviderClient,ProviderError
from ..ai.knowledge import DependencyUnavailable
from .models import AdministrativeReport,AITrace
from .intelligence import InvalidCrewReport,make_snapshot,run_crew,validate_report
from .observability import recorder,export_trace

router=APIRouter(prefix='/administration',tags=['Administration'])


def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


class ReportRequest(Consent):
    since: AwareDatetime
    until: AwareDatetime

    @model_validator(mode='after')
    def window(self):
        if not timedelta(0)<self.until-self.since<=timedelta(days=366):
            raise ValueError('Report window must be positive and at most 366 days')
        return self


class ReportOut(BaseModel):
    model_config=ConfigDict(from_attributes=True)
    id: str
    status: str
    snapshot: dict
    snapshot_hash: str
    provider: str
    model: str
    result: dict | None
    error_code: str | None
    created_at: str
    reviewer_id: str | None
    review_note: str | None
    reviewed_at: str | None
    version: int


@router.post('/reports',response_model=ReportOut,status_code=201)
def create_report(data: ReportRequest,request: Request,response: Response,idempotency_key: UUID=Header(),db: Session=Depends(session),user: User=Depends(staff)):
    start=data.since.astimezone(timezone.utc).isoformat();end=data.until.astimezone(timezone.utc).isoformat()
    request_hash=digest({'since':start,'until':end})
    query=select(AdministrativeReport).where(AdministrativeReport.created_by==user.id,AdministrativeReport.request_key==str(idempotency_key))
    def replay(existing):
        if existing.request_hash!=request_hash:raise HTTPException(409,'Idempotency key belongs to another request')
        response.status_code=202 if existing.status=='running' else 200
        return existing
    existing=db.scalar(query)
    if existing:return replay(existing)
    snapshot=make_snapshot(db,start,end)
    has_data=any(snapshot['metrics'].values())
    settings=request.app.state.ai_settings.for_planning()
    if has_data and settings.mode!='live':raise HTTPException(503,'Configure real AI before generating administrative reports')
    report=AdministrativeReport(created_by=user.id,request_key=str(idempotency_key),request_hash=request_hash,
                                snapshot=snapshot,snapshot_hash=digest(snapshot),provider=settings.provider,model=settings.chat_model,
                                status='running' if has_data else 'insufficient_data')
    try:
        db.add(report);db.commit()
    except IntegrityError:
        db.rollback();existing=db.scalar(query)
        if existing:return replay(existing)
        raise HTTPException(409,'Concurrent report request') from None
    if not has_data:return report
    try:
        provider=ProviderClient(settings,observer=recorder(request.app.state.sessions))
        report.result=validate_report(run_crew(snapshot,provider),snapshot)
        report.status='awaiting_review'
    except Exception as error:
        report.status='failed'
        status_code=502
        headers=None
        detail={}
        if isinstance(error,DependencyUnavailable):
            report.error_code='dependency_unavailable'
            status_code=503
        elif isinstance(error,ProviderError):
            report.error_code=error.code
            if error.code=='rate_limited':
                status_code=429
                if error.retry_after is not None:
                    detail['retry_after_seconds']=error.retry_after
                    headers={'Retry-After':str(error.retry_after)}
        elif isinstance(error,InvalidCrewReport):
            report.error_code=error.code
        else:
            report.error_code='invalid_or_failed_report'
        logging.getLogger(__name__).warning('Administrative report %s failed (%s; %s)',report.id,report.error_code,type(error).__name__)
        commit(db)
        raise HTTPException(status_code,detail|{'report_id':report.id,'code':report.error_code},headers=headers) from None
    commit(db)
    return report


@router.get('/reports',response_model=list[ReportOut])
def reports(limit: int=Query(50,ge=1,le=100),offset: int=Query(0,ge=0),db: Session=Depends(session),user: User=Depends(staff)):
    return db.scalars(select(AdministrativeReport).order_by(AdministrativeReport.created_at.desc(),AdministrativeReport.id).offset(offset).limit(limit)).all()


@router.get('/reports/{report_id}',response_model=ReportOut)
def get_report(report_id: str,db: Session=Depends(session),user: User=Depends(staff)):
    report=db.get(AdministrativeReport,report_id)
    if report is None:raise HTTPException(404,'Report not found')
    return report


@router.post('/reports/{report_id}/review',response_model=ReportOut)
def review_report(report_id: str,data: Review,db: Session=Depends(session),user: User=Depends(staff)):
    report=get_report(report_id,db,user)
    if report.status!='awaiting_review' or report.version!=data.version:raise HTTPException(409,'Report is no longer awaiting this review')
    if digest(report.snapshot)!=report.snapshot_hash:raise HTTPException(409,'Snapshot integrity check failed')
    if data.decision=='approve':validate_report(report.result,report.snapshot)
    report.status='approved' if data.decision=='approve' else 'rejected'
    report.reviewer_id=user.id;report.review_note=data.reason;report.reviewed_at=now()
    db.add(AuditRecord(actor=user.id,action='administrative_report_review',target_id=report.id,details={'decision':data.decision,'snapshot_hash':report.snapshot_hash}))
    commit(db)
    return report


@router.get('/evaluation')
def evaluation(db: Session=Depends(session),user: User=Depends(staff)):
    def counts(model):return dict(db.execute(select(model.status,func.count()).group_by(model.status)).all())
    assessments=counts(AssessmentRun);reviewed=assessments.get('approved',0)+assessments.get('rejected',0)
    return {'assessments':assessments,'media':counts(MediaAnalysis),'reports':counts(AdministrativeReport),
            'assessment_approval_fraction':assessments.get('approved',0)/reviewed if reviewed else None,
            'reviewed_assessment_count':reviewed,'accuracy':None,
            'limitation':'Review outcomes are not measured model accuracy; no labeled evaluation dataset is configured.'}


class RecoveryRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    apply: bool=False
    reason: str=Field(min_length=3,max_length=1000)


@router.post('/recover-stale')
def recover_stale(data: RecoveryRequest,db: Session=Depends(session),user: User=Depends(admin)):
    from ..ai.assistant import AssistantRun
    cutoff=(datetime.now(timezone.utc)-timedelta(minutes=15)).isoformat()
    eligible=0;recovered=0;conflicts=0
    for model in (AdministrativeReport,AssessmentRun,MediaAnalysis,AssistantRun):
        # Bounded per invocation. Dry-run is the default; this never retries provider calls.
        ids=db.scalars(select(model.id).where(model.status=='running',model.created_at<cutoff).limit(100)).all()
        eligible+=len(ids)
        if not data.apply:continue
        for identifier in ids:
            item=db.get(model,identifier,populate_existing=True)
            if item.status!='running':continue
            item.status='failed';item.error_code='interrupted_or_expired'
            db.add(AuditRecord(actor=user.id,action='stale_generation_recovered',target_id=identifier,details={'kind':model.__tablename__,'reason':data.reason}))
            try:db.commit();recovered+=1
            except StaleDataError:db.rollback();conflicts+=1
    return {'eligible':eligible,'recovered':recovered,'conflicts':conflicts,'dry_run':not data.apply,'minimum_age_minutes':15,'per_kind_limit':100}


@router.get('/readiness')
def readiness(request: Request,db: Session=Depends(session),user: User=Depends(admin)):
    return {'database':db.bind.dialect.name,'database_reachable':db.scalar(text('SELECT 1'))==1,
            'schema_version':db.scalar(text('SELECT MAX(version) FROM schema_migrations')),
            'missing_optional_packages':[name for name in ('crewai','langsmith','chromadb','langgraph','langchain_core') if importlib.util.find_spec(name) is None],
            'ai_mode':request.app.state.ai_settings.mode,'live_provider_verified':False,
            'acceptance':'Readiness is configuration inspection, not deployment or live integration acceptance.'}


@router.get('/traces')
def traces(limit: int=Query(50,ge=1,le=100),offset: int=Query(0,ge=0),db: Session=Depends(session),user: User=Depends(admin)):
    return [{'id':item.id,'metadata':item.metadata_values,'created_at':item.created_at,'exported_at':item.exported_at,'export_error':item.export_error}
            for item in db.scalars(select(AITrace).order_by(AITrace.created_at.desc(),AITrace.id).offset(offset).limit(limit))]


@router.post('/traces/{trace_id}/export')
def export(trace_id: str,data: Consent,db: Session=Depends(session),user: User=Depends(admin)):
    trace=db.get(AITrace,trace_id)
    if trace is None:raise HTTPException(404,'Trace not found')
    if trace.exported_at:return {'id':trace.id,'exported_at':trace.exported_at}
    try:export_trace(trace)
    except Exception:
        trace.export_error='export_failed';commit(db)
        raise HTTPException(503,'Metadata export unavailable; business records are unchanged') from None
    trace.exported_at=now();trace.export_error=None
    db.add(AuditRecord(actor=user.id,action='trace_metadata_export',target_id=trace.id,details={}))
    commit(db)
    return {'id':trace.id,'exported_at':trace.exported_at}
