from datetime import datetime,timezone
from typing import Literal
from uuid import UUID
from pydantic import AwareDatetime,Field,model_validator
from .schemas import Input,ORMOutput,IncidentOut

Category=Literal['unclassified','roads','drainage','waste','lighting','other']
WorkStatus=Literal['planned','in_progress','completed','cancelled']
Condition=Literal['needs_attention','no_issue_found','unable_to_assess']

def utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()

class Observation(Input):
    title: str=Field(min_length=3,max_length=160)
    findings: str=Field(min_length=5,max_length=10000)
    latitude: float=Field(ge=-90,le=90,allow_inf_nan=False)
    longitude: float=Field(ge=-180,le=180,allow_inf_nan=False)
    observed_at: AwareDatetime
    condition: Condition
    category: Category='unclassified'
    incident_id: UUID | None=None
    create_incident: bool=False

    @model_validator(mode='after')
    def validate_observation(self):
        if self.observed_at>datetime.now(timezone.utc):
            raise ValueError('Observation time cannot be in the future')
        if self.create_incident and (self.incident_id or self.condition!='needs_attention'):
            raise ValueError('Only an unlinked observation needing attention can create an incident')
        return self

class BatchCreate(Input):
    items: list[Observation]=Field(min_length=1,max_length=50)

class InspectionOut(ORMOutput):
    id: str
    batch_id: str
    incident_id: str | None
    inspector_id: str
    title: str
    findings: str
    latitude: float
    longitude: float
    observed_at: str
    condition: Condition
    category: Category
    created_at: str

class BatchOut(ORMOutput):
    id: str
    created_by: str
    created_at: str
    items: list[InspectionOut]

class InspectionPage(Input):
    items: list[InspectionOut]
    total: int
    limit: int
    offset: int

class WorkCreate(Input):
    title: str=Field(min_length=3,max_length=160)
    instructions: str=Field(min_length=5,max_length=10000)
    assignee_id: UUID | None=None
    assignment_category: Category | None=None
    due_at: AwareDatetime | None=None

class WorkUpdate(Input):
    status: WorkStatus
    assignee_id: UUID | None=None
    note: str=Field(min_length=3,max_length=2000)
    version: int=Field(ge=1)

class WorkProgress(Input):
    completed: str=Field(min_length=3,max_length=950)
    remaining: str=Field(min_length=3,max_length=950)
    version: int=Field(ge=1)


class WorkSupport(Input):
    kind: Literal['support','staffing']
    note: str=Field(min_length=3,max_length=1900)
    version: int=Field(ge=1)


class WorkEventOut(ORMOutput):
    id: str
    actor_id: str
    status: WorkStatus
    note: str
    previous_assignee_id: str | None
    assignee_id: str | None
    created_at: str

class WorkOut(ORMOutput):
    id: str
    incident_id: str
    title: str
    instructions: str
    assignee_id: str | None
    assignee_username: str | None
    created_by: str
    status: WorkStatus
    due_at: str | None
    created_at: str
    version: int
    events: list[WorkEventOut]

class WorkPage(Input):
    items: list[WorkOut]
    total: int
    limit: int
    offset: int

class Classification(Input):
    category: Category
    reason: str=Field(min_length=3,max_length=2000)
    version: int=Field(ge=1)

class ReviewCreate(Input):
    candidate_id: UUID
    decision: Literal['confirmed','distinct']
    reason: str=Field(min_length=3,max_length=2000)

class ReviewOut(ORMOutput):
    id: str
    incident_id: str
    candidate_id: str
    reviewer_id: str
    decision: Literal['confirmed','distinct']
    reason: str
    created_at: str

class NearbyItem(Input):
    incident: IncidentOut
    distance_m: float

class NearbyPage(Input):
    items: list[NearbyItem]
    total: int
    limit: int
    offset: int
    distance_method: str
