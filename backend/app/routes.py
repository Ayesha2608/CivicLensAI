from typing import Literal
from datetime import datetime,timedelta,timezone
from sqlalchemy import case
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select, func, or_
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm.exc import StaleDataError
from .models import Incident, LifecycleEvent
from .schemas import IncidentCreate, IncidentOut, IncidentDetailOut, IncidentPage, LocationVerification, Transition, Source, Status
from .auth import admin, current_user, staff
from .database import session
from .models import AuditRecord,User
from .operations_models import WorkOrder,WORK_SUPPORT_REQUESTED
from .operations_schemas import Category,utc

router = APIRouter()
TRANSITIONS = {'submitted':{'triaged','rejected'}, 'triaged':{'approved','assigned','rejected'}, 'approved':{'assigned','triaged','rejected'}, 'assigned':{'in_progress','triaged'}, 'in_progress':{'resolved','triaged'}, 'resolved':{'triaged'}, 'rejected':{'triaged'}}

def visible_incidents(user):
    if user.role=='admin':
        return ()
    owns=Incident.owner_id==user.id
    if user.role=='citizen':
        return (owns,)
    assigned=select(WorkOrder.id).where(
        WorkOrder.incident_id==Incident.id,WorkOrder.assignee_id==user.id,
    ).exists()
    return (or_(owns,assigned),)


def find(db, incident_id, user):
    incident=db.scalar(select(Incident).where(Incident.id==incident_id,*visible_incidents(user)))
    if incident is None:
        raise HTTPException(404,'Incident not found')
    return incident

def commit(db):
    try:
        db.commit()
    except StaleDataError:
        db.rollback()
        raise HTTPException(409,'Incident changed; reload before retrying')

@router.get('/health')
def health(request: Request,db: Session = Depends(session)):
    try:db.execute(select(1))
    except SQLAlchemyError:
        raise HTTPException(503,'Database unavailable') from None
    return {'status':'ok','ai_mode':request.app.state.ai_settings.mode}


@router.get('/workspace/briefing')
def workspace_briefing(view: Literal['open','overdue','completed']='open',
                       db: Session=Depends(session),user: User=Depends(current_user)):
    if user.role=='citizen':
        # Rank by the latest update so an older report with new activity appears first.
        latest_id=select(LifecycleEvent.id).where(LifecycleEvent.incident_id==Incident.id).order_by(
            LifecycleEvent.created_at.desc(),LifecycleEvent.id.desc()).limit(1).correlate(Incident).scalar_subquery()
        rows=db.execute(select(Incident.id,Incident.title,Incident.status,LifecycleEvent.reason,
            func.coalesce(LifecycleEvent.created_at,Incident.created_at).label('updated_at'))
            .outerjoin(LifecycleEvent,LifecycleEvent.id==latest_id).where(Incident.owner_id==user.id)
            .order_by(func.coalesce(LifecycleEvent.created_at,Incident.created_at).desc(),Incident.id).limit(3)).mappings().all()
        return {'role':'citizen','updates':[dict(row) for row in rows]}

    current=datetime.now(timezone.utc)
    active=WorkOrder.status.in_(['planned','in_progress'])
    filters={'open':active,'overdue':active & (WorkOrder.due_at<utc(current)),
             'completed':WorkOrder.status=='completed'}
    mine=WorkOrder.assignee_id==user.id
    counts=db.execute(select(*(func.count(case((condition,1))).label(name) for name,condition in filters.items()),
        func.count(case((active & (WorkOrder.due_at>=utc(current)) &
                         (WorkOrder.due_at<=utc(current+timedelta(hours=48))),1))).label('due_soon'))
        .where(mine)).mappings().one()
    orders=db.execute(select(WorkOrder.id,WorkOrder.incident_id,WorkOrder.title,WorkOrder.status,WorkOrder.due_at)
        .where(mine,filters[view]).order_by(WorkOrder.due_at.asc().nulls_last(),WorkOrder.created_at.desc()).limit(5)
        ).mappings().all()
    awaiting=db.scalar(select(func.count()).select_from(Incident).where(Incident.status=='submitted',*visible_incidents(user)))
    result={'role':'staff','counts':dict(counts),'awaiting_review':awaiting,'orders':[dict(row) for row in orders]}
    if user.role=='admin':
        result['support_requests']=db.scalar(select(func.count()).select_from(AuditRecord).where(
            AuditRecord.action==WORK_SUPPORT_REQUESTED,AuditRecord.details['acknowledged_by'].as_string().is_(None),
        ))
    return result

@router.post('/incidents', response_model=IncidentOut, status_code=201)
def create(data: IncidentCreate, db: Session = Depends(session), user: User=Depends(current_user)):
    if data.source=='inspection' and user.role=='citizen':
        raise HTTPException(403,'Staff access required for inspections')
    confidence='citizen_confirmed' if data.location_confirmed and data.source=='citizen' else 'unverified'
    incident = Incident(**data.model_dump(exclude={'location_confirmed'}),owner_id=user.id,location_confidence=confidence)
    incident.events.append(LifecycleEvent(status='submitted',reason='Submitted for human review',actor_id=user.id))
    db.add(incident)
    commit(db)
    return incident

