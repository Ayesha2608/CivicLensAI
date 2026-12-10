from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from tests.helpers import authenticate_operator
from app.models import User
from app.operations_models import WorkOrder

@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(f"sqlite:///{tmp_path/'operations.db'}",tmp_path/'uploads')) as c:
        authenticate_operator(c,'admin')
        yield c

def incident(c,latitude=0,longitude=0):
    response=c.post('/api/incidents',json={'title':'Temporary test incident','description':'An isolated regression fixture','source':'citizen','latitude':latitude,'longitude':longitude})
    assert response.status_code==201
    return response.json()

def observation(**changes):
    return {'title':'Temporary inspection','findings':'An isolated field test observation','latitude':0,'longitude':0,
            'observed_at':'2026-01-01T00:00:00Z','condition':'needs_attention','create_incident':True,'category':'roads'}|changes


def test_description_only_report_waits_for_staff_location_verification(client):
    payload={'title':'Standing water','description':'Water is blocking the pavement','source':'citizen',
             'location_description':'Outside the public market'}
    assert client.post('/api/incidents',json=payload|{'latitude':0}).status_code==422
    assert client.post('/api/incidents',json=payload|{'location_confirmed':True}).status_code==422
    response=client.post('/api/incidents',json=payload)
    assert response.status_code==201,response.text
    reported=response.json()
    assert reported['latitude'] is None and reported['longitude'] is None
    assert reported['location_confidence']=='unverified'
    path='/api/incidents/'+reported['id']
    assert client.get('/api/incidents/geojson').json()['features']==[]
    assert client.get('/api/geography/nearby?latitude=0&longitude=0').json()['total']==0
    assert client.get(path+'/duplicate-candidates').json()['distance_method']=='location_unverified'
    verified=client.patch(path+'/location',json={
        'latitude':0,'longitude':0,'reason':'Verified against the field record','version':reported['version']})
    assert verified.status_code==200,verified.text
    assert verified.json()['location_confidence']=='staff_confirmed'
    assert verified.json()['location_description']==payload['location_description']
    assert client.get('/api/incidents/geojson').json()['features'][0]['geometry']['coordinates']==[0,0]


def test_place_lookup_is_optional_authenticated_and_returns_only_place_fields(client,monkeypatch):
    monkeypatch.delenv('GEOAPIFY_API_KEY',raising=False)
    assert client.get('/api/geography/search-settings').json()=={'enabled':False}
    assert client.post('/api/geography/search',json={'query':'Lahore Museum'}).status_code==503
    monkeypatch.setenv('GEOAPIFY_API_KEY','fixture-only')
    def lookup(query,key):
        assert query=='Lahore Museum' and key=='fixture-only'
        return [{'lat':31.56,'lon':74.31,'formatted':'Lahore Museum, Lahore'}]
    monkeypatch.setattr('app.operations.search_places',lookup)
    assert client.get('/api/geography/search-settings').json()=={'enabled':True}
    assert client.post('/api/geography/search',json={'query':'Lahore Museum'}).json()==[
        {'lat':31.56,'lon':74.31,'formatted':'Lahore Museum, Lahore','precision':'approximate','city':None}]
    del client.headers['Authorization']
    assert client.post('/api/geography/search',json={'query':'Lahore Museum'}).status_code==401


def test_geocoder_marks_broad_and_low_confidence_matches_as_approximate(monkeypatch):
    import httpx
    from app import geography

    base={'lat':31.56,'lon':74.31,'country_code':'pk','city':'Lahore'}
    results=[
        base|{'formatted':'Lahore Museum','result_type':'amenity','rank':{'confidence':0.95}},
        base|{'formatted':'Anarkali','result_type':'suburb','rank':{'confidence':0.99}},
        base|{'formatted':'Some building','result_type':'building','rank':{'confidence':0.3}},
    ]
    client=httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(200,json={'results':results})))
    monkeypatch.setattr(geography.httpx,'Client',lambda **_:client)
    matches=geography.search_places('Lahore Museum','isolated-token')
    assert [match.precision for match in matches]==['place','approximate','approximate']
    assert matches[0].city=='Lahore'


