from tests.test_operations import client,incident
from sqlalchemy import select
from app.models import AuditRecord,User
from app.operations_models import StaffAssignmentProfile

def test_staff_directory_is_minimal_and_searchable(client):
    response=client.get('/api/staff')
    assert response.status_code==200
    assert response.json()['total']==1
    assert set(response.json()['items'][0])=={'id','username','role'}
    assert client.get('/api/staff?q=missing').json()['total']==0
    assert client.get('/api/staff?offset=1').json()['items']==[]
    assert client.get('/api/staff?limit=101').status_code==422

def test_staff_directory_excludes_citizens_and_requires_staff(client):
    credentials={'username':'directory-citizen','password':'Temporary isolated password 123!'}
    assert client.post('/api/auth/register',json=credentials).status_code==201
    assert client.get('/api/staff').json()['total']==1
    token=client.post('/api/auth/login',json=credentials).json()['access_token']
    client.headers['Authorization']='Bearer '+token
    assert client.get('/api/staff').status_code==403
    del client.headers['Authorization']
    assert client.get('/api/staff').status_code==401


def test_assignment_profiles_are_admin_only_and_persist(client):
    path='/api/administration/assignment-profiles'
    member=client.get('/api/staff').json()['items'][0]
    update_path=path+'/'+member['id']
    values={'specialties':['drainage','roads'],'available':True,'max_open_orders':3}
    with client.app.state.sessions() as db:
        db.get(User,member['id']).role='staff'
        db.commit()
    assert client.get(path).status_code==403
    assert client.put(update_path,json=values).status_code==403
    with client.app.state.sessions() as db:
        db.get(User,member['id']).role='admin'
        db.commit()

    initial=client.get(path).json()
    assert initial['total']==1
    assert initial['items'][0]['max_open_orders']==0
    assert initial['items'][0]['available'] is False
    assert client.put(update_path,json=values|{'max_open_orders':-1}).status_code==422
    assert client.put(update_path,json=values|{'specialties':['unclassified']}).status_code==422
    assert client.put(update_path,json=values).json()==values
    assert client.get(path).json()['items'][0]==member|values|{'role':'admin'}
    with client.app.state.sessions() as db:
        audit=db.scalar(select(AuditRecord).where(AuditRecord.action=='assignment_profile_updated'))
        assert audit.target_id==member['id']
        assert audit.details==values


def test_auto_assignment_checks_specialty_capacity_and_open_load(client):
    record=incident(client)
    assert client.patch('/api/incidents/'+record['id']+'/lifecycle',json={
        'status':'triaged','version':record['version'],'reason':'Reviewed inspection request'
    }).status_code==200
    with client.app.state.sessions() as db:
        member=db.scalar(select(User))
        db.add(StaffAssignmentProfile(user_id=member.id,specialties=['drainage'],available=True,max_open_orders=1))
        for username,specialty,available in [('second-drainage','drainage',True),('road-specialist','roads',True),
                                              ('off-duty','drainage',False)]:
            worker=User(username=username,role='staff',password_hash='unused')
            db.add(worker)
            db.flush()
            db.add(StaffAssignmentProfile(user_id=worker.id,specialties=[specialty],available=available,max_open_orders=2))
        db.commit()
    url='/api/incidents/'+record['id']+'/work-orders'
    values={'title':'Inspect drain','instructions':'Verify the reported blockage','assignment_category':'drainage'}
    orders=[]
    for _ in range(4):
        response=client.post(url,json=values)
        assert response.status_code==201,response.text
        orders.append(response.json())
    assert [order['assignee_username'] for order in orders]==[
        'isolated-staff-fixture','second-drainage','second-drainage',None]
    pending=orders[-1]
    assert pending['assignee_id'] is None
    assert 'at capacity' in pending['events'][0]['note']
    assert client.patch('/api/work-orders/'+pending['id'],json={
        'status':'in_progress','version':pending['version'],'note':'Attempt to start'
    }).status_code==409
    reassigned=client.patch('/api/work-orders/'+pending['id'],json={
        'status':'planned','version':pending['version'],'note':'Manual exception','assignee_id':orders[0]['assignee_id']
    })
    assert reassigned.status_code==200,reassigned.text
    assert reassigned.json()['assignee_username']=='isolated-staff-fixture'
