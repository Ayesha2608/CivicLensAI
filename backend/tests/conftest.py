import pytest


@pytest.fixture(autouse=True)
def isolate_provider_environment(monkeypatch):
    """Unit tests must never inherit a developer's live provider configuration."""
    monkeypatch.setenv('AI_MODE','disabled')
    monkeypatch.setenv('KNOWLEDGE_RETRIEVAL','lexical')
    for name in ('GROQ_API_KEY','HF_TOKEN','LANGSMITH_API_KEY','LANGSMITH_PROJECT'):
        monkeypatch.delenv(name,raising=False)
