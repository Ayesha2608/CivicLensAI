"""Temporary fixtures only; these tests never seed the application database."""
from uuid import uuid4
import pytest
from tests.test_api import client,report


def test_empty_report_is_explicit_and_idempotent(client):
    payload={'since':'2026-01-01T00:00:00Z','until':'2026-02-01T00:00:00Z','allow_external_processing':True}
    headers={'Idempotency-Key':str(uuid4())}
    response=client.post('/api/administration/reports',json=payload,headers=headers)
    assert response.status_code==201
    assert response.json()['status']=='insufficient_data'
    assert response.json()['result'] is None
    assert client.post('/api/administration/reports',json=payload,headers=headers).json()['id']==response.json()['id']
    assert client.post('/api/administration/reports',json=payload|{'until':'2026-02-02T00:00:00Z'},headers=headers).status_code==409


def test_report_consent_and_window_validation(client):
    payload={'since':'2026-01-01T00:00:00Z','until':'2026-02-01T00:00:00Z','allow_external_processing':False}
    headers={'Idempotency-Key':str(uuid4())}
    assert client.post('/api/administration/reports',json=payload,headers=headers).status_code==422
    assert client.post('/api/administration/reports',json=payload|{'allow_external_processing':True,'until':'2025-01-01T00:00:00Z'},headers=headers).status_code==422


def test_evaluation_has_no_fabricated_accuracy(client):
    response=client.get('/api/administration/evaluation')
    assert response.status_code==200
    assert response.json()['assessment_approval_fraction'] is None
    assert response.json()['accuracy'] is None


def test_report_numeric_references_are_validated():
    from app.administration.intelligence import validate_report
    snapshot={'metrics':{'incidents.total':3}}
    content={'summary':'Test-only summary','findings':[{'metric':'incidents.total','value':4,'interpretation':'Test-only interpretation'}],'recommendations':[],'limitations':['Test-only limitation']}
    with pytest.raises(ValueError):validate_report(content,snapshot)
    content['findings'][0]['value']=3
    assert validate_report(content,snapshot)['findings'][0]['value']==3


def test_trace_export_uses_only_allowlisted_metadata():
    from app.administration.observability import trace_payload
    payload=trace_payload({'operation':'chat','status':'success','duration_ms':7,'secret':'never-export','prompt':'private complaint','provider':'groq'})
    assert payload=={'operation':'chat','status':'success','duration_ms':7,'provider':'groq'}


def report_payload():
    from datetime import datetime,timezone,timedelta
    end=datetime.now(timezone.utc)+timedelta(seconds=1)
    return {'since':(end-timedelta(days=1)).isoformat(),'until':end.isoformat(),'allow_external_processing':True}


def test_report_review_preserves_snapshot_and_never_updates_incidents(client,monkeypatch):
    from app.ai.settings import AISettings
    record=report(client)
    client.app.state.ai_settings=AISettings(mode='live',api_key='test-only',chat_model='test-only')
    def output(snapshot,provider):
        assert snapshot['metrics']['incidents.total']==1
        assert record['description'] not in str(snapshot)
        return {'summary':'Isolated test output','findings':[{'metric':'incidents.total','value':1,'interpretation':'Isolated test interpretation'}],'recommendations':[],'limitations':['Counts are not severity measurements.']}
    monkeypatch.setattr('app.administration.routes.run_crew',output)
    response=client.post('/api/administration/reports',json=report_payload(),headers={'Idempotency-Key':str(uuid4())})
    assert response.status_code==201
    saved=response.json();assert saved['status']=='awaiting_review'
    review={'decision':'approve','reason':'Reviewed test snapshot','version':saved['version']}
    url='/api/administration/reports/'+saved['id']+'/review'
    assert client.post(url,json=review).json()['status']=='approved'
    assert client.post(url,json=review).status_code==409
    assert client.get('/api/incidents/'+record['id']).json()['version']==record['version']
    assert client.get('/api/administration/reports/'+saved['id']).json()['snapshot']==saved['snapshot']


def test_failed_report_is_persisted_sanitized_and_not_retried(client,monkeypatch):
    from app.ai.settings import AISettings
    report(client)
    client.app.state.ai_settings=AISettings(mode='live',api_key='test-only',chat_model='test-only')
    calls=[]
    def fail(*args):calls.append(1);raise RuntimeError('private secret')
    monkeypatch.setattr('app.administration.routes.run_crew',fail)
    payload=report_payload();headers={'Idempotency-Key':str(uuid4())}
    first=client.post('/api/administration/reports',json=payload,headers=headers)
    assert first.status_code==502 and 'private secret' not in first.text
    second=client.post('/api/administration/reports',json=payload,headers=headers)
    assert second.json()['status']=='failed' and len(calls)==1


