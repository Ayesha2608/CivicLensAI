from sqlalchemy import String,Text,Integer,Boolean,JSON,ForeignKey,UniqueConstraint
from sqlalchemy.orm import Mapped,mapped_column
from ..models import Base,uid,now

class KnowledgeDocument(Base):
    __tablename__='knowledge_documents'
    __table_args__=(UniqueConstraint('source_url','revision','jurisdiction',name='uq_knowledge_revision'),)
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    title: Mapped[str]=mapped_column(String(200))
    source_url: Mapped[str]=mapped_column(String(1000))
    revision: Mapped[str]=mapped_column(String(120))
    jurisdiction: Mapped[str]=mapped_column(String(120),index=True)
    category: Mapped[str | None]=mapped_column(String(24),nullable=True)
    publisher: Mapped[str | None]=mapped_column(String(200),nullable=True)
    page: Mapped[int | None]=mapped_column(Integer,nullable=True)
    content_hash: Mapped[str]=mapped_column(String(64))
    text: Mapped[str]=mapped_column(Text)
    active: Mapped[bool]=mapped_column(Boolean,default=True)
    index_status: Mapped[str]=mapped_column(String(24),default='pending')
    created_by: Mapped[str]=mapped_column(ForeignKey('users.id'))
    created_at: Mapped[str]=mapped_column(String(40),default=now)
    version: Mapped[int]=mapped_column(Integer,default=1)
    __mapper_args__={'version_id_col':version}

class KnowledgeChunk(Base):
    __tablename__='knowledge_chunks'
    id: Mapped[str]=mapped_column(String(64),primary_key=True)
    document_id: Mapped[str]=mapped_column(ForeignKey('knowledge_documents.id'),index=True)
    start: Mapped[int]=mapped_column(Integer)
    end: Mapped[int]=mapped_column(Integer)
    text: Mapped[str]=mapped_column(Text)

class GuidanceCandidate(Base):
    __tablename__='guidance_candidates'
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    created_by: Mapped[str]=mapped_column(ForeignKey('users.id'),index=True)
    expires_at: Mapped[int]=mapped_column(Integer,index=True)
    document: Mapped[dict]=mapped_column(JSON)

class AssessmentRun(Base):
    __tablename__='assessment_runs'
    __table_args__=(UniqueConstraint('created_by','request_key',name='uq_assessment_request'),)
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    incident_id: Mapped[str]=mapped_column(ForeignKey('incidents.id'),index=True)
    created_by: Mapped[str]=mapped_column(ForeignKey('users.id'))
    request_key: Mapped[str]=mapped_column(String(36))
    request_hash: Mapped[str]=mapped_column(String(64))
    incident_version: Mapped[int]=mapped_column(Integer)
    jurisdiction: Mapped[str]=mapped_column(String(120))
    provider: Mapped[str]=mapped_column(String(24))
    model: Mapped[str]=mapped_column(String(200))
    status: Mapped[str]=mapped_column(String(32),default='running',index=True)
    result: Mapped[dict | None]=mapped_column(JSON,nullable=True)
    media_ids: Mapped[list]=mapped_column(JSON,default=list)
    usage: Mapped[list]=mapped_column(JSON,default=list)
    error_code: Mapped[str | None]=mapped_column(String(80),nullable=True)
    reviewer_id: Mapped[str | None]=mapped_column(ForeignKey('users.id'),nullable=True)
    review_note: Mapped[str | None]=mapped_column(String(2000),nullable=True)
    created_at: Mapped[str]=mapped_column(String(40),default=now)
    reviewed_at: Mapped[str | None]=mapped_column(String(40),nullable=True)
    version: Mapped[int]=mapped_column(Integer,default=1)
    __mapper_args__={'version_id_col':version}

class MediaAnalysis(Base):
    __tablename__='media_analyses'
    __table_args__=(UniqueConstraint('created_by','request_key',name='uq_media_request'),)
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    evidence_id: Mapped[str]=mapped_column(ForeignKey('evidence.id'),index=True)
    created_by: Mapped[str]=mapped_column(ForeignKey('users.id'))
    request_key: Mapped[str]=mapped_column(String(36))
    request_hash: Mapped[str]=mapped_column(String(64))
    provider: Mapped[str]=mapped_column(String(24))
    model: Mapped[str]=mapped_column(String(200))
    kind: Mapped[str]=mapped_column(String(16))
    status: Mapped[str]=mapped_column(String(32),default='awaiting_review')
    output: Mapped[dict]=mapped_column(JSON)
    error_code: Mapped[str | None]=mapped_column(String(80),nullable=True)
    usage: Mapped[dict]=mapped_column(JSON,default=dict)
    created_at: Mapped[str]=mapped_column(String(40),default=now)
    reviewer_id: Mapped[str | None]=mapped_column(ForeignKey('users.id'),nullable=True)
    review_note: Mapped[str | None]=mapped_column(String(2000),nullable=True)
    version: Mapped[int]=mapped_column(Integer,default=1)
    __mapper_args__={'version_id_col':version}
