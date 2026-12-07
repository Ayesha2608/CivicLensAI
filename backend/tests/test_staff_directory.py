from tests.test_operations import client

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
