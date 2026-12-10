import json
import pytest


def test_actual_crewai_executes_both_tasks_without_network(tmp_path,monkeypatch):
    monkeypatch.setenv('OTEL_SDK_DISABLED','true')
    monkeypatch.setenv('CREWAI_TELEMETRY_DISABLED','true')
    monkeypatch.setenv('CREWAI_TRACING_ENABLED','false')
    monkeypatch.setenv('CREWAI_STORAGE_DIR',str(tmp_path/'crew'))
    pytest.importorskip('crewai',reason='Optional CrewAI runtime is not installed')
    from app.administration.intelligence import run_crew
    from app.ai.providers import ProviderResult
    from app.ai.settings import AISettings
    class IsolatedTestProvider:
        settings=AISettings(chat_model='test-only')
        calls=0
        def chat(self,messages,schema=None):
            self.calls+=1
            assert all(set(message)=={'role','content'} for message in messages)
            assert schema['properties']['findings']['maxItems']==16
            return ProviderResult({'summary':'Isolated runtime test','findings':[{'metric':'incidents.total','value':1,'interpretation':'Recorded test incident'}],'recommendations':[],'limitations':['Test-only content']},{})
    provider=IsolatedTestProvider()
    result=run_crew({'metrics':{'incidents.total':1}},provider)
    assert result['findings'][0]['value']==1 and provider.calls==2


def test_report_correction_is_bounded_and_still_validates(tmp_path,monkeypatch):
    monkeypatch.setenv('CREWAI_STORAGE_DIR',str(tmp_path/'crew'))
    pytest.importorskip('crewai')
    from app.administration.intelligence import run_crew
    from app.ai.providers import ProviderResult
    from app.ai.settings import AISettings
    class Provider:
        settings=AISettings(chat_model='test-only')
        calls=0
        repair=True
        def chat(self,messages,schema=None):
            self.calls+=1
            return ProviderResult({'summary':'No recorded activity' if self.repair and self.calls==3 else 'Zero incidents recorded',
                'findings':[{'metric':'incidents.total','value':0,'interpretation':'Recorded activity'}],
                'recommendations':[],'limitations':['Counts do not establish causes']},{})
    provider=Provider()
    assert run_crew({'metrics':{'incidents.total':0}},provider)['summary']=='No recorded activity'
    assert provider.calls==3
    provider=Provider();provider.repair=False
    result=run_crew({'metrics':{'incidents.total':0}},provider)
    assert result['summary']=='The findings show recorded activity for the selected reporting period.'
    assert result['findings'][0]['value']==0
    assert result['limitations']==['Counts do not establish causes']
    assert provider.calls==3