def test_workspace_assistant_shows_personal_orders_and_only_owned_complaints(client):
    path='/api/workspace/briefing'
    other_report=incident(client)
    actor=client.get('/api/auth/me').json()['id']
    with client.app.state.sessions() as db:
        colleague=User(username='second-worker',role='staff',password_hash='unused')
        db.add(colleague);db.flush()
        for name,assignee,status in [('My overdue test',actor,'planned'),
                                     ('My completed test',actor,'completed'),
                                     ('Colleague overdue test',colleague.id,'planned')]:
            db.add(WorkOrder(incident_id=other_report['id'],title=name,instructions='Fixture only',
                             created_by=actor,assignee_id=assignee,status=status,due_at='2000-01-01T00:00:00+00:00'))
        db.commit()
    overdue=client.get(path+'?view=overdue').json()
    assert overdue['counts']=={'open':1,'overdue':1,'completed':1,'due_soon':0}
    assert overdue['awaiting_review']==1
    assert [row['title'] for row in overdue['orders']]==['My overdue test']
    assert [row['title'] for row in client.get(path+'?view=completed').json()['orders']]==['My completed test']
    credentials={'username':'briefing-citizen','password':'Isolated demo password 123!'}
    assert client.post('/api/auth/register',json=credentials).status_code==201
    token=client.post('/api/auth/login',json=credentials).json()['access_token']
    client.headers['Authorization']='Bearer '+token
    assert client.get(path).json()=={'role':'citizen','updates':[]}
    owned=incident(client)
    briefing=client.get(path+'?view=overdue').json()
    assert set(briefing)=={'role','updates'}
    assert [item['id'] for item in briefing['updates']]==[owned['id']]
    assert briefing['updates'][0]['status']=='submitted'
    assert briefing['updates'][0]['reason']

def test_batch_creates_only_requested_incidents_and_is_idempotent(client):
    payload={'items':[observation(),observation(create_incident=False,condition='no_issue_found')]}
    headers={'Idempotency-Key':str(uuid4())}
    first=client.post('/api/inspections/batches',json=payload,headers=headers)
    assert first.status_code==201
    assert len(first.json()['items'])==2
    assert first.json()['items'][1]['incident_id'] is None
    assert client.get('/api/incidents').json()['total']==1
    repeat=client.post('/api/inspections/batches',json=payload,headers=headers)
    assert repeat.json()['id']==first.json()['id']
    assert client.get('/api/inspections').json()['total']==2
    assert client.post('/api/inspections/batches',json={'items':[observation(title='Changed')]},headers=headers).status_code==409

def test_batch_is_atomic_and_future_observations_are_rejected(client):
    payload={'items':[observation(),observation(incident_id=str(uuid4()),create_incident=False)]}
    assert client.post('/api/inspections/batches',json=payload,headers={'Idempotency-Key':str(uuid4())}).status_code==404
    assert client.get('/api/incidents').json()['total']==0
    assert client.get('/api/inspections').json()['total']==0
    assert client.post('/api/inspections/batches',json={'items':[observation(observed_at='2100-01-01T00:00:00Z')]},headers={'Idempotency-Key':str(uuid4())}).status_code==422

def test_work_order_lifecycle_versioning_and_incident_resolution_guard(client):
    record=incident(client); base='/api/incidents/'+record['id']
    staff_id=client.get('/api/auth/me').json()['id']
    payload={'title':'Test maintenance','instructions':'Inspect and repair as appropriate','assignee_id':staff_id,'due_at':'2027-01-01T00:00:00Z'}
    assert client.post(base+'/work-orders',json=payload).status_code==409
    assert client.patch(base+'/lifecycle',json={'status':'triaged','reason':'Reviewed test','version':1}).status_code==200
    order=client.post(base+'/work-orders',json=payload)
    assert order.status_code==201
    url='/api/work-orders/'+order.json()['id']
    assigned=client.get(base).json()
    assert assigned['status']=='assigned'
    assert assigned['assignee']=='isolated-staff-fixture'
    assert client.patch(url,json={'status':'completed','note':'Cannot skip start','version':1}).status_code==409
    assert client.patch(url,json={'status':'in_progress','note':'Work started','version':1}).status_code==200
    assert client.patch(url,json={'status':'completed','note':'Stale update','version':1}).status_code==409
    started=client.get(base).json()
    assert started['status']=='in_progress'
    assert not started['work_ready_to_close']
    assert client.patch(base+'/lifecycle',json={
        'status':'resolved','reason':'Premature closure','version':started['version'],
    }).status_code==409
    done=client.patch(url,json={'status':'completed','note':'Work verified complete','version':2})
    assert done.status_code==200
    assert len(done.json()['events'])==3
    ready=client.get(base).json()
    assert ready['work_ready_to_close'] and ready['status']=='in_progress'
    resolved=client.patch(base+'/lifecycle',json={
        'status':'resolved','reason':'Verified and closed','version':ready['version'],
    })
    assert resolved.status_code==200,resolved.text
    assert [event['status'] for event in resolved.json()['events']]==[
        'submitted','triaged','assigned','in_progress','resolved',
    ]


