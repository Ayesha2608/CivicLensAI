"""Local identities with scrypt hashes and revocable, hashed bearer sessions."""
import hashlib
import hmac
import secrets
import time
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, update, delete, case
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .database import session
from .models import User, AuthSession, RateBucket, StaffInvitation, AuditRecord

router=APIRouter(prefix='/auth',tags=['Authentication'])
bearer=HTTPBearer(auto_error=False)
SESSION_SECONDS=8*60*60
INVITATION_SECONDS=24*60*60

class UsernameInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    username: str=Field(min_length=3,max_length=64,pattern=r'^[a-zA-Z0-9_.-]+$')

    @field_validator('username')
    @classmethod
    def normalize(cls,value):
        return value.lower()

class Credentials(UsernameInput):
    password: str=Field(min_length=12,max_length=128)

class InvitationAcceptance(BaseModel):
    model_config=ConfigDict(extra='forbid')
    token: str=Field(min_length=43,max_length=43,pattern=r'^[A-Za-z0-9_-]+$')
    password: str=Field(min_length=12,max_length=128)

class UserOut(BaseModel):
    model_config=ConfigDict(from_attributes=True)
    id: str
    username: str
    role: str
    created_at: str

class TokenOut(BaseModel):
    access_token: str
    token_type: str='bearer'
    expires_in: int=SESSION_SECONDS

def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()

def hash_password(password: str) -> str:
    salt=secrets.token_bytes(16)
    derived=hashlib.scrypt(password.encode(),salt=salt,n=16384,r=8,p=5,dklen=32,maxmem=64*1024*1024)
    return f'scrypt:16384:8:5:{salt.hex()}:{derived.hex()}'

def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm,n,r,p,salt,expected=encoded.split(':')
        if (algorithm,n,r,p)!=('scrypt','16384','8','5'):
            return False
        actual=hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=5,dklen=32,maxmem=64*1024*1024)
        return hmac.compare_digest(actual,bytes.fromhex(expected))
    except (ValueError,TypeError):
        return False

def throttle(db: Session, key: str, limit: int, seconds: int=60):
    """Database-atomic fixed-window counter, shared across API processes."""
    hashed=digest(key); window=int(time.time())//seconds
    statement=update(RateBucket).where(RateBucket.key==hashed).values(
        window=window,count=case((RateBucket.window==window,RateBucket.count+1),else_=1))
    if db.execute(statement).rowcount==0:
        db.add(RateBucket(key=hashed,window=window,count=1))
        try:
            db.commit()
        except IntegrityError:
            db.rollback(); db.execute(statement); db.commit()
    else:
        db.commit()
    count=db.scalar(select(RateBucket.count).where(RateBucket.key==hashed))
    if count>limit:
        raise HTTPException(429,'Too many attempts; try again later',headers={'Retry-After':str(seconds)})

def auth_session(credentials: HTTPAuthorizationCredentials | None=Depends(bearer), db: Session=Depends(session)):
    if not credentials or len(credentials.credentials)>256:
        raise HTTPException(401,'Authentication required',headers={'WWW-Authenticate':'Bearer'})
    record=db.get(AuthSession,digest(credentials.credentials))
    if record is None or record.expires_at<=int(time.time()):
        raise HTTPException(401,'Session expired or invalid',headers={'WWW-Authenticate':'Bearer'})
    return record

def current_user(record: AuthSession=Depends(auth_session), db: Session=Depends(session)):
    user=db.get(User,record.user_id)
    if user is None:
        raise HTTPException(401,'Session expired or invalid')
    return user

def staff(user: User=Depends(current_user)):
    if user.role not in ('staff','admin'):
        raise HTTPException(403,'Staff access required')
    return user

def admin(user: User=Depends(current_user)):
    if user.role!='admin':
        raise HTTPException(403,'Administrator access required')
    return user

@router.post('/register',response_model=UserOut,status_code=201)
def register(data: Credentials, request: Request, db: Session=Depends(session)):
    throttle(db,'register:'+request.client.host,10)
    if db.scalar(select(StaffInvitation.id).where(StaffInvitation.username==data.username,
                 StaffInvitation.used_at.is_(None),StaffInvitation.revoked_at.is_(None),
                 StaffInvitation.expires_at>int(time.time())).limit(1)):
        raise HTTPException(409,'Username unavailable')
    user=User(username=data.username,password_hash=hash_password(data.password),role='citizen')
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409,'Username unavailable')
    return user

@router.post('/login',response_model=TokenOut)
def login(data: Credentials, request: Request, response: Response, db: Session=Depends(session)):
    return start_session(data,request,response,db)

@router.post('/login/staff',response_model=TokenOut)
def staff_login(data: Credentials, request: Request, response: Response, db: Session=Depends(session)):
    return start_session(data,request,response,db,require_staff=True)


