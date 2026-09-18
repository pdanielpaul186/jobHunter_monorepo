import enum
from datetime import datetime, timezone
from typing import Optional, List
from uuid import UUID, uuid4

from sqlalchemy import (
    String,
    Text,
    Integer,
    Float,
    Boolean,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    Index,
    Enum as SQLEnum,
    JSON,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from pgvector.sqlalchemy import Vector


def _utcnow() -> datetime:
    """Naive UTC wall-time for TIMESTAMP WITHOUT TIME ZONE columns.

    (Aware datetimes would be converted using the Postgres session
    TimeZone on insert — naive keeps the stored wall-time exactly UTC.
    The API read path attaches +00:00 so clients render system-local.)
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class ApplicationStatus(str, enum.Enum):
    DISCOVERED = "discovered"
    APPLIED = "applied"
    INTERVIEW = "interview"
    OFFERED = "offered"
    REJECTED = "rejected"
    ARCHIVED = "archived"


class ScraperStatus(str, enum.Enum):
    RUNNING = "running"
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"
    FROZEN = "frozen"


class User(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    email: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False, index=True
    )
    name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    resume_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    skills: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    preferences: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    whatsapp_id: Mapped[Optional[str]] = mapped_column(
        String(100), unique=True, nullable=True, index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_scrape_trigger_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, onupdate=_utcnow, nullable=False
    )

    # Relationships
    job_scores: Mapped[List["JobScore"]] = relationship(
        back_populates="user", lazy="dynamic"
    )
    applications: Mapped[List["Application"]] = relationship(
        back_populates="user", lazy="dynamic"
    )
    resume_versions: Mapped[List["ResumeVersion"]] = relationship(
        back_populates="user", lazy="dynamic"
    )
    interview_preps: Mapped[List["InterviewPrep"]] = relationship(
        back_populates="user", lazy="dynamic"
    )


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    source: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    source_job_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    job_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    dedup_key: Mapped[Optional[str]] = mapped_column(
        String(300), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    company: Mapped[str] = mapped_column(String(200), nullable=False)
    location: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    requirements: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    salary_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    salary_max: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    job_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    posted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, nullable=False
    )
    skills_required: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    embedding: Mapped[Optional[List[float]]] = mapped_column(Vector(768), nullable=True)

    __table_args__ = (
        UniqueConstraint("source", "source_job_id", name="uq_job_source_id"),
        Index(
            "idx_jobs_embedding",
            "embedding",
            postgresql_using="ivfflat",
            postgresql_with={"lists": 100},
        ),
        Index("idx_jobs_source_fetched", "source", "fetched_at"),
        Index("idx_jobs_location_posted", "location", "posted_at"),
    )

    # Relationships
    job_scores: Mapped[List["JobScore"]] = relationship(
        back_populates="job", lazy="dynamic"
    )
    applications: Mapped[List["Application"]] = relationship(
        back_populates="job", lazy="dynamic"
    )


class JobScore(Base):
    __tablename__ = "job_scores"

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    score: Mapped[float] = mapped_column(Float, nullable=False)
    matched_skills: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    missing_skills: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    languages_matched: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    language_pass: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    threshold_met: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, index=True
    )
    scored_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, nullable=False
    )

    __table_args__ = (
        UniqueConstraint("user_id", "job_id", name="uq_job_score_user_job"),
        Index("idx_job_scores_user_threshold", "user_id", "threshold_met"),
    )

    # Relationships
    user: Mapped["User"] = relationship(back_populates="job_scores")
    job: Mapped["Job"] = relationship(back_populates="job_scores")


class Application(Base):
    __tablename__ = "applications"

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[ApplicationStatus] = mapped_column(
        SQLEnum(ApplicationStatus),
        default=ApplicationStatus.DISCOVERED,
        nullable=False,
        index=True,
    )
    applied_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    interview_scheduled_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True
    )
    offer_received_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True
    )
    rejected_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    resume_version_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("resume_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    cover_letter: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    auto_discovered: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    duplicate_warning: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, onupdate=_utcnow, nullable=False
    )

    __table_args__ = (
        UniqueConstraint("user_id", "job_id", name="uq_application_user_job"),
        Index("idx_applications_user_status", "user_id", "status"),
    )

    # Relationships
    user: Mapped["User"] = relationship(back_populates="applications")
    job: Mapped["Job"] = relationship(back_populates="applications")
    resume_version: Mapped[Optional["ResumeVersion"]] = relationship(
        foreign_keys=[resume_version_id]
    )
    history: Mapped[List["ApplicationStatusHistory"]] = relationship(
        foreign_keys="[ApplicationStatusHistory.application_id]",
        order_by="ApplicationStatusHistory.changed_at",
        cascade="all, delete-orphan",
        lazy="select",
    )


class ApplicationStatusHistory(Base):
    __tablename__ = "application_status_history"

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    application_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    from_status: Mapped[Optional[ApplicationStatus]] = mapped_column(
        SQLEnum(ApplicationStatus), nullable=True
    )
    to_status: Mapped[ApplicationStatus] = mapped_column(
        SQLEnum(ApplicationStatus), nullable=False, index=True
    )
    changed_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, nullable=False
    )
    changed_by: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("idx_app_history_app_changed", "application_id", "changed_at"),
    )

    application: Mapped["Application"] = relationship(foreign_keys=[application_id])
    user: Mapped[Optional["User"]] = relationship(foreign_keys=[changed_by])


class InviteCode(Base):
    __tablename__ = "invite_codes"

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    code: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, index=True
    )
    created_by: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    max_uses: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    uses: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, nullable=False
    )


class DismissedJob(Base):
    __tablename__ = "dismissed_jobs"

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, nullable=False
    )

    __table_args__ = (
        UniqueConstraint("user_id", "job_id", name="uq_dismissed_user_job"),
    )


class ResumeVersion(Base):
    __tablename__ = "resume_versions"

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    content: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    template_name: Mapped[str] = mapped_column(String(50), nullable=False)
    pdf_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    docx_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    generated_for_job_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, nullable=False
    )

    # Relationships
    user: Mapped["User"] = relationship(back_populates="resume_versions")
    generated_for_job: Mapped[Optional["Job"]] = relationship()


class InterviewPrep(Base):
    __tablename__ = "interview_prep"

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    matched_skills: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    gap_skills: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    learning_resources: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    study_plan: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, onupdate=_utcnow, nullable=False
    )

    __table_args__ = (
        UniqueConstraint("user_id", "job_id", name="uq_interview_prep_user_job"),
    )

    # Relationships
    user: Mapped["User"] = relationship(back_populates="interview_preps")
    job: Mapped["Job"] = relationship()


class ScraperRun(Base):
    __tablename__ = "scraper_runs"

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    source: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    status: Mapped[ScraperStatus] = mapped_column(
        SQLEnum(ScraperStatus), nullable=False, index=True
    )
    jobs_found: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    jobs_new: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    frozen_until: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True, index=True
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, nullable=False
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    __table_args__ = (Index("idx_scraper_runs_source_started", "source", "started_at"),)
