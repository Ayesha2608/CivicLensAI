from sqlalchemy import String,Integer,JSON,ForeignKey,UniqueConstraint
from sqlalchemy.orm import Mapped,mapped_column
from ..models import Base,uid,now


class AdministrativeReport(Base):
    __tablename__='administrative_reports'
    __table_args__=(UniqueConstraint('created_by','request_key',name='uq_report_request'),)
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    created_by: Mapped[str]=mapped_column(ForeignKey('users.id'))
    request_key: Mapped[str]=mapped_column(String(36))
    request_hash: Mapped[str]=mapped_column(String(64))
    snapshot: Mapped[dict]=mapped_column(JSON)
    snapshot_hash: Mapped[str]=mapped_column(String(64))
    provider: Mapped[str]=mapped_column(String(24))
    model: Mapped[str]=mapped_column(String(200))
    status: Mapped[str]=mapped_column(String(32),index=True)
    result: Mapped[dict | None]=mapped_column(JSON,nullable=True)
    error_code: Mapped[str | None]=mapped_column(String(80),nullable=True)
    reviewer_id: Mapped[str | None]=mapped_column(ForeignKey('users.id'),nullable=True)
    review_note: Mapped[str | None]=mapped_column(String(2000),nullable=True)
    reviewed_at: Mapped[str | None]=mapped_column(String(40),nullable=True)
    created_at: Mapped[str]=mapped_column(String(40),default=now)
    version: Mapped[int]=mapped_column(Integer,default=1)
    __mapper_args__={'version_id_col':version}


class AITrace(Base):
    __tablename__='ai_traces'
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    metadata_values: Mapped[dict]=mapped_column(JSON)
    created_at: Mapped[str]=mapped_column(String(40),default=now)
    exported_at: Mapped[str | None]=mapped_column(String(40),nullable=True)
    export_error: Mapped[str | None]=mapped_column(String(40),nullable=True)
    version: Mapped[int]=mapped_column(Integer,default=1)
    __mapper_args__={'version_id_col':version}
