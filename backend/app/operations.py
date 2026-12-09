from datetime import date,datetime,timedelta,timezone
from typing import Literal
import httpx
from fastapi import APIRouter,Depends,HTTPException,Query
from pydantic import AwareDatetime,Field
from sqlalchemy import select,func,delete
from sqlalchemy.orm import Session
from .auth import admin,current_user,staff,throttle
from .database import session
from .models import AuthSession,User,Incident,AuditRecord
from .operations_models import DuplicateReview,StaffAssignmentProfile
from .operations_schemas import Category,Classification,ReviewCreate,ReviewOut,NearbyPage,utc
from .schemas import IncidentOut,Status,Input
from .geography import PlaceMatch,geocoding_key,nearby,search_places
from .routes import find,commit
from .work_orders import lock_workload

router=APIRouter(tags=['Geography and operations'])


class PlaceSearch(Input):
    query:str=Field(min_length=3,max_length=160)


@router.get('/geography/search-settings')
def place_search_settings(user: User=Depends(current_user)):
    return {'enabled':bool(geocoding_key())}


@router.post('/geography/search',response_model=list[PlaceMatch])
def lookup_places(data:PlaceSearch,db:Session=Depends(session),user:User=Depends(current_user)):
    key=geocoding_key()
    if not key:raise HTTPException(503,'Address search is unavailable. Choose a city, drop a pin, or describe the location.')
    throttle(db,'place-search:'+user.id,6,60)
    throttle(db,'place-search:all',45,60)
    try:return search_places(data.query,key)
    except (httpx.HTTPError,ValueError,TypeError,AttributeError):
        raise HTTPException(503,'Address search could not finish. Try again or choose another location method.') from None

class AssignmentProfileInput(Input):
    specialties: set[Literal['roads','drainage','waste','lighting','other']]=Field(max_length=5)
    available: bool
    max_open_orders: int=Field(ge=0,le=100)

class StaffAccessRevocation(Input):
    reason: str=Field(min_length=3,max_length=1000)


@router.post('/administration/staff/{user_id}/revoke')
def revoke_staff_access(user_id: str,data: StaffAccessRevocation,db: Session=Depends(session),
                        actor: User=Depends(admin)):
    lock_workload(db,automatic=True)
    member=db.scalar(select(User).where(User.id==user_id,User.role=='staff').with_for_update())
    if member is None:
        raise HTTPException(404,'Staff account not found')
    member.role='citizen'
    profile=db.get(StaffAssignmentProfile,member.id)
    if profile is not None:
        profile.available=False
    db.execute(delete(AuthSession).where(AuthSession.user_id==member.id))
    db.add(AuditRecord(actor=actor.id,action='staff_access_revoked',target_id=member.id,
                       details={'reason':data.reason}))
    commit(db)
    return {'role':member.role}


def profile_data(profile):
    return {'specialties':profile.specialties,'available':profile.available,
            'max_open_orders':profile.max_open_orders} if profile else {
                'specialties':[],'available':False,'max_open_orders':0}


@router.get('/administration/assignment-profiles')
def assignment_profiles(limit: int=Query(20,ge=1,le=100),offset: int=Query(0,ge=0),
                        db: Session=Depends(session),user: User=Depends(admin)):
    eligible=User.role.in_(['staff','admin'])
    count=db.scalar(select(func.count()).select_from(User).where(eligible))
    profiles=db.execute(select(User,StaffAssignmentProfile).outerjoin(StaffAssignmentProfile)
                        .where(eligible).order_by(User.username,User.id).offset(offset).limit(limit))
    return {'items':[{'id':member.id,'username':member.username,'role':member.role,**profile_data(profile)}
                     for member,profile in profiles],'total':count}


@router.put('/administration/assignment-profiles/{user_id}')
def save_assignment_profile(user_id: str,data: AssignmentProfileInput,db: Session=Depends(session),
                            user: User=Depends(admin)):
    lock_workload(db,automatic=True)
    member=db.scalar(select(User).where(User.id==user_id,User.role.in_(['staff','admin'])).with_for_update())
    if member is None:
        raise HTTPException(404,'Staff or administrator account not found')
    profile=db.get(StaffAssignmentProfile,member.id)
    if profile is None:
        profile=StaffAssignmentProfile(user_id=member.id)
        db.add(profile)
    profile.specialties=sorted(data.specialties)
    profile.available=data.available
    profile.max_open_orders=data.max_open_orders
    result=profile_data(profile)
    db.add(AuditRecord(actor=user.id,action='assignment_profile_updated',target_id=member.id,details=result))
    commit(db)
    return result

