from sqlalchemy import String,Text,Float,Integer,ForeignKey,UniqueConstraint,CheckConstraint,JSON
from sqlalchemy.orm import Mapped,mapped_column,relationship
from .models import Base,User,uid,now

class StaffAssignmentProfile(Base):
    __tablename__='staff_assignment_profiles'
    __table_args__=(CheckConstraint('max_open_orders BETWEEN 0 AND 100'),)
    user_id: Mapped[str]=mapped_column(ForeignKey('users.id'),primary_key=True)
    specialties: Mapped[list[str]]=mapped_column(JSON)
    available: Mapped[bool]=mapped_column(default=False)
    max_open_orders: Mapped[int]=mapped_column(Integer,default=0)

class InspectionBatch(Base):
    __tablename__='inspection_batches'
    __table_args__=(UniqueConstraint('created_by','idempotency_key',name='uq_inspection_request'),)
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    created_by: Mapped[str]=mapped_column(ForeignKey('users.id'))
    idempotency_key: Mapped[str]=mapped_column(String(36))
    request_digest: Mapped[str]=mapped_column(String(64))
    created_at: Mapped[str]=mapped_column(String(40),default=now)
    items: Mapped[list['Inspection']]=relationship(order_by='Inspection.position')

class Inspection(Base):
    __tablename__='inspections'
    __table_args__=(CheckConstraint('latitude BETWEEN -90 AND 90'),CheckConstraint('longitude BETWEEN -180 AND 180'))
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    batch_id: Mapped[str]=mapped_column(ForeignKey('inspection_batches.id'),index=True)
    position: Mapped[int]=mapped_column(Integer)
    incident_id: Mapped[str | None]=mapped_column(ForeignKey('incidents.id'),nullable=True,index=True)
    inspector_id: Mapped[str]=mapped_column(ForeignKey('users.id'))
    title: Mapped[str]=mapped_column(String(160))
    findings: Mapped[str]=mapped_column(Text)
    latitude: Mapped[float]=mapped_column(Float)
    longitude: Mapped[float]=mapped_column(Float)
    observed_at: Mapped[str]=mapped_column(String(40),index=True)
    condition: Mapped[str]=mapped_column(String(32))
    category: Mapped[str]=mapped_column(String(24))
    created_at: Mapped[str]=mapped_column(String(40),default=now)

WORK_SUPPORT_REQUESTED='work_support_requested'


class WorkOrder(Base):
    __tablename__='work_orders'
    __table_args__=(CheckConstraint("status IN ('planned','in_progress','completed','cancelled')"),)
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    incident_id: Mapped[str]=mapped_column(ForeignKey('incidents.id'),index=True)
    title: Mapped[str]=mapped_column(String(160))
    instructions: Mapped[str]=mapped_column(Text)
    assignee_id: Mapped[str | None]=mapped_column(ForeignKey('users.id'),index=True)
    created_by: Mapped[str]=mapped_column(ForeignKey('users.id'))
    status: Mapped[str]=mapped_column(String(24),default='planned',index=True)
    due_at: Mapped[str | None]=mapped_column(String(40),nullable=True,index=True)
    created_at: Mapped[str]=mapped_column(String(40),default=now)
    version: Mapped[int]=mapped_column(Integer,default=1)
    __mapper_args__={'version_id_col':version}
    events: Mapped[list['WorkEvent']]=relationship(order_by='WorkEvent.created_at',cascade='all, delete-orphan')
    assignee: Mapped[User | None]=relationship(foreign_keys=[assignee_id],lazy='selectin')

    @property
    def assignee_username(self):
        return self.assignee.username if self.assignee else None

class WorkEvent(Base):
    __tablename__='work_events'
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    work_order_id: Mapped[str]=mapped_column(ForeignKey('work_orders.id'),index=True)
    actor_id: Mapped[str]=mapped_column(ForeignKey('users.id'))
    status: Mapped[str]=mapped_column(String(24))
    note: Mapped[str]=mapped_column(String(2000))
    previous_assignee_id: Mapped[str | None]=mapped_column(ForeignKey('users.id'),nullable=True)
    assignee_id: Mapped[str | None]=mapped_column(ForeignKey('users.id'))
    created_at: Mapped[str]=mapped_column(String(40),default=now)

class DuplicateReview(Base):
    __tablename__='duplicate_reviews'
    __table_args__=(CheckConstraint('incident_id != candidate_id'),CheckConstraint("decision IN ('confirmed','distinct')"))
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    incident_id: Mapped[str]=mapped_column(ForeignKey('incidents.id'),index=True)
    candidate_id: Mapped[str]=mapped_column(ForeignKey('incidents.id'),index=True)
    reviewer_id: Mapped[str]=mapped_column(ForeignKey('users.id'))
    decision: Mapped[str]=mapped_column(String(16))
    reason: Mapped[str]=mapped_column(String(2000))
    created_at: Mapped[str]=mapped_column(String(40),default=now)
