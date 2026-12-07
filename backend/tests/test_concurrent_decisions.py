import pytest
from fastapi import HTTPException
from sqlalchemy import event
from app.models import User
from app.work_orders import update_order
from app.operations_schemas import WorkUpdate
from app.routes import transition
from app.schemas import Transition
from tests.test_operations import client,incident

def test_competing_work_order_commit_returns_conflict_not_internal_error(client):
    record=incident(client)
    actor=client.get('/api/auth/me').json()['id']
    client.patch('/api/incidents/'+record['id']+'/lifecycle',json={'status':'triaged','reason':'Reviewed fixture','version':1})
    order=client.post('/api/incidents/'+record['id']+'/work-orders',json={'title':'Concurrency fixture','instructions':'Temporary work instructions','assignee_id':actor}).json()
    with client.app.state.sessions() as first,client.app.state.sessions() as second:
        user1=first.get(User,actor);user2=second.get(User,actor)
        def competing_commit(*_):
            update_order(order['id'],WorkUpdate(status='cancelled',note='Competing decision',version=1),second,user2)
        event.listen(first,'before_flush',competing_commit,once=True)
        with pytest.raises(HTTPException) as error:
            update_order(order['id'],WorkUpdate(status='in_progress',note='Losing decision',version=1),first,user1)
        assert error.value.status_code==409
    saved=client.get('/api/work-orders/'+order['id']).json()
    assert saved['status']=='cancelled'
    assert len(saved['events'])==2

def test_competing_incident_commit_returns_conflict_not_internal_error(client):
    record=incident(client);actor=client.get('/api/auth/me').json()['id']
    with client.app.state.sessions() as first,client.app.state.sessions() as second:
        user1=first.get(User,actor);user2=second.get(User,actor)
        def competing_commit(*_):
            transition(record['id'],Transition(status='rejected',reason='Competing decision',version=1),second,user2)
        event.listen(first,'before_flush',competing_commit,once=True)
        with pytest.raises(HTTPException) as error:
            transition(record['id'],Transition(status='triaged',reason='Losing decision',version=1),first,user1)
        assert error.value.status_code==409
    saved=client.get('/api/incidents/'+record['id']).json()
    assert saved['status']=='rejected'
    assert len(saved['events'])==2