@router.get('/staff')
def staff_directory(q: str=Query('',max_length=64),limit: int=Query(50,ge=1,le=100),offset: int=Query(0,ge=0),
                    db: Session=Depends(session),user: User=Depends(staff)):
    query=select(User).where(User.role.in_(['staff','admin']))
    if q:
        query=query.where(User.username.contains(q.lower(),autoescape=True))
    total=db.scalar(select(func.count()).select_from(query.subquery()))
    return {'items':[{'id':item.id,'username':item.username,'role':item.role} for item in
                     db.scalars(query.order_by(User.username,User.id).offset(offset).limit(limit))],
            'total':total,'limit':limit,'offset':offset}

@router.patch('/incidents/{incident_id}/classification',response_model=IncidentOut)
def classify(incident_id: str,data: Classification,db: Session=Depends(session),user: User=Depends(staff)):
    incident=find(db,incident_id,user)
    if incident.version!=data.version:
        raise HTTPException(409,'Incident changed; reload before retrying')
    previous=incident.category
    incident.category=data.category;incident.version+=1
    db.add(AuditRecord(actor=user.id,action='manual_classification',target_id=incident.id,details={'previous_category':previous,'category':data.category,'reason':data.reason}))
    commit(db)
    return incident

@router.get('/geography/nearby',response_model=NearbyPage)
def nearby_incidents(latitude: float=Query(ge=-90,le=90,allow_inf_nan=False),longitude: float=Query(ge=-180,le=180,allow_inf_nan=False),
                     radius_m: float=Query(500,ge=1,le=50000,allow_inf_nan=False),category: Category | None=None,status: Status | None=None,
                     limit: int=Query(50,ge=1,le=100),offset: int=Query(0,ge=0),db: Session=Depends(session),user: User=Depends(staff)):
    return nearby(db,latitude,longitude,radius_m,limit,offset,category,status)

@router.get('/incidents/{incident_id}/duplicate-candidates',response_model=NearbyPage)
def duplicate_candidates(incident_id: str,radius_m: float=Query(250,ge=1,le=5000,allow_inf_nan=False),days: int=Query(30,ge=1,le=365),
                         limit: int=Query(50,ge=1,le=100),offset: int=Query(0,ge=0),db: Session=Depends(session),user: User=Depends(staff)):
    incident=find(db,incident_id,user)
    return nearby(db,incident.latitude,incident.longitude,radius_m,limit,offset,
                  category=incident.category if incident.category!='unclassified' else None,
                  exclude=incident.id,since=utc(datetime.now(timezone.utc)-timedelta(days=days)),active_only=True)

@router.post('/incidents/{incident_id}/duplicate-reviews',response_model=ReviewOut,status_code=201)
def review_duplicate(incident_id: str,data: ReviewCreate,db: Session=Depends(session),user: User=Depends(staff)):
    find(db,incident_id,user)
    if incident_id==str(data.candidate_id):
        raise HTTPException(422,'An incident cannot duplicate itself')
    find(db,str(data.candidate_id),user)
    review=DuplicateReview(incident_id=incident_id,candidate_id=str(data.candidate_id),decision=data.decision,reason=data.reason,reviewer_id=user.id)
    db.add(review);commit(db)
    return review

@router.get('/incidents/{incident_id}/duplicate-reviews',response_model=list[ReviewOut])
def duplicate_reviews(incident_id: str,limit: int=Query(50,ge=1,le=100),offset: int=Query(0,ge=0),db: Session=Depends(session),user: User=Depends(staff)):
    find(db,incident_id,user)
    return db.scalars(select(DuplicateReview).where(DuplicateReview.incident_id==incident_id).order_by(DuplicateReview.created_at.desc(),DuplicateReview.id).offset(offset).limit(limit)).all()

