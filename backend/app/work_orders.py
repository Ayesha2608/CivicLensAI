from datetime import datetime,timezone
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Query
from sqlalchemy import select,func
from sqlalchemy.orm import Session
from .auth import staff
from .database import session
from .models import User,Incident
from .operations_models import WorkOrder,WorkEvent
from .operations_schemas import WorkCreate,WorkUpdate,WorkOut,WorkPage,WorkStatus,utc
from .routes import find,commit

router=APIRouter(tags=['Maintenance work'])
NEXT={'planned':{'in_progress','cancelled'},'in_progress':{'completed','cancelled'},'completed':set(),'cancelled':set()}

def validate_assignee(db,user_id):
    assignee=db.get(User,user_id)
    if assignee is None or assignee.role not in ('staff','admin'):
        raise HTTPException(422,'Assignee must be a registered staff or administrator account')

@router.post('/incidents/{incident_id}/work-orders',response_model=WorkOut,status_code=201)
def create_order(incident_id: str,data: WorkCreate,db: Session=Depends(session),user: User=Depends(staff)):
    incident=find(db,incident_id,user)
    if incident.status not in ('triaged','approved','assigned','in_progress'):
        raise HTTPException(409,'Incident must be reviewed and open before planning maintenance')
    validate_assignee(db,str(data.assignee_id))
    # Participate in the incident CAS so concurrent closure cannot miss this order.
    incident.version+=1
    order=WorkOrder(incident_id=incident_id,title=data.title,instructions=data.instructions,assignee_id=str(data.assignee_id),
                    due_at=utc(data.due_at) if data.due_at else None,created_by=user.id)
    order.events.append(WorkEvent(actor_id=user.id,status='planned',note='Work order created',assignee_id=str(data.assignee_id)))
    db.add(order);commit(db)
    return order

@router.get('/work-orders',response_model=WorkPage)
def orders(incident_id: UUID | None=None,assignee_id: UUID | None=None,status: WorkStatus | None=None,overdue: bool=False,
           limit: int=Query(50,ge=1,le=100),offset: int=Query(0,ge=0),db: Session=Depends(session),user: User=Depends(staff)):
    query=select(WorkOrder)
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
    if order is None:
        raise HTTPException(404,'Work order not found')
    return order

@router.patch('/work-orders/{order_id}',response_model=WorkOut)
def update_order(order_id: str,data: WorkUpdate,db: Session=Depends(session),user: User=Depends(staff)):
    order=order_detail(order_id,db,user)
    if order.version!=data.version:
        raise HTTPException(409,'Work order changed; reload before retrying')
    reassignment=data.assignee_id is not None and str(data.assignee_id)!=order.assignee_id
    if data.status not in NEXT[order.status] and not (reassignment and data.status==order.status and order.status in ('planned','in_progress')):
        raise HTTPException(409,'Invalid work-order transition')
    events=order.events  # Load before mutation so lazy-load autoflush cannot bypass commit's conflict handler.
    previous=order.assignee_id
    if data.assignee_id:
        validate_assignee(db,str(data.assignee_id));order.assignee_id=str(data.assignee_id)
    order.status=data.status
    events.append(WorkEvent(actor_id=user.id,status=data.status,note=data.note,previous_assignee_id=previous,assignee_id=order.assignee_id))
    commit(db)
    return order
