"""CRM tables. The api role reaches these and nothing in the vault schema."""

import datetime as dt
import uuid

from sqlalchemy import ARRAY, BigInteger, DateTime, ForeignKey, MetaData, Text, Uuid, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from .settings import database_url

COURSES = ("B.Tech CSE", "B.Tech ECE", "BBA", "B.Com", "MBA", "B.Sc Data Science")
LANGUAGES = ("English", "Hindi", "Kannada", "Tamil", "Malayalam", "Bengali")
STAGES = ("New", "Contacted", "Qualified", "Counselling", "Applied", "Confirmed", "Lost")
CLOSED = ("Confirmed", "Lost")
CHANNELS = ("call", "whatsapp", "sms", "email", "webchat", "video", "walkin")


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def make_engine(user: str, password: str):
    # hide_parameters: a database error must never print the values it was given.
    return create_engine(database_url(user, password), hide_parameters=True, pool_pre_ping=True)


class Base(DeclarativeBase):
    metadata = MetaData(schema="crm")
    type_annotation_map = {dt.datetime: DateTime(timezone=True), dict: JSONB, list[str]: ARRAY(Text), list[uuid.UUID]: ARRAY(Uuid)}


class Team(Base):
    __tablename__ = "teams"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str]


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    username: Mapped[str]
    name: Mapped[str]
    role: Mapped[str]
    team_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(Team.id))
    password_hash: Mapped[str]
    active: Mapped[bool] = mapped_column(default=True)
    courses: Mapped[list[str]] = mapped_column(default=list)  # The first one is the main course.
    languages: Mapped[list[str]] = mapped_column(default=list)
    on_shift: Mapped[bool] = mapped_column(default=True)
    capacity: Mapped[int] = mapped_column(default=25)


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str]
    fingerprint: Mapped[str]
    status: Mapped[str] = mapped_column(default="pending")
    created_at: Mapped[dt.datetime] = mapped_column(default=now)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))


class StaffSession(Base):
    __tablename__ = "sessions"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[str]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Device.id))
    created_at: Mapped[dt.datetime] = mapped_column(default=now)
    expires_at: Mapped[dt.datetime]
    ended_at: Mapped[dt.datetime | None]
    locked_at: Mapped[dt.datetime | None]
    lock_reason: Mapped[str | None]
    user: Mapped[User] = relationship(lazy="joined")
    device: Mapped[Device] = relationship(lazy="joined")


class Student(Base):
    __tablename__ = "students"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str]
    course: Mapped[str]
    language: Mapped[str] = mapped_column(default="English")
    phone_masked: Mapped[str | None]
    email_masked: Mapped[str | None]
    is_minor: Mapped[bool] = mapped_column(default=False)
    guardian_consent: Mapped[bool] = mapped_column(default=False)
    is_synthetic: Mapped[bool] = mapped_column(default=False)
    is_provisional: Mapped[bool] = mapped_column(default=False)  # Nothing has proved the contact yet.
    merged_into: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("crm.students.id"))
    delete_after: Mapped[dt.datetime | None]
    created_at: Mapped[dt.datetime] = mapped_column(default=now)


class Assignment(Base):
    __tablename__ = "assignments"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Student.id))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    reason: Mapped[str]
    created_at: Mapped[dt.datetime] = mapped_column(default=now)
    ended_at: Mapped[dt.datetime | None]


class Lead(Base):
    __tablename__ = "leads"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Student.id))
    stage: Mapped[str] = mapped_column(default="New")
    source: Mapped[str]
    deadline: Mapped[dt.date | None]
    application: Mapped[str] = mapped_column(default="not_started")
    created_at: Mapped[dt.datetime] = mapped_column(default=now)


class PipelineEvent(Base):
    __tablename__ = "pipeline_events"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Lead.id))
    from_stage: Mapped[str | None]
    to_stage: Mapped[str]
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    reason: Mapped[str | None]
    at: Mapped[dt.datetime] = mapped_column(default=now)


class ChatSession(Base):
    __tablename__ = "chat_sessions"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Student.id))
    token_hash: Mapped[str]
    created_at: Mapped[dt.datetime] = mapped_column(default=now)
    expires_at: Mapped[dt.datetime]


class Communication(Base):
    """One item on a student's timeline, whichever channel it came from. The content is always redacted."""
    __tablename__ = "communication_events"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Student.id))
    channel: Mapped[str]
    direction: Mapped[str]
    type: Mapped[str]
    content: Mapped[str]
    at: Mapped[dt.datetime] = mapped_column(default=now)
    provider: Mapped[str]
    provider_event_id: Mapped[str]
    status: Mapped[str]
    is_simulated: Mapped[bool] = mapped_column(default=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    chat_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(ChatSession.id))


class CallSession(Base):
    __tablename__ = "call_sessions"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Student.id))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Communication.id))
    kind: Mapped[str]
    room: Mapped[str]
    link_hash: Mapped[str]
    expires_at: Mapped[dt.datetime]
    used_at: Mapped[dt.datetime | None]
    joined_at: Mapped[dt.datetime | None]
    ended_at: Mapped[dt.datetime | None]
    created_at: Mapped[dt.datetime] = mapped_column(default=now)


class FollowUp(Base):
    __tablename__ = "followups"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Student.id))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    what: Mapped[str]
    due_at: Mapped[dt.datetime]
    promised: Mapped[bool] = mapped_column(default=False)
    source_event_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(Communication.id))
    done_at: Mapped[dt.datetime | None]
    created_at: Mapped[dt.datetime] = mapped_column(default=now)


class Consent(Base):
    """The newest row for a channel is the one that counts."""
    __tablename__ = "consent_records"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Student.id))
    channel: Mapped[str]
    granted: Mapped[bool]
    source: Mapped[str]
    at: Mapped[dt.datetime] = mapped_column(default=now)


class MatchReview(Base):
    """A new lead that shares a contact with someone already here. A person decides."""
    __tablename__ = "match_reviews"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Student.id))
    candidate_ids: Mapped[list[uuid.UUID]]
    status: Mapped[str] = mapped_column(default="open")
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    created_at: Mapped[dt.datetime] = mapped_column(default=now)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    at: Mapped[dt.datetime]
    user_id: Mapped[uuid.UUID | None]
    device_id: Mapped[uuid.UUID | None]
    session_id: Mapped[uuid.UUID | None]
    student_id: Mapped[uuid.UUID | None]
    action: Mapped[str]
    decision: Mapped[str]
    reason: Mapped[str]
    ip: Mapped[str]
    details: Mapped[dict]
    prev_hash: Mapped[str]
    hash: Mapped[str]


class Recovery(Base):
    __tablename__ = "recoveries"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Student.id))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    score: Mapped[int]
    at: Mapped[dt.datetime] = mapped_column(default=now)


class Brief(Base):
    __tablename__ = "ai_briefs"
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Student.id), primary_key=True)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Communication.id))
    content: Mapped[dict]
    made_at: Mapped[dt.datetime] = mapped_column(default=now)


class SecurityAlert(Base):
    __tablename__ = "security_alerts"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    score: Mapped[int]
    signals: Mapped[list[str]]
    locked: Mapped[bool]
    at: Mapped[dt.datetime] = mapped_column(default=now)
    closed_at: Mapped[dt.datetime | None]
    closed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(User.id))
    closed_reason: Mapped[str | None]


class CostAssumption(Base):
    __tablename__ = "cost_assumptions"
    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[float]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(User.id))
    at: Mapped[dt.datetime] = mapped_column(default=now)