@router.get('/analytics/summary')
def analytics(since: AwareDatetime | None=None,until: AwareDatetime | None=None,category: Category | None=None,status: Status | None=None,db: Session=Depends(session),user: User=Depends(staff)):
    # Default summaries include the current representable clock tick while keeping
    # explicitly supplied upper bounds exclusive.
    end=until or datetime.now(timezone.utc)+timedelta(microseconds=1)
    start=since or end-timedelta(days=30)
    if start>=end:
        raise HTTPException(422,'since must be earlier than until')
    if end-start>timedelta(days=366):
        raise HTTPException(422,'Analytics window cannot exceed 366 days')
    conditions=[Incident.created_at>=utc(start),Incident.created_at<utc(end)]
    if category:conditions.append(Incident.category==category)
    if status:conditions.append(Incident.status==status)
    from .models import LifecycleEvent
    from sqlalchemy import case, cast, Float
    priority = case(
        (Incident.assessment['priority'].as_string().in_(['low','medium','high']), Incident.assessment['priority'].as_string()),
        else_='unassessed',
    )
    severity = db.execute(select(Incident.category,priority,func.count()).where(*conditions)
                          .group_by(Incident.category,priority)).all()
    resolution_day = func.substr(LifecycleEvent.created_at,1,10)
    resolution_filters = [LifecycleEvent.status=='resolved',LifecycleEvent.created_at>=utc(start),
                          LifecycleEvent.created_at<utc(end)]
    if category:resolution_filters.append(Incident.category==category)
    if status:resolution_filters.append(Incident.status==status)
    first_resolution = (select(LifecycleEvent.incident_id.label('incident_id'),
                               func.min(LifecycleEvent.created_at).label('resolved_at'))
                        .where(LifecycleEvent.status=='resolved').group_by(LifecycleEvent.incident_id).subquery())
    resolved_filters = [first_resolution.c.resolved_at>=utc(start), first_resolution.c.resolved_at<utc(end)]
    if category:resolved_filters.append(Incident.category==category)
    if status:resolved_filters.append(Incident.status==status)
    if db.bind.dialect.name=='postgresql':
        from sqlalchemy import DateTime, extract
        duration = extract('epoch',cast(first_resolution.c.resolved_at,DateTime(timezone=True))-cast(Incident.created_at,DateTime(timezone=True)))/3600
    else:
        duration = (func.julianday(first_resolution.c.resolved_at)-func.julianday(Incident.created_at))*24
    average,sample = db.execute(select(func.avg(duration),func.count()).select_from(Incident)
        .join(first_resolution,first_resolution.c.incident_id==Incident.id).where(*resolved_filters,duration>=0)).one()
    latitude_cell=func.floor(Incident.latitude*100)/100.0
    longitude_cell=func.floor(Incident.longitude*100)/100.0
    cells=db.execute(select(latitude_cell,longitude_cell,func.count().label('volume')).where(*conditions,Incident.location_confidence.in_(['citizen_confirmed','staff_confirmed']))
        .group_by(latitude_cell,longitude_cell).having(func.count()>1)
        .order_by(func.count().desc(),latitude_cell,longitude_cell).limit(10)).all()
    def group(column):
        return dict(db.execute(select(column,func.count()).where(*conditions).group_by(column)).all())
    day=func.substr(Incident.created_at,1,10)
    daily=[{'date':date,'count':count} for date,count in db.execute(
        select(day,func.count()).where(*conditions).group_by(day).order_by(day))]
    weekly={};monthly={}
    for item in daily:
        day_value=date.fromisoformat(item['date'])
        week=(day_value-timedelta(days=day_value.weekday())).isoformat()
        month=day_value.strftime('%Y-%m')
        weekly[week]=weekly.get(week,0)+item['count']
        monthly[month]=monthly.get(month,0)+item['count']
    return {'weekly':weekly,'monthly':monthly,'since':utc(start),'until':utc(end),'window':'creation_time_start_inclusive_end_exclusive',
            'total':db.scalar(select(func.count()).select_from(Incident).where(*conditions)),
            'severity_by_category':[{'category':c,'priority':p,'count':n} for c,p,n in severity],
            'severity_daily':[{'date':d,'priority':p,'count':n} for d,p,n in db.execute(
                select(day,priority,func.count()).where(*conditions).group_by(day,priority).order_by(day,priority))],
            'priority_high':sum(n for c,p,n in severity if p=='high'),
            'resolution_daily':[{'date':d,'count':n} for d,n in db.execute(
                select(resolution_day,func.count()).join(Incident,Incident.id==LifecycleEvent.incident_id)
                .where(*resolution_filters).group_by(resolution_day).order_by(resolution_day))],
            'average_first_resolution_hours':round(float(average),2) if average is not None else None,
            'resolution_sample':sample,
            'recurring_coordinate_cells':[{'south':float(lat),'west':float(lon),'count':n} for lat,lon,n in cells],
            'by_source':group(Incident.source),'by_status':group(Incident.status),'by_category':group(Incident.category),
            'daily':daily}
