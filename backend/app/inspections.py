import hashlib
import json
from uuid import UUID
from fastapi import APIRouter,Depends,Header,HTTPException,Query
from sqlalchemy import select,func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .auth import staff
from .database import session
from .models import User,Incident,LifecycleEvent,AuditRecord
from .operations_models import Inspection,InspectionBatch
from .operations_schemas import BatchCreate,BatchOut,InspectionOut,InspectionPage,utc
from .routes import find

router=APIRouter(prefix='/inspections',tags=['Inspections'])

@router.post('/batches',response_model=BatchOut,status_code=201)
def create_batch(data: BatchCreate,idempotency_key: UUID=Header(),db: Session=Depends(session),user: User=Depends(staff)):
    digest=hashlib.sha256(json.dumps(data.model_dump(mode='json'),sort_keys=True).encode()).hexdigest()
    query=select(InspectionBatch).where(InspectionBatch.created_by==user.id,InspectionBatch.idempotency_key==str(idempotency_key))
    def replay(existing):
        if existing.request_digest!=digest:
            raise HTTPException(409,'Idempotency key was already used with different observations')
        return existing
    existing=db.scalar(query)
    if existing:
        return replay(existing)
    batch=InspectionBatch(created_by=user.id,idempotency_key=str(idempotency_key),request_digest=digest)
    db.add(batch)
    try:
        for position,entry in enumerate(data.items):
            incident_id=str(entry.incident_id) if entry.incident_id else None
            if incident_id:
                find(db,incident_id,user)
            if entry.create_incident:
                incident=Incident(title=entry.title,description=entry.findings,source='inspection',owner_id=user.id,
                                  latitude=entry.latitude,longitude=entry.longitude,category=entry.category)
                incident.events.append(LifecycleEvent(status='submitted',reason='Created from staff inspection; classification supplied by inspector',actor_id=user.id))
                db.add(incident);db.flush();incident_id=incident.id
            batch.items.append(Inspection(position=position,incident_id=incident_id,inspector_id=user.id,title=entry.title,
                                          findings=entry.findings,latitude=entry.latitude,longitude=entry.longitude,
                                          observed_at=utc(entry.observed_at),condition=entry.condition,category=entry.category))
        db.flush()
        db.add(AuditRecord(actor=user.id,action='inspection_batch_created',target_id=batch.id,details={'observation_count':len(data.items)}))
        db.commit()
    except IntegrityError:
        db.rollback()
        existing=db.scalar(query)
        if existing:
            return replay(existing)
        raise HTTPException(409,'Batch could not be committed; retry with the same idempotency key')
    except Exception:
        db.rollback();raise
    return batch

@router.get('',response_model=InspectionPage)
def inspections(incident_id: UUID | None=None,limit: int=Query(50,ge=1,le=100),offset: int=Query(0,ge=0),db: Session=Depends(session),user: User=Depends(staff)):
    query=select(Inspection)
    if user.role=='staff':
        query=query.where(Inspection.inspector_id==user.id)
    if incident_id:
        query=query.where(Inspection.incident_id==str(incident_id))
    total=db.scalar(select(func.count()).select_from(query.subquery()))
    return {'items':db.scalars(query.order_by(Inspection.observed_at.desc(),Inspection.id).offset(offset).limit(limit)).all(),'total':total,'offset':offset,'limit':limit}

@router.get('/{inspection_id}',response_model=InspectionOut)
def inspection(inspection_id: str,db: Session=Depends(session),user: User=Depends(staff)):
    record=db.get(Inspection,inspection_id)
    if record is None or (user.role=='staff' and record.inspector_id!=user.id):
        raise HTTPException(404,'Inspection not found')
    return record
