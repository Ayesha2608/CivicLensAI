"""Provider-neutral ports. Named live technologies are adapter targets, not connected services."""
from typing import Protocol, Literal
from pydantic import BaseModel, Field

class Citation(BaseModel):
    source_id: str
    excerpt: str
    revision: str

class Assessment(BaseModel):
    mode: Literal['live']
    category: str
    priority: Literal['unassessed','low','medium','high']
    explanation: str
    citations: list[Citation] = Field(default_factory=list)
    requires_human_review: bool = True
    trace_id: str

class LangChainExtractor(Protocol):
    def extract(self, text: str) -> dict: ...

class ChromaRetriever(Protocol):
    def retrieve(self, query: str, jurisdiction: str, limit: int = 5) -> list[Citation]: ...

class LangGraphAssessment(Protocol):
    def assess(self, text: str, incident_id: str) -> Assessment: ...

class CrewAIAdministrativeIntelligence(Protocol):
    def summarize(self, counts: dict[str, int]) -> dict: ...

class LangSmithObserver(Protocol):
    def record(self, trace_id: str, event: str, metadata: dict) -> None: ...

class MultimodalInterpreter(Protocol):
    def transcribe(self, storage_key: str) -> str: ...
    def inspect_image(self, storage_key: str) -> dict: ...
