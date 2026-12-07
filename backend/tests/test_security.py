"""Temporary accounts and media are created only inside pytest databases/directories."""
import io
import wave
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import create_app


@pytest.fixture
def public(tmp_path):
    with TestClient(create_app(f"sqlite:///{tmp_path / 'security.db'}",tmp_path/'files')) as client:
        yield client


def signup(client, name='fixture-user'):
    data={'username':name,'password':'Temporary test password 482!'}
    response=client.post('/api/auth/register',json=data)
    assert response.status_code == 201
    token=client.post('/api/auth/login',json=data)
    assert token.status_code == 200
    return {'Authorization':'Bearer '+token.json()['access_token']}


def observation(client, headers):
    response=client.post('/api/incidents',headers=headers,json={
        'title':'Isolated test record','description':'Only a temporary test fixture',
        'source':'citizen','latitude':0,'longitude':0})
    assert response.status_code == 201
    return response.json()


def wav_bytes():
    output=io.BytesIO()
    with wave.open(output,'wb') as sound:
        sound.setnchannels(1); sound.setsampwidth(2); sound.setframerate(8000)
        sound.writeframes(b'\x00\x00'*80)
    return output.getvalue()


def test_records_require_login(public):
    assert public.get('/api/incidents').status_code == 401
    assert public.get('/api/dashboard').status_code == 401
    assert public.get('/api/health').status_code == 200


def test_registration_cannot_escalate_role_and_password_is_not_returned(public):
    assert public.post('/api/auth/register',json={'username':'elevated','password':'Temporary test password 482!','role':'admin'}).status_code == 422
    headers=signup(public)
    result=public.get('/api/auth/me',headers=headers).json()
    assert result['role']=='citizen'
    assert 'password' not in result and 'password_hash' not in result
    assert public.get('/api/dashboard',headers=headers).status_code == 403


def test_owner_isolation_and_staff_only_actions(public):
    owner=signup(public,'owner-fixture'); other=signup(public,'other-fixture')
    record=observation(public,owner)
    assert public.get('/api/incidents',headers=other).json()['total']==0
    assert public.get('/api/incidents/'+record['id'],headers=other).status_code==404
    assert public.get('/api/incidents/geojson',headers=other).status_code==403
    assert public.patch('/api/incidents/'+record['id']+'/lifecycle',headers=owner,json={'version':1,'status':'triaged','reason':'Unauthorized test'}).status_code==403
    assert public.post('/api/incidents',headers=owner,json={'title':'Test inspection','description':'Temporary test observation','source':'inspection','latitude':0,'longitude':0}).status_code==403


def test_logout_revokes_session(public):
    headers=signup(public)
    assert public.post('/api/auth/logout',headers=headers).status_code==204
    assert public.get('/api/auth/me',headers=headers).status_code==401


def test_password_is_exact_not_trimmed_and_bad_login_is_generic(public):
    data={'username':'space-fixture','password':'  Temporary test password  '}
    assert public.post('/api/auth/register',json=data).status_code==201
    assert public.post('/api/auth/login',json=data).status_code==200
    assert public.post('/api/auth/login',json=data|{'password':data['password'].strip()}).status_code==401
    assert public.post('/api/auth/login',json=data|{'username':'nonexistent'}).json()=={'detail':'Invalid username or password'}


def test_validated_uploads_deduplicate_and_download_requires_ownership(public):
    owner=signup(public,'owner-fixture'); other=signup(public,'other-fixture')
    record=observation(public,owner)
    url=f"/api/incidents/{record['id']}/evidence"
    assert public.post(url,headers=owner,files={'file':('fake.png',b'not an image','image/png')}).status_code==422
    assert public.post(url,headers=owner,files={'file':('fake.wav',b'RIFFfake','audio/wav')}).status_code==422
    payload=wav_bytes()
    first=public.post(url,headers=owner,files={'file':('../../audio.wav',payload,'audio/wav')})
    assert first.status_code==201
    repeat=public.post(url,headers=owner,files={'file':('audio.wav',payload,'audio/wav')})
    assert repeat.json()['id']==first.json()['id']
    assert first.json()['filename']=='audio.wav'
    download=f"/api/evidence/{first.json()['id']}/download"
    assert public.get(download,headers=other).status_code==404
    assert public.get(download).status_code==401
    result=public.get(download,headers=owner)
    assert result.content==payload
    assert result.headers['x-content-type-options']=='nosniff'
    assert result.headers['cache-control']=='no-store'
    assert len(list(public.app.state.upload_dir.iterdir()))==1


def test_expired_sessions_are_denied(public):
    from app.models import AuthSession
    headers=signup(public)
    with public.app.state.sessions() as db:
        session=db.scalar(select(AuthSession)); session.expires_at=0; db.commit()
    assert public.get('/api/auth/me',headers=headers).status_code==401


def test_login_attempts_are_bounded(public,monkeypatch):
    from types import SimpleNamespace
    clock=[1700000000]
    monkeypatch.setattr('app.auth.time',SimpleNamespace(time=lambda:clock[0]))
    for _ in range(10):
        assert public.post('/api/auth/login',json={'username':'not-present','password':'Wrong test password'}).status_code==401
    assert public.post('/api/auth/login',json={'username':'not-present','password':'Wrong test password'}).status_code==429
    clock[0]+=60
    assert public.post('/api/auth/login',json={'username':'not-present','password':'Wrong test password'}).status_code==401