def test_citizen_cannot_access_administration(client):
    from sqlalchemy import select
    from app.models import User
    with client.app.state.sessions() as db:
        db.scalar(select(User)).role='citizen';db.commit()
    for path in ('reports','evaluation','readiness','traces'):
        assert client.get('/api/administration/'+path).status_code==403
    assert client.post('/api/administration/reports',json=report_payload(),headers={'Idempotency-Key':str(uuid4())}).status_code==403


def test_provider_monitoring_never_captures_content_or_breaks_result():
    import httpx
    from app.ai.providers import ProviderClient
    from app.ai.settings import AISettings
    observed=[]
    transport=httpx.MockTransport(lambda request:httpx.Response(200,json={'choices':[{'message':{'content':'{"summary":"private output"}'}}],'usage':{'total_tokens':8}}))
    with httpx.Client(transport=transport) as http:
        provider=ProviderClient(AISettings(mode='live',api_key='private-key',chat_model='test-only'),http,observed.append)
        assert provider.chat([{'role':'user','content':'private complaint'}]).content['summary']=='private output'
        assert observed[0]['status']=='success' and observed[0]['total_tokens']==8
        assert 'private' not in str(observed)
        provider.observer=lambda *_:1/0
        assert provider.chat([]).content['summary']=='private output'


def test_langsmith_export_is_explicit_and_contains_no_raw_data(monkeypatch):
    from app.administration.observability import export_trace
    from app.administration.models import AITrace
    from app.models import now
    recorded=[]
    class Client:
        def create_run(self,**kwargs):recorded.append(kwargs)
    trace=AITrace(id=str(uuid4()),created_at=now(),metadata_values={'operation':'chat','status':'success','prompt':'private','provider':'groq','duration_ms':3})
    monkeypatch.setenv('CIVICLENS_LANGSMITH_EXPORT','false')
    with pytest.raises(ValueError):export_trace(trace,Client())
    monkeypatch.setenv('CIVICLENS_LANGSMITH_EXPORT','true');monkeypatch.setenv('LANGSMITH_API_KEY','test-only');monkeypatch.setenv('LANGSMITH_PROJECT','isolated-test')
    export_trace(trace,Client())
    assert recorded[0]['inputs']=={} and recorded[0]['outputs']=={}
    assert 'private' not in str(recorded)


def test_trace_export_is_admin_only_and_failure_does_not_change_business_records(client,monkeypatch):
    from app.administration.models import AITrace
    from app.models import User
    from sqlalchemy import select
    with client.app.state.sessions() as db:
        db.scalar(select(User)).role='staff'
        trace=AITrace(metadata_values={'operation':'chat','status':'success'});db.add(trace);db.commit();trace_id=trace.id
    url='/api/administration/traces/'+trace_id+'/export'
    assert client.post(url,json={'allow_external_processing':True}).status_code==403
    with client.app.state.sessions() as db:db.scalar(select(User)).role='admin';db.commit()
    monkeypatch.setenv('CIVICLENS_LANGSMITH_EXPORT','false')
    assert client.post(url,json={'allow_external_processing':True}).status_code==503
    assert client.get('/api/administration/traces').json()[0]['export_error']=='export_failed'
    assert client.get('/api/administration/readiness').json()['schema_version']==13


@pytest.mark.parametrize('field,claim',[('summary','There were 500 incidents'),('interpretation','A ninety percent improvement'),('recommendations','Hire two hundred workers'),('limitations','Only Ⅳ cases were reviewed')])
def test_report_rejects_numeric_claims_in_prose(field,claim):
    from app.administration.intelligence import validate_report
    content={'summary':'Qualitative summary','findings':[{'metric':'incidents.total','value':3,'interpretation':'Recorded incident count'}],'recommendations':[],'limitations':['Counts do not establish causes']}
    if field=='interpretation':content['findings'][0]['interpretation']=claim
    elif field in ('recommendations','limitations'):content[field]=[claim]
    else:content[field]=claim
    with pytest.raises(ValueError):validate_report(content,{'metrics':{'incidents.total':3}})