def test_work_orders_require_real_staff_assignees(client):
    record=incident(client)
    client.patch('/api/incidents/'+record['id']+'/lifecycle',json={'status':'triaged','reason':'Reviewed','version':1})
    assert client.post('/api/incidents/'+record['id']+'/work-orders',json={'title':'Test maintenance','instructions':'Test instructions','assignee_id':str(uuid4())}).status_code==422

def test_nearby_queries_count_before_pagination_and_handle_antimeridian(client):
    a=incident(client,0,179.999);b=incident(client,0,-179.999);incident(client,0,170)
    result=client.get('/api/geography/nearby',params={'latitude':0,'longitude':180,'radius_m':500,'limit':1}).json()
    assert result['total']==2
    assert len(result['items'])==1
    assert 100<result['items'][0]['distance_m']<125
    assert result['distance_method']=='spherical_haversine'
    second=client.get('/api/geography/nearby',params={'latitude':0,'longitude':180,'radius_m':500,'offset':1}).json()
    assert {result['items'][0]['incident']['id'],second['items'][0]['incident']['id']}=={a['id'],b['id']}
    assert client.get('/api/geography/nearby',params={'latitude':91,'longitude':0}).status_code==422

def test_classification_filters_and_duplicate_review_are_human_decisions(client):
    a=incident(client); b=incident(client,0,0.001);incident(client,0,10)
    for row in (a,b):
        assert client.patch('/api/incidents/'+row['id']+'/classification',json={'category':'roads','reason':'Manual test classification','version':1}).status_code==200
    assert client.get('/api/incidents',params={'category':'roads'}).json()['total']==2
    assert client.get('/api/incidents',params={'q':'%'}).json()['total']==0
    result=client.get('/api/incidents/'+a['id']+'/duplicate-candidates').json()
    assert [item['incident']['id'] for item in result['items']]==[b['id']]
    review=client.post('/api/incidents/'+a['id']+'/duplicate-reviews',json={'candidate_id':b['id'],'decision':'distinct','reason':'Two separate observations'})
    assert review.status_code==201
    assert client.get('/api/incidents').json()['total']==3
    assert client.post('/api/incidents/'+a['id']+'/duplicate-reviews',json={'candidate_id':a['id'],'decision':'confirmed','reason':'Self link invalid'}).status_code==422

def test_analytics_are_actual_counts_and_validate_windows(client):
    assert client.get('/api/analytics/summary').json()['total']==0
    incident(client)
    result=client.get('/api/analytics/summary').json()
    assert result['total']==1
    assert result['by_source']=={'citizen':1}
    assert sum(row['count'] for row in result['daily'])==1
    assert client.get('/api/analytics/summary',params={'since':'2026-02-01T00:00:00Z','until':'2026-01-01T00:00:00Z'}).status_code==422

def test_new_operations_are_staff_only(client):
    data={'username':'isolated-citizen','password':'Temporary fixture password 924!'}
    assert client.post('/api/auth/register',json=data).status_code==201
    token=client.post('/api/auth/login',json=data).json()['access_token']
    headers={'Authorization':'Bearer '+token}
    for endpoint in ['/api/inspections','/api/work-orders','/api/analytics/summary','/api/geography/nearby?latitude=0&longitude=0']:
        assert client.get(endpoint,headers=headers).status_code==403


