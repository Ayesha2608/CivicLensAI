from typing import Literal
from uuid import UUID
from pydantic import Field,HttpUrl
from ..schemas import Input,ORMOutput

class KnowledgeCreate(Input):
    category: Literal['roads','drainage','waste','lighting','other'] | None=None
    publisher: str | None=Field(default=None,max_length=200)
    page: int | None=Field(default=None,ge=1)
    title: str=Field(min_length=3,max_length=200)
    source_url: HttpUrl=Field(max_length=1000)
    revision: str=Field(min_length=1,max_length=120)
    jurisdiction: str=Field(min_length=2,max_length=120)
    text: str=Field(min_length=100,max_length=40000)

class KnowledgeOut(ORMOutput):
    category: str | None=None
    publisher: str | None=None
    page: int | None=None
    id: str
    title: str
    source_url: str
    revision: str
    jurisdiction: str
    active: bool
    index_status: str
    created_at: str

class AssessRequest(Input):
    jurisdiction: str=Field(min_length=2,max_length=120)
    version: int=Field(ge=1)
    allow_external_processing: Literal[True]
    media_ids: list[UUID]=Field(default_factory=list,max_length=5)

class Consent(Input):
    allow_external_processing: Literal[True]

class Review(Input):
    decision: Literal['approve','reject']
    reason: str=Field(min_length=3,max_length=2000)
    version: int=Field(ge=1)

class RunOut(ORMOutput):
    id: str
    incident_id: str
    incident_version: int
    jurisdiction: str
    provider: str
    model: str
    status: str
    result: dict | None
    media_ids: list
    usage: list
    error_code: str | None
    reviewer_id: str | None
    review_note: str | None
    created_at: str
    reviewed_at: str | None
    version: int

class MediaOut(ORMOutput):
    id: str
    evidence_id: str
    provider: str
    model: str
    kind: str
    status: str
    output: dict
    error_code: str | None
    usage: dict
    created_at: str
    reviewer_id: str | None
    review_note: str | None
    version: int

class VisionOutput(Input):
    summary: str=Field(min_length=5,max_length=5000)
    limitations: list[str]=Field(min_length=1,max_length=10)
