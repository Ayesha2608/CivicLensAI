from tests.test_api import client, report

def test_filtered_analytics_and_lifecycle_share_real_records(client):
    item=report(client)
    url='/api/incidents/'+item['id']
    for status in ('triaged','approved','assigned','in_progress','resolved'):
        result=client.patch(url+'/lifecycle',json={'version':item['version'],'status':status,
            'assignee':'Test operator' if status=='assigned' else None,'reason':'Isolated lifecycle verification'})
        assert result.status_code==200,result.text
        item=result.json()
    assert [event['status'] for event in item['events']][-2:]==['in_progress','resolved']
    stats=client.get('/api/analytics/summary?status=resolved').json()
    assert stats['total']==1 and stats['by_status']=={'resolved':1}
    assert stats['resolution_sample']==1 and stats['average_first_resolution_hours']>=0
    assert stats['severity_by_category']==[{'category':'unclassified','priority':'unassessed','count':1}]
    assert stats['resolution_daily'][0]['count']==1
    assert client.get('/api/incidents?priority=unassessed').json()['total']==1
    assert client.get('/api/incidents?priority=high').json()['total']==0
