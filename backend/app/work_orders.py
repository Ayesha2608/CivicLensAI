from datetime import datetime,timezone
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Query
from sqlalchemy import select,func,or_,text
from sqlalchemy.orm import Session
from .auth import admin,staff
from .database import session
from .models import AuditRecord,LifecycleEvent,User,uid
from .operations_models import StaffAssignmentProfile,WorkOrder,WorkEvent,WORK_SUPPORT_REQUESTED
from .operations_schemas import WorkCreate,WorkUpdate,WorkOut,WorkPage,WorkProgress,WorkStatus,WorkSupport,utc
from .routes import find,commit

router=APIRouter(tags=['Maintenance work'])
NEXT={'planned':{'in_progress','cancelled'},'in_progress':{'completed','cancelled'},'completed':set(),'cancelled':set()}
OPEN_WORK=('planned','in_progress')

def lock_workload(db,*,automatic=False):
    # Serialize workload changes in PostgreSQL. SQLite serializes writes itself,
    # but automatic assignment needs to acquire its write lock before counting.
    if db.get_bind().dialect.name=='postgresql':
        db.execute(text('SELECT pg_advisory_xact_lock(7142027)'))
    elif automatic:
        db.execute(text('UPDATE staff_assignment_profiles SET available = available WHERE 1 = 0'))

def validate_assignee(db,user_id):
    assignee=db.get(User,user_id)
    if assignee is None or assignee.role not in ('staff','admin'):
        raise HTTPException(422,'Assignee must be a registered staff or administrator account')
    return assignee

def select_assignment(db, category):
    if category=='unclassified':
        return None,'Automatic assignment pending: the work specialty is unclassified.'
    candidates=[(profile,username) for profile,username in db.execute(
        select(StaffAssignmentProfile,User.username).join(User)
        .where(StaffAssignmentProfile.available,StaffAssignmentProfile.max_open_orders>0,
               User.role.in_(['staff','admin']))
    ) if category in profile.specialties]
    if not candidates:
        return None,f'Automatic assignment pending: no available staff member has the {category} specialty.'
    candidate_ids=[profile.user_id for profile,_ in candidates]
    loads=dict(db.execute(select(WorkOrder.assignee_id,func.count()).where(
        WorkOrder.assignee_id.in_(candidate_ids),WorkOrder.status.in_(OPEN_WORK)
    ).group_by(WorkOrder.assignee_id)).all())
    last_assigned=dict(db.execute(select(WorkEvent.assignee_id,func.max(WorkEvent.created_at)).where(
        WorkEvent.assignee_id.in_(candidate_ids),
        or_(WorkEvent.previous_assignee_id.is_(None),WorkEvent.previous_assignee_id!=WorkEvent.assignee_id)
    ).group_by(WorkEvent.assignee_id)).all())
    eligible=[(loads.get(profile.user_id,0),last_assigned.get(profile.user_id) or '',username,profile.user_id,
               profile.max_open_orders) for profile,username in candidates
              if loads.get(profile.user_id,0)<profile.max_open_orders]
    if not eligible:
        return None,f'Automatic assignment pending: available {category} staff are at capacity.'
    load,_,username,assignee_id,capacity=min(eligible)
    return assignee_id,f'Automatically assigned to {username} for {category}: {load} of {capacity} open orders before assignment.'


def follow_work_order(incident,assignee,work_status,actor_id):
    current=incident.status
    if assignee is None or current not in ('triaged','approved','assigned','in_progress'):
        return
    if work_status=='planned' and current in ('triaged','approved'):
        status,reason='assigned','A maintenance work order was assigned.'
    elif work_status in ('in_progress','completed') and current!='in_progress':
        status,reason='in_progress','Maintenance work moved into progress.'
    else:
        return
    events=incident.events
    previous_assignee=incident.assignee
    incident.status=status
    incident.assignee=previous_assignee or assignee.username
    events.append(LifecycleEvent(status=status,reason=reason,previous_assignee=previous_assignee,
                                 assignee=incident.assignee,actor_id=actor_id))


