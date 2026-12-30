from datetime import datetime
from typing import Optional, List, Dict, Any
from uuid import UUID
from enum import Enum

from pydantic import BaseModel, EmailStr, Field, ConfigDict, field_validator, model_validator

from app import constants as C
from app.utils.naukri_url import absolute_naukri_url
from app.utils.time import ensure_aware_utc


def _as_aware_utc(v):
    return ensure_aware_utc(v)


class ApplicationStatus(str, Enum):
    DISCOVERED = "discovered"
    APPLIED = "applied"
    INTERVIEW = "interview"
    OFFERED = "offered"
    REJECTED = "rejected"
    ARCHIVED = "archived"


class ScraperStatus(str, Enum):
    RUNNING = "running"
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"
    FROZEN = "frozen"


# Auth
class UserRegister(BaseModel):
    email: EmailStr
    password: str = Field(
        min_length=C.PASSWORD_MIN_LENGTH, max_length=C.PASSWORD_MAX_LENGTH
    )
    name: Optional[str] = Field(default=None, max_length=100)
    invite_code: Optional[str] = None


class InviteCodeCreate(BaseModel):
    code: Optional[str] = Field(default=None, max_length=32)
    max_uses: int = Field(default=1, ge=1, le=100)
    expires_in_days: Optional[int] = Field(default=None, ge=1, le=365)


class InviteCodeResponse(BaseModel):
    id: UUID
    code: str
    max_uses: int
    uses: int
    expires_at: Optional[datetime]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class TokenRefresh(BaseModel):
    refresh_token: str


# User
class UserPreferences(BaseModel):
    locations: List[str] = []
    roles: List[str] = []
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    score_threshold: int = Field(
        default=C.DEFAULT_SCORE_THRESHOLD,
        ge=C.MIN_SCORE_THRESHOLD,
        le=C.MAX_SCORE_THRESHOLD,
    )
    keywords: List[str] = []
    excluded_keywords: List[str] = []
    remote_only: bool = False
    primary_skills: List[str] = []
    # When true, resume upload will not re-assign primary_skills (role/title scrape fallback).
    primary_skills_opt_out: bool = False
    experience_years: Optional[int] = Field(default=None, ge=0, le=40)
    current_title: Optional[str] = None
    summary: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    linkedin: Optional[str] = None
    github: Optional[str] = None
    portfolio: Optional[str] = None
    experience: List[Dict[str, Any]] = []
    education: List[Dict[str, Any]] = []
    projects: List[Dict[str, Any]] = []
    certifications: List[Dict[str, Any]] = []
    scrape_enabled: bool = True
    scrape_times: List[str] = Field(default_factory=lambda: ["08:00", "20:00"])
    scrape_timezone: str = "Asia/Kolkata"
    scrape_times_utc: List[str] = Field(default_factory=list)
    show_archived: bool = False


class ScrapePlanResponse(BaseModel):
    keywords: List[str] = []
    locations: List[str] = []
    primary_skills: List[str] = []
    uses_primary_anchor: bool = False
    experience_years: Optional[int] = None
    naukri_experience_min: Optional[int] = None
    naukri_experience_max: Optional[int] = None
    fallback_note: Optional[str] = None


class ScrapeSchedule(BaseModel):
    enabled: bool = True
    times: List[str] = Field(default_factory=lambda: ["08:00", "20:00"])
    timezone: str = "Asia/Kolkata"
    times_utc: List[str] = Field(default_factory=list)


class ScrapeScheduleUpdate(BaseModel):
    enabled: Optional[bool] = None
    times: Optional[List[str]] = None
    timezone: Optional[str] = None


class UserProfile(BaseModel):
    id: UUID
    email: EmailStr
    name: Optional[str]
    skills: List[str] = []
    preferences: UserPreferences = UserPreferences()
    whatsapp_id: Optional[str] = None
    is_admin: bool = False
    created_at: datetime
    has_resume_text: bool = False

    model_config = ConfigDict(from_attributes=True)


class ResumeTextResponse(BaseModel):
    has_resume_text: bool
    preview: str = ""
    text: Optional[str] = None
    char_count: int = 0
    truncated: bool = False


class ResumeAtsReportResponse(BaseModel):
    score: int
    grade: str
    char_count: int
    extractable: bool
    sections_found: List[str] = []
    issues: List[str] = []
    tips: List[str] = []


class UserProfileUpdate(BaseModel):
    name: Optional[str] = Field(default=None, max_length=100)
    skills: Optional[List[str]] = None
    preferences: Optional[UserPreferences] = None


# Job
class JobBase(BaseModel):
    source: str
    source_job_id: str
    job_url: Optional[str] = None
    title: str
    company: str
    location: str
    description: Optional[str] = None
    requirements: Optional[str] = None
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    job_type: Optional[str] = None
    posted_at: Optional[datetime] = None
    skills_required: List[str] = []


class JobCreate(JobBase):
    pass


class JobResponse(JobBase):
    id: UUID
    fetched_at: datetime
    embedding: Optional[List[float]] = None

    @model_validator(mode="after")
    def _fix_naukri_job_url(self):
        if self.source == "naukri" and self.job_url:
            fixed = absolute_naukri_url(self.job_url)
            if fixed and fixed != self.job_url:
                self.job_url = fixed
        return self

    model_config = ConfigDict(from_attributes=True)


class JobFilters(BaseModel):
    source: Optional[str] = None
    location: Optional[str] = None
    company: Optional[str] = None
    job_type: Optional[str] = None
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    keywords: Optional[str] = None
    threshold_met: Optional[bool] = None
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=C.DEFAULT_PAGE_SIZE, ge=1, le=C.MAX_PAGE_SIZE)