def test_database_starts_without_users_and_stores_only_hashes(public):
    from app.models import User,AuthSession
    from app.auth import verify_password
    with public.app.state.sessions() as db:
        assert db.scalar(select(User)) is None
    headers=signup(public)
    token=headers['Authorization'].removeprefix('Bearer ')
    with public.app.state.sessions() as db:
        user=db.scalar(select(User)); session=db.scalar(select(AuthSession))
        assert verify_password('Temporary test password 482!',user.password_hash)
        assert not verify_password('A different password',user.password_hash)
        assert session.token_hash!=token and len(session.token_hash)==64


def test_local_role_change_is_audited_and_revokes_sessions(public):
    from app.models import AuditRecord
    from app.manage import set_role
    headers=signup(public)
    with public.app.state.sessions() as db:
        set_role(db,'fixture-user','staff','Explicit test operator approval')
        event=db.scalar(select(AuditRecord))
        assert event.details['previous_role']=='citizen'
        assert event.details['role']=='staff'
    assert public.get('/api/auth/me',headers=headers).status_code==401
    response=public.post('/api/auth/login',json={'username':'fixture-user','password':'Temporary test password 482!'})
    new_headers={'Authorization':'Bearer '+response.json()['access_token']}
    assert public.get('/api/dashboard',headers=new_headers).status_code==200


def test_withdrawal_and_retention_are_private_and_retryable(public):
    from app.manage import set_role,retention
    from app.models import Evidence
    owner=signup(public)
    record=observation(public,owner)
    item=public.post(f"/api/incidents/{record['id']}/evidence",headers=owner,files={'file':('audio.wav',wav_bytes(),'audio/wav')}).json()
    assert public.delete('/api/evidence/'+item['id'],headers=owner).status_code==403
    with public.app.state.sessions() as db:
        set_role(db,'fixture-user','admin','Test administration')
    login=public.post('/api/auth/login',json={'username':'fixture-user','password':'Temporary test password 482!'})
    administrator={'Authorization':'Bearer '+login.json()['access_token']}
    assert public.delete('/api/evidence/'+item['id'],headers=administrator).json()['bytes_purged'] is True
    assert public.get('/api/evidence/'+item['id']+'/download',headers=administrator).status_code==404
    assert public.get('/api/incidents/'+record['id'],headers=administrator).json()['evidence']==[]
    with public.app.state.sessions() as db:
        assert db.get(Evidence,item['id']).deleted_at is not None
        assert retention(db,public.app.state.storage,30)['dry_run'] is True
        assert retention(db,public.app.state.storage,30,apply=True)['purged']==1
    assert list(public.app.state.upload_dir.iterdir())==[]


def test_retention_dry_run_preserves_bytes_and_excludes_unknown_dates(public):
    from app.manage import retention
    from app.models import Evidence
    owner=signup(public);record=observation(public,owner)
    item=public.post(f"/api/incidents/{record['id']}/evidence",headers=owner,files={'file':('audio.wav',wav_bytes(),'audio/wav')}).json()
    with public.app.state.sessions() as db:
        evidence=db.get(Evidence,item['id']);evidence.created_at='2000-01-01T00:00:00+00:00';db.commit()
        assert retention(db,public.app.state.storage,30)=={'eligible':1,'purged':0,'dry_run':True,'failed_ids':[]}
        assert public.app.state.storage.path(evidence.storage_key).exists()
        assert retention(db,public.app.state.storage,30,apply=True)['purged']==1
        assert not public.app.state.storage.path(evidence.storage_key).exists()


def test_request_body_limit_applies_before_parsing(public):
    assert public.post('/api/auth/login',content=b'x'*65537,headers={'Content-Type':'application/json'}).status_code==413


def test_image_mime_mismatch_and_truncated_wav_are_rejected(public):
    from tests.helpers import jpeg_bytes
    owner=signup(public);record=observation(public,owner)
    url=f"/api/incidents/{record['id']}/evidence"
    assert public.post(url,headers=owner,files={'file':('false.png',jpeg_bytes(),'image/png')}).status_code==422
    assert public.post(url,headers=owner,files={'file':('truncated.wav',wav_bytes()[:-5],'audio/wav')}).status_code==422
    assert public.post(url,headers=owner,files={'file':('audio.mp3',b'not decoded','audio/mpeg')}).status_code==415


def test_retention_continues_after_one_file_cannot_be_deleted(public,monkeypatch):
    from app.manage import retention
    from app.models import Evidence
    owner=signup(public);record=observation(public,owner)
    url=f"/api/incidents/{record['id']}/evidence"
    for payload in (wav_bytes(),wav_bytes()[:-1]+b'\x01'):
        assert public.post(url,headers=owner,files={'file':('audio.wav',payload,'audio/wav')}).status_code==201
    with public.app.state.sessions() as db:
        items=db.scalars(select(Evidence).order_by(Evidence.id)).all()
        for item in items:
            item.created_at='2000-01-01T00:00:00+00:00'
        db.commit()
        original=public.app.state.storage.delete
        def fail_one(key):
            if key==items[0].storage_key:
                raise OSError('Test filesystem failure')
            original(key)
        monkeypatch.setattr(public.app.state.storage,'delete',fail_one)
        result=retention(db,public.app.state.storage,30,apply=True)
        assert result['purged']==1
        assert result['failed_ids']==[items[0].id]
        db.expire_all()
        assert all(db.get(Evidence,item.id).deleted_at is not None for item in items)
