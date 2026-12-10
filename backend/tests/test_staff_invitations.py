from sqlalchemy import select
from app.models import StaffInvitation,User
from tests.test_operations import client


def test_staff_invitation_is_single_use_and_revocation_ends_access(client):
    url='/api/auth/staff-invitations'
    username='new-staff-fixture'
    with client.app.state.sessions() as db:
        db.scalar(select(User)).role='staff'
        db.commit()
    password='Invitation password 123!'
    assert client.post(url,json={'username':username}).status_code==403
    with client.app.state.sessions() as db:
        db.scalar(select(User)).role='admin'
        db.commit()
    admin_header=client.headers['Authorization']
    response=client.post(url,json={'username':username})
    assert response.status_code==201,response.text
    assert response.headers['cache-control']=='no-store'
    invitation=response.json()
    with client.app.state.sessions() as db:
        stored=db.get(StaffInvitation,invitation['id'])
        assert len(stored.token_hash)==64 and stored.token_hash!=invitation['token']
    assert 'token' not in client.get(url).json()[0]
    assert client.post('/api/auth/register',json={'username':username,'password':password}).status_code==409
    acceptance={'token':invitation['token'],'password':password}
    result=client.post('/api/auth/accept-staff-invitation',json=acceptance)
    assert result.status_code==201,result.text
    assert result.json()['role']=='staff'
    assert client.post('/api/auth/accept-staff-invitation',json=acceptance).status_code==400
    assert not client.get(url).json()
    login_url='/api/auth/login/staff'
    credentials={'username':username,'password':password}
    staff_login=client.post(login_url,json=credentials)
    assert staff_login.status_code==200
    assert client.post('/api/administration/staff/'+result.json()['id']+'/revoke',
                       json={'reason':'End fixture access'}).status_code==200
    client.headers['Authorization']='Bearer '+staff_login.json()['access_token']
    assert client.get('/api/staff').status_code==401
    assert client.post(login_url,json=credentials).status_code==403
    client.headers['Authorization']=admin_header
    assert client.post(login_url,json={'username':'isolated-staff-fixture',
                       'password':'Only a temporary test password 482!'}).status_code==200


def test_revoked_and_expired_invitations_cannot_create_accounts(client):
    url='/api/auth/staff-invitations'
    with client.app.state.sessions() as db:
        db.scalar(select(User)).role='admin'
        db.commit()
    revoked=client.post(url,json={'username':'revoked-fixture'}).json()
    expired=client.post(url,json={'username':'expired-fixture'}).json()
    assert client.delete(url+'/'+revoked['id']).status_code==204
    with client.app.state.sessions() as db:
        db.get(StaffInvitation,expired['id']).expires_at=0
        db.commit()
    for invite in (revoked,expired):
        response=client.post('/api/auth/accept-staff-invitation',
                             json={'token':invite['token'],'password':'Temporary password 123!'})
        assert response.status_code==400
    assert client.get(url).json()==[]
