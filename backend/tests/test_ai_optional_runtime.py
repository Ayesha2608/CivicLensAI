import pytest

def test_chroma_actual_persistence_and_jurisdiction_filter(tmp_path):
    pytest.importorskip('chromadb',reason='Chroma unavailable; package download blocked in this environment')
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.migrate import migrate
    from app.models import User
    from app.ai.models import KnowledgeDocument,KnowledgeChunk
    from app.ai.knowledge import ChromaKnowledge
    engine=create_engine(f"sqlite:///{tmp_path/'knowledge.db'}");migrate(engine)
    with Session(engine) as db:
        user=User(username='isolated-runtime-fixture',password_hash='not-a-login',role='admin');db.add(user);db.flush()
        document=KnowledgeDocument(title='Runtime fixture',source_url='https://example.org/test',revision='test',jurisdiction='test-scope',text='Isolated lexical road test passage',content_hash='test',created_by=user.id,index_status='indexed')
        db.add(document);db.flush();db.add(KnowledgeChunk(id=document.id+':0',document_id=document.id,start=0,end=len(document.text),text=document.text));db.commit()
        index=ChromaKnowledge(str(tmp_path/'chroma'));index.index(db,document)
        assert index.retrieve(db,'road','test-scope')[0]['source_id']==document.id
        assert index.retrieve(db,'road','another-scope')==[]
        document.active=False;db.commit()
        assert index.retrieve(db,'road','test-scope')==[]
    engine.dispose()

def test_langgraph_actual_execution_without_evidence_stops():
    pytest.importorskip('langgraph',reason='LangGraph unavailable; package download blocked in this environment')
    pytest.importorskip('langchain_core')
    from app.ai.workflow import build_graph,execute_graph
    class MustNotCall:
        def chat(self,messages):raise AssertionError('No model call when evidence is absent')
    graph=build_graph(lambda *_:[],MustNotCall())
    result=execute_graph(graph,'Isolated test observation','test-scope')
    assert result['attempts']==1 and 'draft' not in result