def test_existing_incident_inspection_link_does_not_create_another_incident(client):
    record=incident(client)
    data={'items':[observation(incident_id=record['id'],create_incident=False)]}
    result=client.post('/api/inspections/batches',json=data,headers={'Idempotency-Key':str(uuid4())})
    assert result.status_code==201
    assert result.json()['items'][0]['incident_id']==record['id']
    assert client.get('/api/incidents').json()['total']==1
    assert client.get('/api/inspections',params={'incident_id':record['id']}).json()['total']==1
    assert client.get('/api/inspections/'+result.json()['items'][0]['id']).status_code==200


@pytest.mark.parametrize('entry',[
    observation(condition='no_issue_found'),
    observation(incident_id=str(uuid4())),
    observation(observed_at='2026-01-01T00:00:00'),
    observation(latitude=float('inf')),
])
def test_invalid_observations_are_rejected(client,entry):
    # JSON cannot encode infinity; send the nonfinite numeric literal explicitly.
    if entry['latitude']==float('inf'):
        import json
        response=client.post('/api/inspections/batches',content=json.dumps({'items':[entry]}),headers={'Idempotency-Key':str(uuid4()),'Content-Type':'application/json'})
    else:
        response=client.post('/api/inspections/batches',json={'items':[entry]},headers={'Idempotency-Key':str(uuid4())})
    assert response.status_code==422
    assert client.get('/api/inspections').json()['total']==0


def test_overdue_orders_exclude_cancelled_work(client):
    record=incident(client);base='/api/incidents/'+record['id']
    client.patch(base+'/lifecycle',json={'status':'triaged','reason':'Reviewed','version':1})
    staff_id=client.get('/api/auth/me').json()['id']
    result=client.post(base+'/work-orders',json={'title':'Overdue fixture','instructions':'Temporary maintenance instructions','assignee_id':staff_id,'due_at':'2000-01-01T00:00:00Z'})
    assert result.status_code==201
    assert client.get('/api/work-orders',params={'overdue':True}).json()['total']==1
    assert client.patch('/api/work-orders/'+result.json()['id'],json={'status':'cancelled','version':1,'note':'Work no longer required'}).status_code==200
    assert client.get('/api/work-orders',params={'overdue':True}).json()['total']==0
    assert client.patch('/api/work-orders/'+result.json()['id'],json={'status':'in_progress','version':2,'note':'Cannot reopen terminal work'}).status_code==409


def test_analytics_honor_explicit_utc_window(client):
    from app.models import Incident
    record=incident(client)
    with client.app.state.sessions() as db:
        db.get(Incident,record['id']).created_at='2026-01-01T00:00:00+00:00';db.commit()
    assert client.get('/api/analytics/summary',params={'since':'2026-01-01T05:00:00+05:00','until':'2026-01-02T00:00:00Z'}).json()['total']==1
    assert client.get('/api/analytics/summary',params={'since':'2025-12-31T00:00:00Z','until':'2026-01-01T00:00:00Z'}).json()['total']==0


def test_classification_stale_version_and_closed_candidate_exclusion(client):
    record=incident(client);candidate=incident(client)
    url='/api/incidents/'+record['id']
    assert client.patch(url+'/classification',json={'category':'roads','reason':'Human reviewed category','version':1}).status_code==200
    assert client.patch(url+'/classification',json={'category':'waste','reason':'Old version','version':1}).status_code==409
    client.patch('/api/incidents/'+candidate['id']+'/lifecycle',json={'status':'rejected','reason':'Invalid observation','version':1})
    assert client.get(url+'/duplicate-candidates').json()['total']==0

def test_default_analytics_includes_records_on_the_current_clock_tick(client,monkeypatch):
    from datetime import datetime,timezone
    from app.models import Incident
    instant=datetime(2026,1,1,12,tzinfo=timezone.utc)
    class FrozenDateTime:
        @staticmethod
        def now(_):return instant
    record=incident(client)
    with client.app.state.sessions() as db:
        db.get(Incident,record['id']).created_at=instant.isoformat();db.commit()
    monkeypatch.setattr('app.operations.datetime',FrozenDateTime)
    assert client.get('/api/analytics/summary').json()['total']==1
    assert client.get('/api/analytics/summary',params={'until':instant.isoformat()}).json()['total']==0


