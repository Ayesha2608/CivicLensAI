import hashlib
import re
from pathlib import Path
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .auth import current_user, admin
from .database import session
from .models import Evidence, User, AuditRecord, now
from .schemas import EvidenceOut
from .routes import find,commit
from .media import validate_media, MAX_BYTES

router=APIRouter(tags=['Evidence'])

@router.post('/incidents/{incident_id}/evidence',response_model=EvidenceOut,status_code=201)
def upload(incident_id: str, request: Request, file: UploadFile, db: Session=Depends(session), user: User=Depends(current_user)):
    find(db,incident_id,user)
    try:
        payload=file.file.read(MAX_BYTES+1)
    finally:
        file.file.close()
    media_type=validate_media(payload,file.content_type or '')
    digest=hashlib.sha256(payload).hexdigest()
    query=select(Evidence).where(Evidence.incident_id==incident_id,Evidence.digest==digest)
    existing=db.scalar(query)
    if existing:
        if existing.deleted_at:
            raise HTTPException(409,'This evidence was withdrawn; identical content cannot be re-uploaded')
        return existing
    key=str(uuid4()); storage=request.app.state.storage
    filename=Path((file.filename or 'evidence').replace('\\','/')).name
    filename=re.sub(r'[\x00-\x1f\x7f]','_',filename)[:255] or 'evidence'
    item=Evidence(incident_id=incident_id,filename=filename,media_type=media_type,size=len(payload),storage_key=key,digest=digest)
    storage.put(key,payload)
    try:
        db.add(item)
        db.flush()
        db.add(AuditRecord(actor=user.id,action='evidence_uploaded',target_id=item.id,details={'incident_id':incident_id}))
        commit(db)
    except IntegrityError:
        db.rollback(); storage.delete(key)
        existing=db.scalar(query)
        if existing and not existing.deleted_at:
            return existing
        raise HTTPException(409,'Evidence changed; reload before retrying')
    except Exception:
        db.rollback(); storage.delete(key); raise
    return item

@router.get('/evidence/{evidence_id}/download')
def download(evidence_id: str,request: Request,db: Session=Depends(session),user: User=Depends(current_user)):
    item=db.get(Evidence,evidence_id)
    if item is None or item.deleted_at:
        raise HTTPException(404,'Evidence not found')
    find(db,item.incident_id,user)
    # Old uploads have not passed content decoding; don't silently trust them.
    if item.digest is None:
        raise HTTPException(409,'Legacy evidence must be validated before download')
    path=request.app.state.storage.path(item.storage_key)
    if not path.is_file():
        raise HTTPException(404,'Evidence bytes unavailable')
    return FileResponse(path,media_type=item.media_type,filename=item.filename,headers={'X-Content-Type-Options':'nosniff','Cache-Control':'no-store'})

@router.delete('/evidence/{evidence_id}')
def withdraw(evidence_id: str,request: Request,db: Session=Depends(session),user: User=Depends(admin)):
    item=db.get(Evidence,evidence_id)
    if item is None:
        raise HTTPException(404,'Evidence not found')
    if not item.deleted_at:
        item.deleted_at=now()
        db.add(AuditRecord(actor=user.id,action='evidence_withdrawn',target_id=item.id,details={}))
        commit(db)
    try:
        request.app.state.storage.delete(item.storage_key)
    except OSError:
        raise HTTPException(503,'Evidence access revoked; byte purge pending. Retry deletion or run retention cleanup.')
    return {'id':item.id,'status':'withdrawn','bytes_purged':True}