def start_session(data,request,response,db,require_staff=False):
    throttle(db,'login-ip:'+request.client.host,30)
    throttle(db,'login-user:'+data.username,10)
    user=db.scalar(select(User).where(User.username==data.username))
    if user is None:
        hash_password(data.password)  # Match the work factor without storing a fake user.
        raise HTTPException(401,'Invalid username or password')
    if not verify_password(data.password,user.password_hash):
        raise HTTPException(401,'Invalid username or password')
    if require_staff and user.role not in ('staff','admin'):
        raise HTTPException(403,'Staff access required')
    token=secrets.token_urlsafe(32)
    db.execute(delete(AuthSession).where(AuthSession.expires_at<=int(time.time())))
    db.add(AuthSession(token_hash=digest(token),user_id=user.id,expires_at=int(time.time())+SESSION_SECONDS))
    db.commit()
    response.headers['Cache-Control']='no-store'
    return TokenOut(access_token=token)


@router.post('/staff-invitations',status_code=201)
def invite_staff(data: UsernameInput,response: Response,db: Session=Depends(session),actor: User=Depends(admin)):
    throttle(db,'staff-invite:'+actor.id,20)
    if db.scalar(select(User.id).where(User.username==data.username)):
        raise HTTPException(409,'Username unavailable')
    current=int(time.time())
    token=secrets.token_urlsafe(32)
    invite=StaffInvitation(token_hash=digest(token),username=data.username,created_by=actor.id,
                           expires_at=current+INVITATION_SECONDS)
    db.add(invite)
    db.flush()
    db.add(AuditRecord(actor=actor.id,action='staff_invited',target_id=invite.id,
                       details={'username':invite.username}))
    db.commit()
    response.headers['Cache-Control']='no-store'
    return {'id':invite.id,'token':token,'expires_at':invite.expires_at}


@router.get('/staff-invitations')
def pending_staff_invitations(db: Session=Depends(session),actor: User=Depends(admin)):
    query=select(StaffInvitation).where(StaffInvitation.used_at.is_(None),StaffInvitation.revoked_at.is_(None),
           StaffInvitation.expires_at>int(time.time())).order_by(StaffInvitation.expires_at.desc()).limit(100)
    return [{'id':invite.id,'username':invite.username,'expires_at':invite.expires_at} for invite in db.scalars(query)]


@router.delete('/staff-invitations/{invite_id}',status_code=204)
def revoke_invitation(invite_id: str,db: Session=Depends(session),actor: User=Depends(admin)):
    result=db.execute(update(StaffInvitation).where(StaffInvitation.id==invite_id,
                      StaffInvitation.used_at.is_(None),StaffInvitation.revoked_at.is_(None))
                      .values(revoked_at=int(time.time())))
    if result.rowcount!=1:
        raise HTTPException(404,'Pending invitation unavailable')
    db.add(AuditRecord(actor=actor.id,action='staff_invitation_revoked',target_id=invite_id,details={}))
    db.commit()
    return Response(status_code=204)


@router.post('/accept-staff-invitation',response_model=UserOut,status_code=201)
def accept_staff_invitation(data: InvitationAcceptance,request: Request,response: Response,db: Session=Depends(session)):
    throttle(db,'accept-staff-invite:'+request.client.host,15)
    token_hash=digest(data.token)
    invite=db.scalar(select(StaffInvitation).where(StaffInvitation.token_hash==token_hash))
    if invite is None or invite.used_at is not None or invite.revoked_at is not None or invite.expires_at<=int(time.time()):
        raise HTTPException(400,'Invitation invalid, expired, or already used')
    password_hash=hash_password(data.password)
    current=int(time.time())
    result=db.execute(update(StaffInvitation).where(StaffInvitation.id==invite.id,
                      StaffInvitation.used_at.is_(None),StaffInvitation.revoked_at.is_(None),
                      StaffInvitation.expires_at>current).values(used_at=current))
    if result.rowcount!=1:
        raise HTTPException(400,'Invitation invalid, expired, or already used')
    user=User(username=invite.username,password_hash=password_hash,role='staff')
    db.add(user)
    try:
        db.flush()
        db.add(AuditRecord(actor=user.id,action='staff_invitation_accepted',target_id=invite.id,details={}))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,'Username unavailable. Ask your administrator for a new invitation.') from None
    response.headers['Cache-Control']='no-store'
    return user

@router.get('/me',response_model=UserOut)
def me(user: User=Depends(current_user)):
    return user

@router.post('/logout',status_code=204)
def logout(record: AuthSession=Depends(auth_session), db: Session=Depends(session)):
    db.delete(record); db.commit()
    return Response(status_code=204)
