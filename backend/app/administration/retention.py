"""Bounded, explicit evidence retention with an exact versioned preview selection."""
from datetime import datetime,timedelta,timezone
from typing import Literal
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Query,Request
from pydantic import BaseModel,ConfigDict,Field
from sqlalchemy import select,func,or_
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError
from ..auth import admin
from ..database import session
from ..models import Evidence,User,AuditRecord,now

router=APIRouter(prefix='/administration/retention',tags=['Administration'])

def eligible(days):
    cutoff=(datetime.now(timezone.utc)-timedelta(days=days)).isoformat()
    return or_(Evidence.deleted_at.is_not(None),Evidence.created_at<cutoff)

@router.get('')
def preview(days:int=Query(365,ge=1,le=36500),db:Session=Depends(session),user:User=Depends(admin)):
    query=select(Evidence).where(eligible(days),Evidence.processing_status!='purged')
    total=db.scalar(select(func.count()).select_from(query.subquery()))
    items=db.scalars(query.order_by(Evidence.created_at,Evidence.id).limit(100)).all()
    return {'days':days,'total':total,'limit':100,'items':[{'id':item.id,'version':item.version,'filename':item.filename,
            'incident_id':item.incident_id,'created_at':item.created_at,'size':item.size,'withdrawn':bool(item.deleted_at)} for item in items]}

class Selection(BaseModel):
    model_config=ConfigDict(extra='forbid')
    id:UUID
    version:int=Field(ge=1)

class RetentionApply(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    days:int=Field(ge=1,le=36500)
    items:list[Selection]=Field(min_length=1,max_length=100)
    reason:str=Field(min_length=3,max_length=1000)
    confirm_permanent_deletion:Literal[True]

@router.post('')
def apply(data:RetentionApply,request:Request,db:Session=Depends(session),user:User=Depends(admin)):
    if len({entry.id for entry in data.items})!=len(data.items):raise HTTPException(422,'Duplicate evidence selections are not allowed')
    # Validate the entire selection before withdrawing access or deleting any bytes.
    selected=[]
    for entry in data.items:
        item=db.scalar(select(Evidence).where(Evidence.id==str(entry.id),eligible(data.days)))
        if not item or item.version!=entry.version or item.processing_status=='purged':
            raise HTTPException(409,'Evidence changed or is no longer eligible; preview again')
        selected.append(item)
    for item in selected:
        item.deleted_at=item.deleted_at or now();item.version+=1
        db.add(AuditRecord(actor=user.id,action='retention_withdrawn',target_id=item.id,details={'retention_days':data.days,'reason':data.reason}))
    try:db.commit()
    except StaleDataError:
        db.rollback();raise HTTPException(409,'Evidence changed; preview again') from None
    purged=0;failed_ids=[]
    for item in selected:
        try:request.app.state.storage.delete(item.storage_key)
        except (OSError,ValueError):failed_ids.append(item.id);continue
        item.processing_status='purged'
        db.add(AuditRecord(actor=user.id,action='evidence_bytes_purged',target_id=item.id,details={'reason':data.reason}))
        try:db.commit();purged+=1
        except StaleDataError:db.rollback();failed_ids.append(item.id)
    return {'selected':len(selected),'purged':purged,'failed_ids':failed_ids,'access_revoked':True}
