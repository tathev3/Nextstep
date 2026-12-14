import os
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, Boolean, UniqueConstraint, LargeBinary, JSON, create_engine, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

engine = create_engine(os.environ['DATABASE_URL'], pool_pre_ping=True)
SessionLocal = sessionmaker(engine)


class Base(DeclarativeBase):
    pass


class Job(Base):
    __tablename__ = 'jobs'
    id: Mapped[int] = mapped_column(primary_key=True)
    employer_id: Mapped[int] = mapped_column(index=True)
    company: Mapped[str] = mapped_column(String(100))
    title: Mapped[str] = mapped_column(String(120))
    location: Mapped[str] = mapped_column(String(120))
    mode: Mapped[str] = mapped_column(String(20))
    type: Mapped[str] = mapped_column(String(20))
    level: Mapped[str] = mapped_column(String(20))
    salary: Mapped[str] = mapped_column(String(80), default='Not specified')
    description: Mapped[str] = mapped_column(Text)
    skills: Mapped[str] = mapped_column(String(300), default='')
    is_open: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Application(Base):
    __tablename__ = 'applications'
    __table_args__ = (
        UniqueConstraint('job_id', 'seeker_id'),
        CheckConstraint("stage IN ('Applied', 'Reviewing', 'Interview', 'Offer', 'Rejected')"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey('jobs.id', ondelete='CASCADE'), index=True)
    seeker_id: Mapped[int] = mapped_column(index=True)
    candidate_name: Mapped[str] = mapped_column(String(100))
    candidate_email: Mapped[str] = mapped_column(String(254))
    stage: Mapped[str] = mapped_column(String(20), default='Applied')
    note: Mapped[str] = mapped_column(Text, default='')
    cv: Mapped[bytes] = mapped_column(LargeBinary)
    interview_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def get_db():
    with SessionLocal() as db:
        yield db


class OutboxEvent(Base):
    __tablename__ = 'outbox_events'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