# Job Score
class SkillMatch(BaseModel):
    required: int
    user: int
    gap: int


class JobScoreResponse(BaseModel):
    id: UUID
    job_id: UUID
    score: float
    matched_skills: List[str] = []
    missing_skills: List[str] = []
    languages_matched: List[str] = []
    language_pass: bool = False
    threshold_met: bool
    scored_at: datetime

    model_config = ConfigDict(from_attributes=True)


class JobWithScore(BaseModel):
    job: JobResponse
    score: Optional[JobScoreResponse] = None

    model_config = ConfigDict(from_attributes=True)


class JobListResponse(BaseModel):
    jobs: List[JobWithScore]
    total: int
    page: int
    page_size: int


class BulkDismissRequest(BaseModel):
    job_ids: List[UUID] = Field(..., min_length=1, max_length=100)


class BulkDismissResponse(BaseModel):
    dismissed: int
    dismissed_ids: List[UUID] = []
    skipped_engaged: List[UUID] = []
    skipped_missing_count: int = 0
    skipped_already: List[UUID] = []


# Application
class ApplicationCreate(BaseModel):
    job_id: UUID
    cover_letter: Optional[str] = None


class ApplicationUpdate(BaseModel):
    status: ApplicationStatus
    notes: Optional[str] = None
    interview_scheduled_at: Optional[datetime] = None
    duplicate_warning: Optional[bool] = None


class ApplicationResponse(BaseModel):
    id: UUID
    job_id: UUID
    job: Optional[JobResponse] = None
    score: Optional[float] = None
    matched_skills: List[str] = []
    missing_skills: List[str] = []
    status: ApplicationStatus
    applied_at: Optional[datetime]
    interview_scheduled_at: Optional[datetime]
    offer_received_at: Optional[datetime]
    rejected_at: Optional[datetime]
    notes: Optional[str]
    resume_version_id: Optional[UUID]
    cover_letter: Optional[str]
    auto_discovered: bool = False
    duplicate_warning: bool = False
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @field_validator(
        "applied_at",
        "interview_scheduled_at",
        "offer_received_at",
        "rejected_at",
        "created_at",
        "updated_at",
        mode="before",
    )
    @classmethod
    def _utc_application_times(cls, v):
        return _as_aware_utc(v)


class KanbanColumn(BaseModel):
    status: ApplicationStatus
    title: str
    applications: List[ApplicationResponse]
    count: int


class ApplicationStatusHistoryResponse(BaseModel):
    id: UUID
    application_id: UUID
    from_status: Optional[ApplicationStatus]
    to_status: ApplicationStatus
    changed_at: datetime
    note: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class ApplicationListResponse(BaseModel):
    applications: List[ApplicationResponse]
    total: int
    page: int
    page_size: int


# Resume
class ResumeUploadResponse(BaseModel):
    parsed_text: str
    extracted_skills: List[str]
    current_title: Optional[str] = None
    experience: List[Dict[str, Any]] = []
    suggestions: List[str]


class ResumeVersionCreate(BaseModel):
    job_id: UUID
    template_name: str = "ats"


class ResumeVersionResponse(BaseModel):
    id: UUID
    user_id: UUID
    template_name: str
    pdf_url: Optional[str]
    docx_url: Optional[str]
    generated_for_job_id: Optional[UUID]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# Interview Prep
class LearningResource(BaseModel):
    skill: str
    resource_type: str  # "course", "article", "video", "book", "practice"
    url: str
    title: str
    difficulty: str  # "beginner", "intermediate", "advanced"
    estimated_hours: float
    provider: Optional[str] = None


class StudyPlanWeek(BaseModel):
    week: int
    focus_skills: List[str]
    resources: List[LearningResource]
    milestones: List[str]
    estimated_hours: float


class InterviewPrepResponse(BaseModel):
    id: UUID
    job_id: UUID
    matched_skills: List[str] = []
    gap_skills: List[str] = []
    learning_resources: List[LearningResource]
    study_plan: List[StudyPlanWeek]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


# Scraper
class ScraperRunResponse(BaseModel):
    id: UUID
    source: str
    status: ScraperStatus
    jobs_found: int
    jobs_new: int
    error: Optional[str]
    frozen_until: Optional[datetime]
    started_at: datetime
    completed_at: Optional[datetime]

    model_config = ConfigDict(from_attributes=True)

    @field_validator("started_at", "completed_at", "frozen_until", mode="before")
    @classmethod
    def _assume_utc(cls, v):
        # Rows written before the tz fix (or read back from TIMESTAMP
        # WITHOUT TIME ZONE) come back naive — they are UTC wall-time.
        # Attaching +00:00 lets the frontend render system-local time.
        return _as_aware_utc(v)


class ScraperStatusResponse(BaseModel):
    source: str
    is_frozen: bool
    frozen_until: Optional[datetime]
    last_run: Optional[ScraperRunResponse] = None
    success_rate_24h: float = 0.0
    total_runs_24h: int = 0

    @field_validator("frozen_until", mode="before")
    @classmethod
    def _assume_utc(cls, v):
        return _as_aware_utc(v)


# Health
class HealthResponse(BaseModel):
    status: str
    version: str
    database: str
    ollama: str
    timestamp: datetime

    @field_validator("timestamp", mode="before")
    @classmethod
    def _assume_utc(cls, v):
        return _as_aware_utc(v)
