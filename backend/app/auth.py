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
from .models import User, AuthSession, RateBucket

router=APIRouter(prefix='/auth',tags=['Authentication'])
bearer=HTTPBearer(auto_error=False)
SESSION_SECONDS=8*60*60

class Credentials(BaseModel):
    model_config=ConfigDict(extra='forbid')
    username: str=Field(min_length=3,max_length=64,pattern=r'^[a-zA-Z0-9_.-]+$')
    password: str=Field(min_length=12,max_length=128)

    @field_validator('username')
    @classmethod
    def normalize(cls,value):
        return value.lower()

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
    user=User(username=data.username,password_hash=hash_password(data.password),role='citizen')
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409,'Username unavailable')
    return user

@router.post('/login',response_model=TokenOut)
def login(data: Credentials, request: Request, response: Response, db: Session=Depends(session)):
    throttle(db,'login-ip:'+request.client.host,30)
    throttle(db,'login-user:'+data.username,10)
    user=db.scalar(select(User).where(User.username==data.username))
    if user is None:
        hash_password(data.password)  # Match the work factor without storing a fake user.
        raise HTTPException(401,'Invalid username or password')
    if not verify_password(data.password,user.password_hash):
        raise HTTPException(401,'Invalid username or password')
    token=secrets.token_urlsafe(32)
    db.execute(delete(AuthSession).where(AuthSession.expires_at<=int(time.time())))
    db.add(AuthSession(token_hash=digest(token),user_id=user.id,expires_at=int(time.time())+SESSION_SECONDS))
    db.commit()
    response.headers['Cache-Control']='no-store'
    return TokenOut(access_token=token)

@router.get('/me',response_model=UserOut)
def me(user: User=Depends(current_user)):
    return user

@router.post('/logout',status_code=204)
def logout(record: AuthSession=Depends(auth_session), db: Session=Depends(session)):
    db.delete(record); db.commit()
    return Response(status_code=204)
