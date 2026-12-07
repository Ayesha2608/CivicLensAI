"""Local operator commands. Never creates accounts or default credentials."""
import argparse
import getpass
import os
from datetime import datetime,timedelta,timezone
from pathlib import Path
from sqlalchemy import create_engine,select,delete,or_
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError
from .models import User,AuthSession,AuditRecord,Evidence,now
from .migrate import migrate
from .database import configured_url
from .storage import LocalEvidenceStorage

def set_role(db: Session,username: str,role: str,reason: str):
    if role not in ('citizen','staff','admin') or len(reason.strip())<3:
        raise ValueError('A valid role and an audit reason are required')
    user=db.scalar(select(User).where(User.username==username.lower()))
    if user is None:
        raise ValueError('Register the real user first; this command does not create users')
    old=user.role
    user.role=role
    db.execute(delete(AuthSession).where(AuthSession.user_id==user.id))
    db.add(AuditRecord(actor='local-operator:'+getpass.getuser(),action='role_changed',target_id=user.id,details={'previous_role':old,'role':role,'reason':reason}))
    db.commit()

def retention(db: Session,storage: LocalEvidenceStorage,days: int,apply: bool=False):
    if days<1:
        raise ValueError('Retention days must be at least 1')
    cutoff=(datetime.now(timezone.utc)-timedelta(days=days)).isoformat()
    items=db.scalars(select(Evidence).where(or_(Evidence.deleted_at.is_not(None),Evidence.created_at<cutoff))).all()
    purged=0; failed_ids=[]
    for item in items:
        if not apply:
            continue
        identifier=item.id
        if not item.deleted_at:
            item.deleted_at=now()
            db.add(AuditRecord(actor='local-operator:'+getpass.getuser(),action='retention_withdrawn',target_id=item.id,details={'retention_days':days}))
            try:
                db.commit()  # Revoke access before deleting bytes; retries are safe.
            except StaleDataError:
                db.rollback();failed_ids.append(identifier);continue
        try:
            storage.delete(item.storage_key)
            purged+=1
        except (OSError,ValueError):
            failed_ids.append(item.id)
    return {'eligible':len(items),'purged':purged,'dry_run':not apply,'failed_ids':failed_ids}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    roles=commands.add_parser('set-role')
    roles.add_argument('username');roles.add_argument('role',choices=['citizen','staff','admin']);roles.add_argument('--reason',required=True)
    purge=commands.add_parser('retention')
    purge.add_argument('--days',type=int,required=True);purge.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    engine=create_engine(configured_url())
    migrate(engine)
    try:
        with Session(engine) as db:
            if args.command=='set-role':
                set_role(db,args.username,args.role,args.reason)
                print('Role updated and existing sessions revoked. User must log in again.')
            else:
                print(retention(db,LocalEvidenceStorage(Path(os.getenv('UPLOAD_DIR','uploads'))),args.days,args.apply))
    finally:
        engine.dispose()

if __name__=='__main__':
    main()