def build_order(db,incident,data,user,note):
    if data.assignee_id:
        assignee_id=str(data.assignee_id)
        assignee=validate_assignee(db,assignee_id)
        decision='Manually assigned.'
    else:
        assignee_id,decision=select_assignment(db,data.assignment_category or incident.category)
        assignee=db.get(User,assignee_id) if assignee_id else None
    follow_work_order(incident,assignee,'planned',user.id)
    incident.version+=1
    order=WorkOrder(id=uid(),incident_id=incident.id,title=data.title,instructions=data.instructions,
                    assignee_id=assignee_id,due_at=utc(data.due_at) if data.due_at else None,created_by=user.id)
    order.events.append(WorkEvent(actor_id=user.id,status='planned',note=f'{note}. {decision}',assignee_id=assignee_id))
    db.add(order)
    return order

@router.post('/incidents/{incident_id}/work-orders',response_model=WorkOut,status_code=201)
def create_order(incident_id: str,data: WorkCreate,db: Session=Depends(session),user: User=Depends(admin)):
    lock_workload(db,automatic=data.assignee_id is None)
    incident=find(db,incident_id,user)
    if incident.status not in ('triaged','approved','assigned','in_progress'):
        raise HTTPException(409,'Incident must be reviewed and open before planning maintenance')
    order=build_order(db,incident,data,user,'Work order created')
    commit(db)
    return order

@router.get('/work-orders',response_model=WorkPage)
def orders(incident_id: UUID | None=None,assignee_id: UUID | None=None,status: WorkStatus | None=None,overdue: bool=False,
           limit: int=Query(50,ge=1,le=100),offset: int=Query(0,ge=0),db: Session=Depends(session),user: User=Depends(staff)):
    query=select(WorkOrder)
    if user.role=='staff':
        query=query.where(WorkOrder.assignee_id==user.id)
    if incident_id:
        query=query.where(WorkOrder.incident_id==str(incident_id))
    if assignee_id:
        query=query.where(WorkOrder.assignee_id==str(assignee_id))
    if status:
        query=query.where(WorkOrder.status==status)
    if overdue:
        query=query.where(WorkOrder.status.in_(['planned','in_progress']),WorkOrder.due_at<utc(datetime.now(timezone.utc)))
    total=db.scalar(select(func.count()).select_from(query.subquery()))
    return {'items':db.scalars(query.order_by(WorkOrder.created_at.desc(),WorkOrder.id).offset(offset).limit(limit)).all(),'total':total,'limit':limit,'offset':offset}

@router.get('/work-orders/{order_id}',response_model=WorkOut)
def order_detail(order_id: str,db: Session=Depends(session),user: User=Depends(staff)):
    order=db.get(WorkOrder,order_id)
    if order is None or (user.role=='staff' and order.assignee_id!=user.id):
        raise HTTPException(404,'Work order not found')
    return order

@router.patch('/work-orders/{order_id}',response_model=WorkOut)
def update_order(order_id: str,data: WorkUpdate,db: Session=Depends(session),user: User=Depends(staff)):
    lock_workload(db)
    order=order_detail(order_id,db,user)
    if order.version!=data.version:
        raise HTTPException(409,'Work order changed; reload before retrying')
    if user.role=='staff' and (data.assignee_id is not None or data.status=='cancelled'):
        raise HTTPException(403,'Only administrators can reassign or cancel work orders')
    reassignment=data.assignee_id is not None and str(data.assignee_id)!=order.assignee_id
    if data.status not in NEXT[order.status] and not (reassignment and data.status==order.status and order.status in ('planned','in_progress')):
        raise HTTPException(409,'Invalid work-order transition')
    if data.status=='in_progress' and not (data.assignee_id or order.assignee_id):
        raise HTTPException(409,'Assign a staff member before starting this work order')
    events=order.events  # Load before mutation so lazy-load autoflush cannot bypass commit's conflict handler.
    previous=order.assignee_id
    assignee=validate_assignee(db,str(data.assignee_id)) if data.assignee_id else order.assignee
    incident=find(db,order.incident_id,user)
    follow_work_order(incident,assignee,data.status,user.id)
    # Compete with closure and other incident changes through the same version.
    incident.version+=1
    if data.assignee_id:
        order.assignee=assignee
        order.assignee_id=str(data.assignee_id)
    order.status=data.status
    events.append(WorkEvent(actor_id=user.id,status=data.status,note=data.note,previous_assignee_id=previous,assignee_id=order.assignee_id))
    commit(db)
    return order


