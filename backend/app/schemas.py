from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

Source = Literal['citizen','inspection']
Status = Literal['submitted','triaged','approved','assigned','in_progress','resolved','rejected']

class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')

class IncidentCreate(Input):
    title: str = Field(min_length=3, max_length=160)
    description: str = Field(min_length=5, max_length=10000)
    source: Source
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)

class Transition(Input):
    status: Status
    reason: str = Field(min_length=3, max_length=1000)
    version: int = Field(ge=1)
    assignee: str | None = Field(default=None, min_length=1, max_length=120)

class ORMOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

class EvidenceOut(ORMOutput):
    id: str
    filename: str
    media_type: str
    size: int
    processing_status: str

class EventOut(ORMOutput):
    id: str
    actor_id: str | None
    status: Status
    reason: str
    previous_assignee: str | None
    assignee: str | None
    created_at: str

class IncidentOut(IncidentCreate, ORMOutput):
    location_confidence: str = 'unverified'
    id: str
    status: Status
    category: str
    assignee: str | None
    assessment: dict | None
    created_at: str
    version: int
    events: list[EventOut]
    evidence: list[EvidenceOut]

class IncidentPage(BaseModel):
    items: list[IncidentOut]
    total: int
    offset: int
    limit: int
