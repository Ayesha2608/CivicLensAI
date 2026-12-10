from types import SimpleNamespace

from app.ai import automatic_guidance, routes
from app.ai.settings import AISettings


def test_web_timeout_falls_back_to_pdf_before_assessment(monkeypatch):
    events = []
    monkeypatch.setenv('CIVICLENS_AUTOMATIC_GUIDANCE', 'true')
    def retrieve(*args, **kwargs):
        assert kwargs['source_ids'] == {'curated PDF'}
        return ['indexed PDF']

    index = SimpleNamespace(retrieve=retrieve)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(sessions=None)))
    monkeypatch.setattr(routes, 'index_for', lambda _: index)
    monkeypatch.setattr(routes, 'live', lambda _: AISettings())
    monkeypatch.setattr(routes, 'recorder', lambda _: None)

    def web(*args):
        events.append('web')
        return []

    def pdf(*args):
        events.append('pdf')
        return ['curated PDF']

    def save(db, index, documents):
        return set(documents)

    def execute(retrieve, observation, scope, **kwargs):
        events.append('assessment')
        assert retrieve(observation, scope) == ['indexed PDF']
        return {'draft': {'explanation':'Fixture'}, 'usage': [], 'jurisdiction': scope}

    monkeypatch.setattr(automatic_guidance, 'live_documents', web)
    monkeypatch.setattr(automatic_guidance, 'pdf_documents', pdf)
    monkeypatch.setattr(automatic_guidance, 'index_documents', save)
    monkeypatch.setattr(routes, 'build_graph', lambda retrieve, provider: retrieve)
    monkeypatch.setattr(routes, 'execute_graph', execute)
    routes.run_graph(request, None, '{"title":"Damaged flyover"}', 'Pakistan')
    assert events == ['web', 'pdf', 'assessment']

def test_city_reference_never_supports_local_priority_or_repairs():
    from app.ai.providers import ProviderResult
    from app.ai.workflow import AssessmentNodes

    passage = 'Inspectors should document pavement cracking and uneven surfaces.'
    source = {
        'id':'chunk', 'text':passage, 'source_id':'document',
        'title':'City inspection guide', 'source_url':'https://example.test/guide.pdf#page=4',
        'revision':'fixture', 'start':0, 'end':len(passage),
        'jurisdiction':'Islamabad', 'page':4, 'reference_only':True,
    }
    def draft(messages,*,schema):
        return ProviderResult({
            'category':'roads','priority':'high',
            'explanation':'Document visible pavement cracking during a qualified inspection.',
            'citations':[{'chunk_id':'chunk','quote':passage}],
        },{})
    result=AssessmentNodes(None,draft).draft_node({
        'observation':'Road report in Karachi','chunks':[source],
        'evaluation':{'scope':'technical','supports_priority':True,'supports_repairs':True},
    })['draft']
    assert result['reference_only']
    assert result['priority']=='unassessed'
    assert not result['supports_priority'] and not result['supports_repairs']
    assert result['citations'][0]['jurisdiction']=='Islamabad'
    assert result['explanation'].startswith('General reference from Islamabad.')


def test_unverifiable_citation_does_not_stop_inspection_fallback(monkeypatch):
    from app.ai.workflow import DraftError

    monkeypatch.setenv('CIVICLENS_AUTOMATIC_GUIDANCE','false')
    request=SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(sessions=None)))
    monkeypatch.setattr(routes,'index_for',lambda _: SimpleNamespace())
    monkeypatch.setattr(routes,'live',lambda _: AISettings())
    monkeypatch.setattr(routes,'recorder',lambda _: None)
    monkeypatch.setattr(routes,'build_graph',lambda *args: None)
    def fail(*args,**kwargs):
        raise DraftError('invalid_assessment_citation','Quote did not match')
    monkeypatch.setattr(routes,'execute_graph',fail)

    result=routes.run_graph(request,None,'Report of road damage','Pakistan')
    assert not result.get('draft')
    assert 'did not match' in result['evaluation']['reason']
    assert 'inspection-only' in result['evaluation']['reason']
