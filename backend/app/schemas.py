from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

Source = Literal['citizen','inspection']
Status = Literal['submitted','triaged','approved','assigned','in_progress','resolved','rejected']

class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')

class IncidentFields(Input):
    title: str = Field(min_length=3, max_length=160)
    description: str = Field(min_length=5, max_length=10000)
    source: Source
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    location_description: str | None = Field(default=None,min_length=3,max_length=300)


class IncidentCreate(IncidentFields):
    location_confirmed: bool = False

    @model_validator(mode='after')
    def validate_location(self):
        if (self.latitude is None)!=(self.longitude is None):
            raise ValueError('Provide both coordinates or a street or landmark.')
        if self.latitude is None and (self.source=='inspection' or self.location_confirmed or not self.location_description):
            raise ValueError('Choose a map location or enter a street or landmark for a citizen report.')
        return self

class Transition(Input):
    status: Status
    reason: str = Field(min_length=3, max_length=1000)
    version: int = Field(ge=1)
    assignee: str | None = Field(default=None, min_length=1, max_length=120)


class LocationVerification(Input):
    latitude: float = Field(ge=-90,le=90,allow_inf_nan=False)
    longitude: float = Field(ge=-180,le=180,allow_inf_nan=False)
    reason: str = Field(min_length=3,max_length=1000)
    version: int = Field(ge=1)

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

class IncidentOut(IncidentFields, ORMOutput):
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

class IncidentDetailOut(IncidentOut):
    work_ready_to_close: bool


class IncidentPage(BaseModel):
    items: list[IncidentOut]
    total: int
    offset: int
    limit: int