def test_stale_generation_requires_explicit_recovery_without_recalling_provider(client):
    from datetime import datetime,timezone,timedelta
    from sqlalchemy import select
    from app.models import User
    from app.administration.models import AdministrativeReport
    with client.app.state.sessions() as db:
        user=db.scalar(select(User));user.role='admin'
        item=AdministrativeReport(created_by=user.id,request_key=str(uuid4()),request_hash='test',snapshot={},snapshot_hash='test',provider='groq',model='test-only',status='running',created_at=(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat())
        db.add(item);db.commit();identifier=item.id
    url='/api/administration/recover-stale'
    preview=client.post(url,json={'apply':False,'reason':'Inspect interrupted test run'})
    assert preview.status_code==200 and preview.json()['eligible']==1
    assert client.get('/api/administration/reports/'+identifier).json()['status']=='running'
    assert client.post(url,json={'apply':True,'reason':'Recover interrupted test run'}).json()['recovered']==1
    item=client.get('/api/administration/reports/'+identifier).json()
    assert item['status']=='failed' and item['error_code']=='interrupted_or_expired'


def test_late_worker_cannot_overwrite_recovered_report(client):
    from sqlalchemy import select
    from sqlalchemy.orm.exc import StaleDataError
    from app.models import User
    from app.administration.models import AdministrativeReport
    with client.app.state.sessions() as db:
        user=db.scalar(select(User))
        item=AdministrativeReport(created_by=user.id,request_key=str(uuid4()),request_hash='test',snapshot={},snapshot_hash='test',provider='groq',model='test-only',status='running')
        db.add(item);db.commit();identifier=item.id
    with client.app.state.sessions() as worker,client.app.state.sessions() as recovery:
        late=worker.get(AdministrativeReport,identifier)
        stale=recovery.get(AdministrativeReport,identifier);stale.status='failed';stale.error_code='interrupted_or_expired';recovery.commit()
        late.status='awaiting_review'
        with pytest.raises(StaleDataError):worker.commit()
        worker.rollback()
    assert client.get('/api/administration/reports/'+identifier).json()['status']=='failed'

def test_crewai_provider_cooldown_survives_http_boundary(client,monkeypatch):
    from app.ai.providers import ProviderError
    from app.ai.settings import AISettings
    report(client)
    client.app.state.ai_settings=AISettings(mode='live',api_key='test-only',chat_model='test-only',
                                           plan_groq_model='openai/gpt-oss-120b')
    def fail(snapshot,provider):
        assert provider.settings.chat_model=='openai/gpt-oss-120b'
        raise ProviderError('rate_limited',retry_after=24)
    monkeypatch.setattr('app.administration.routes.run_crew',fail)
    attempt=client.post('/api/administration/reports',json=report_payload(),headers={'Idempotency-Key':str(uuid4())})
    assert attempt.status_code==429
    assert attempt.headers['Retry-After']=='24'
    detail=attempt.json()['detail']
    assert detail['code']=='rate_limited' and detail['retry_after_seconds']==24
    saved=client.get('/api/administration/reports/'+detail['report_id']).json()
    assert saved['status']=='failed' and saved['error_code']=='rate_limited'

def test_crew_report_parser_accepts_executor_wrapper_but_requires_exact_metrics():
    from app.administration.intelligence import InvalidCrewReport,parse_crew_report,validate_report
    raw='Final Answer: '+chr(96)*3+'json\n{"summary":"Recorded incidents","findings":[{"metric":"incidents.total","value":3,"interpretation":"Reports were recorded"}],"recommendations":[],"limitations":["Window limited"]}\n'+chr(96)*3
    parsed=parse_crew_report(raw)
    assert validate_report(parsed,{'metrics':{'incidents.total':3}})['findings'][0]['value']==3
    with pytest.raises(InvalidCrewReport) as error:
        validate_report(parsed,{'metrics':{'incidents.total':4}})
    assert error.value.code=='report_metric_mismatch'


@pytest.mark.parametrize('mode',['recover','bad_count','no_usable_prose'])
def test_corrected_report_only_omits_numeric_prose(mode):
    from app.administration.intelligence import InvalidCrewReport,validate_report

    snapshot={'metrics':{'incidents.total':3}}
    content={
        'summary':'Three incidents were recorded.',
        'findings':[{'metric':'incidents.total','value':3,'interpretation':'3 recorded incidents.'}],
        'recommendations':['Check incident records.','Increase staffing by 50%.'],
        'limitations':['Statuses may change after capture.','The first day is included.'],
    }
    if mode=='bad_count':
        content['findings'][0]['value']=4
        with pytest.raises(InvalidCrewReport,match='exact metric keys'):
            validate_report(content,snapshot,omit_numeric_prose=True)
    elif mode=='no_usable_prose':
        content['recommendations']=['Increase staffing by 50%.']
        content['limitations']=['The first day is included.']
        with pytest.raises(InvalidCrewReport,match='Numeric claims'):
            validate_report(content,snapshot,omit_numeric_prose=True)
    else:
        result=validate_report(content,snapshot,omit_numeric_prose=True)
        assert result['summary']=='The findings show recorded activity for the selected reporting period.'
        assert result['findings']==[{'metric':'incidents.total','value':3,
                                     'interpretation':'The value is the recorded count for this metric.'}]
        assert result['recommendations']==['Check incident records.']
        assert result['limitations']==['Statuses may change after capture.']