def test_staff_can_manage_only_assigned_work_and_request_admin_support(client):
    admin_header=client.headers['Authorization']
    worker=authenticate_operator(client,username='assigned-worker')
    worker_header=client.headers['Authorization']
    colleague=authenticate_operator(client,username='other-worker')
    colleague_header=client.headers['Authorization']

    client.headers['Authorization']=admin_header
    assigned,unrelated=incident(client),incident(client)
    orders=[]
    for record,assignee in [(assigned,worker),(unrelated,colleague)]:
        base='/api/incidents/'+record['id']
        assert client.patch(base+'/lifecycle',json={
            'version':record['version'],'status':'triaged','reason':'Admin checked the report',
        }).status_code==200
        response=client.post(base+'/work-orders',json={
            'title':'Inspect the reported problem','instructions':'Record condition and remaining work',
            'assignee_id':assignee['id'],
        })
        assert response.status_code==201,response.text
        orders.append(response.json())
    own,other=orders
    own_url='/api/work-orders/'+own['id']
    other_url='/api/work-orders/'+other['id']

    client.headers['Authorization']=worker_header
    assert [order['id'] for order in client.get('/api/work-orders').json()['items']]==[own['id']]
    assert client.get('/api/work-orders',params={'assignee_id':colleague['id']}).json()['total']==0
    assert [record['id'] for record in client.get('/api/incidents').json()['items']]==[assigned['id']]
    assert client.get('/api/dashboard').json()['total']==1
    assert client.get('/api/incidents/'+unrelated['id']).status_code==404
    assert client.get('/api/incidents/'+assigned['id']+'/ai-assistance').status_code==200
    assert client.post('/api/incidents/'+assigned['id']+'/ai-assist',
                       headers={'Idempotency-Key':str(uuid4())},
                       json={'version':assigned['version'],'allow_external_processing':True}).status_code==403
    assert client.get(other_url).status_code==404
    assert client.get('/api/administration/work-support').status_code==403
    assert client.get('/api/administration/reports').status_code==403
    assert client.get('/api/staff').status_code==403
    assert client.post('/api/incidents/'+assigned['id']+'/work-orders',json={
        'title':'No permission','instructions':'Staff cannot create work',
    }).status_code==403
    assert client.patch('/api/incidents/'+assigned['id']+'/lifecycle',json={
        'version':1,'status':'resolved','reason':'Admin decision required',
    }).status_code==403

    update={'version':own['version'],'status':'in_progress','note':'Started assigned work'}
    assert client.patch(other_url,json=update).status_code==404
    assert client.patch(own_url,json=update|{'assignee_id':colleague['id']}).status_code==403
    assert client.patch(own_url,json=update|{'status':'cancelled'}).status_code==403
    started=client.patch(own_url,json=update)
    assert started.status_code==200,started.text
    progress=client.post(own_url+'/progress',json={
        'version':started.json()['version'],'completed':'Checked site access','remaining':'Assess the drain',
    })
    assert progress.status_code==201,progress.text
    assert 'Work remaining: Assess the drain' in progress.json()['events'][-1]['note']
    support_body={'version':progress.json()['version'],'kind':'staffing','note':'Another person is needed for access control'}
    assert client.post(other_url+'/support',json=support_body).status_code==404
    support=client.post(own_url+'/support',json=support_body)
    assert support.status_code==201,support.text
    assert client.post(own_url+'/support',json=support_body).status_code==409
    assert 'Additional staff requested' in support.json()['events'][-1]['note']
    completed=client.patch(own_url,json={
        'version':support.json()['version'],'status':'completed','note':'Completed assigned inspection',
    })
    assert completed.status_code==200,completed.text

    client.headers['Authorization']=admin_header
    assert client.get('/api/work-orders').json()['total']==2
    alert,=client.get('/api/administration/work-support').json()['items']
    assert alert['order_id']==own['id'] and alert['requested_by']=='assigned-worker'
    assert alert['kind']=='staffing' and alert['acknowledged_at'] is None
    assert client.get('/api/workspace/briefing').json()['support_requests']==1
    acknowledge=client.post('/api/administration/work-support/'+alert['id']+'/acknowledge')
    assert acknowledge.status_code==200,acknowledge.text
    assert client.get('/api/workspace/briefing').json()['support_requests']==0

    client.headers['Authorization']=colleague_header
    assert client.get(own_url).status_code==404
    assert client.get(other_url).status_code==200