@router.get('/incidents', response_model=IncidentPage)
def listing(source: Source | None = None, status: Status | None = None, category: Category | None=None, q: str | None=Query(None,min_length=1,max_length=160), priority: Literal['unassessed','low','medium','high'] | None=None, limit: int = Query(50,ge=1,le=100), offset: int = Query(0,ge=0), db: Session = Depends(session), user: User=Depends(current_user)):
    query = select(Incident).where(*visible_incidents(user))
    if source:
        query = query.where(Incident.source == source)
    if status:
        query = query.where(Incident.status == status)
    if category:
        query=query.where(Incident.category==category)
    if priority:
        raw=Incident.assessment['priority'].as_string()
        query=query.where(case((raw.in_(['low','medium','high']),raw),else_='unassessed')==priority)
    if q:
        query=query.where(or_(Incident.title.icontains(q,autoescape=True),Incident.description.icontains(q,autoescape=True)))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    return {'items':db.scalars(query.order_by(Incident.created_at.desc(),Incident.id).offset(offset).limit(limit)).all(),'total':total,'offset':offset,'limit':limit}

@router.get('/incidents/geojson')
def geojson(db: Session = Depends(session), user: User=Depends(staff)):
    rows = db.scalars(select(Incident).where(Incident.latitude.is_not(None),Incident.longitude.is_not(None),*visible_incidents(user))
                      .order_by(Incident.created_at.desc()).limit(1000)).all()
    return {'type':'FeatureCollection','features':[{'type':'Feature','geometry':{'type':'Point','coordinates':[i.longitude,i.latitude]},'properties':{'id':i.id,'title':i.title,'status':i.status}} for i in rows], 'limit':1000}

def work_statuses(db,incident_id):
    return set(db.scalars(select(WorkOrder.status).where(WorkOrder.incident_id==incident_id).distinct()))


def incident_detail(db,incident):
    statuses=work_statuses(db,incident.id) if incident.status in ('triaged','approved','assigned','in_progress') else set()
    ready='completed' in statuses and not statuses.intersection({'planned','in_progress'})
    return IncidentOut.model_validate(incident).model_dump()|{'work_ready_to_close':ready}


@router.get('/incidents/{incident_id}', response_model=IncidentDetailOut)
def detail(incident_id: str, db: Session = Depends(session), user: User=Depends(current_user)):
    return incident_detail(db,find(db,incident_id,user))

@router.patch('/incidents/{incident_id}/location',response_model=IncidentOut)
def verify_location(incident_id: str,data: LocationVerification,db: Session=Depends(session),user: User=Depends(admin)):
    incident=find(db,incident_id,user)
    if incident.version!=data.version:
        raise HTTPException(409,'Incident changed; reload before retrying')
    if incident.location_confidence!='unverified':
        raise HTTPException(409,'This incident already has a confirmed location')
    incident.latitude=data.latitude
    incident.longitude=data.longitude
    incident.location_confidence='staff_confirmed'
    incident.version+=1
    db.add(AuditRecord(actor=user.id,action='incident_location_verified',target_id=incident.id,
                       details={'reason':data.reason}))
    commit(db)
    return incident

@router.patch('/incidents/{incident_id}/lifecycle', response_model=IncidentDetailOut)
def transition(incident_id: str, data: Transition, db: Session = Depends(session), user: User=Depends(admin)):
    incident = find(db,incident_id,user)
    if incident.version != data.version:
        raise HTTPException(409,'Incident changed; reload before retrying')
    statuses=work_statuses(db,incident.id) if data.status in ('resolved','rejected') else set()
    completed_legacy_work=(data.status=='resolved' and incident.status in ('triaged','approved','assigned')
                           and 'completed' in statuses)
    if data.status not in TRANSITIONS[incident.status] and not completed_legacy_work:
        raise HTTPException(409,'Invalid lifecycle transition')
    if statuses.intersection({'planned','in_progress'}):
        raise HTTPException(409,'Complete or cancel open work orders before closing the incident')
    if data.status == 'assigned' and not data.assignee:
        raise HTTPException(422,'An assignee is required')
    events=incident.events  # Avoid an implicit flush outside the guarded commit.
    previous_assignee = incident.assignee
    incident.status = data.status
    if data.status == 'triaged':
        incident.assignee = None
    elif data.assignee:
        incident.assignee = data.assignee
    events.append(LifecycleEvent(status=data.status,reason=data.reason, previous_assignee=previous_assignee, assignee=incident.assignee,actor_id=user.id))
    commit(db)
    return incident_detail(db,incident)

def counts(db,user):
    return dict(db.execute(select(Incident.status,func.count()).where(*visible_incidents(user)).group_by(Incident.status)).all())

@router.get('/dashboard')
def dashboard(db: Session = Depends(session), user: User=Depends(staff)):
    statuses = counts(db,user)
    total = sum(statuses.values())
    return {'total':total,'open':total-statuses.get('resolved',0)-statuses.get('rejected',0),'awaiting_review':statuses.get('submitted',0),'resolved':statuses.get('resolved',0),'by_status':statuses,'by_source':dict(db.execute(select(Incident.source,func.count()).where(*visible_incidents(user)).group_by(Incident.source)).all())}

@router.get('/intelligence')
def intelligence(request: Request, db: Session = Depends(session), user: User=Depends(staff)):
    raise HTTPException(503,'Administrative AI is unavailable: real intelligence adapters have not been configured. Database totals are available at /api/dashboard.')