def active_order_for_note(db,order_id,user,version):
    lock_workload(db,automatic=True)
    order=order_detail(order_id,db,user)
    if order.version!=version:
        raise HTTPException(409,'Work order changed; reload before retrying')
    if order.status not in OPEN_WORK:
        raise HTTPException(409,'Progress and support requests require an open work order')
    return order


def append_note(order,user,note):
    order.events.append(WorkEvent(actor_id=user.id,status=order.status,note=note,assignee_id=order.assignee_id))
    order.version+=1


@router.post('/work-orders/{order_id}/progress',response_model=WorkOut,status_code=201)
def record_progress(order_id:str,data:WorkProgress,db:Session=Depends(session),user:User=Depends(staff)):
    order=active_order_for_note(db,order_id,user,data.version)
    append_note(order,user,f'Work completed: {data.completed}\nWork remaining: {data.remaining}')
    commit(db)
    return order


@router.post('/work-orders/{order_id}/support',response_model=WorkOut,status_code=201)
def request_support(order_id:str,data:WorkSupport,db:Session=Depends(session),user:User=Depends(staff)):
    order=active_order_for_note(db,order_id,user,data.version)
    if order.assignee_id!=user.id:
        raise HTTPException(403,'Only the assigned staff member can request support for this work order')
    title='Additional staff requested' if data.kind=='staffing' else 'Support requested'
    append_note(order,user,f'{title}: {data.note}')
    db.add(AuditRecord(actor=user.id,action=WORK_SUPPORT_REQUESTED,target_id=order.id,
                       details={'kind':data.kind,'note':data.note}))
    commit(db)
    return order


@router.get('/administration/work-support')
def support_requests(limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0),
                     db:Session=Depends(session),user:User=Depends(admin)):
    query=select(AuditRecord,WorkOrder,User.username).join(
        WorkOrder,WorkOrder.id==AuditRecord.target_id,
    ).join(User,User.id==AuditRecord.actor).where(AuditRecord.action==WORK_SUPPORT_REQUESTED)
    total=db.scalar(select(func.count()).select_from(query.subquery()))
    rows=db.execute(query.order_by(
        AuditRecord.details['acknowledged_by'].as_string().is_not(None),
        AuditRecord.created_at.desc(),AuditRecord.id.desc(),
    ).offset(offset).limit(limit)).all()
    return {'items':[{'id':entry.id,'order_id':order.id,'incident_id':order.incident_id,
                      'title':order.title,'requested_by':username,'kind':entry.details['kind'],
                      'note':entry.details['note'],'created_at':entry.created_at,
                      'acknowledged_at':entry.details.get('acknowledged_at')}
                     for entry,order,username in rows],'total':total}


@router.post('/administration/work-support/{request_id}/acknowledge')
def acknowledge_support(request_id:str,db:Session=Depends(session),user:User=Depends(admin)):
    lock_workload(db,automatic=True)
    entry=db.get(AuditRecord,request_id)
    if entry is None or entry.action!=WORK_SUPPORT_REQUESTED:
        raise HTTPException(404,'Work support request not found')
    if not entry.details.get('acknowledged_at'):
        entry.details={**entry.details,'acknowledged_by':user.id,
                       'acknowledged_at':utc(datetime.now(timezone.utc))}
        commit(db)
    return {'acknowledged_at':entry.details['acknowledged_at']}
