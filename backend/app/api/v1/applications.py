from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from typing import List, Optional
from uuid import UUID

from app.utils.schedule import resolve_timezone
from app.utils.time import utcnow_naive as _utcnow

from app.api.deps import get_current_user, assert_not_dismissed
from app.database.session import get_db
from app.database.models import (
    Application,
    Job,
    ApplicationStatus,
    ResumeVersion,
    User,
    DismissedJob,
)
from app.schemas import (
    ApplicationCreate,
    ApplicationUpdate,
    ApplicationResponse,
    KanbanColumn,
    ApplicationStatusHistoryResponse,
    ApplicationListResponse,
)

router = APIRouter(prefix="/applications", tags=["applications"])

TODAY_FILTERS = {"applied", "naukri", "linkedin", "discovered"}


def _user_today_window(user: User) -> tuple[datetime, datetime, str]:
    tz_name = resolve_timezone((user.preferences or {}).get("scrape_timezone"))
    tz = ZoneInfo(tz_name)
    now_local = datetime.now(tz)
    start_local = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    end_local = start_local + timedelta(days=1)
    start_utc = start_local.astimezone(timezone.utc).replace(tzinfo=None)
    end_utc = end_local.astimezone(timezone.utc).replace(tzinfo=None)
    return start_utc, end_utc, tz_name


def _apply_today_filter(query, today_filter: Optional[str], start: datetime, end: datetime):
    if not today_filter:
        return query
    key = today_filter.strip().lower()
    if key not in TODAY_FILTERS:
        raise HTTPException(status_code=400, detail="Invalid today filter")
    if key == "discovered":
        return query.where(
            Application.status == ApplicationStatus.DISCOVERED,
            Application.created_at >= start,
            Application.created_at < end,
        )
    query = query.where(
        Application.applied_at.is_not(None),
        Application.applied_at >= start,
        Application.applied_at < end,
    )
    if key == "naukri":
        query = query.where(Job.source == "naukri")
    elif key == "linkedin":
        query = query.where(Job.source == "linkedin")
    return query


VALID_TRANSITIONS = {
    ApplicationStatus.DISCOVERED: [
        ApplicationStatus.APPLIED,
        ApplicationStatus.ARCHIVED,
    ],
    ApplicationStatus.APPLIED: [
        ApplicationStatus.INTERVIEW,
        ApplicationStatus.REJECTED,
        ApplicationStatus.ARCHIVED,
    ],
    ApplicationStatus.INTERVIEW: [
        ApplicationStatus.APPLIED,
        ApplicationStatus.OFFERED,
        ApplicationStatus.REJECTED,
        ApplicationStatus.ARCHIVED,
    ],
    ApplicationStatus.OFFERED: [
        ApplicationStatus.APPLIED,
        ApplicationStatus.INTERVIEW,
        ApplicationStatus.ARCHIVED,
    ],
    ApplicationStatus.REJECTED: [
        ApplicationStatus.APPLIED,
        ApplicationStatus.INTERVIEW,
        ApplicationStatus.ARCHIVED,
    ],
    ApplicationStatus.ARCHIVED: [
        ApplicationStatus.DISCOVERED,
        ApplicationStatus.APPLIED,
        ApplicationStatus.INTERVIEW,
        ApplicationStatus.OFFERED,
        ApplicationStatus.REJECTED,
    ],
}


@router.get("", response_model=ApplicationListResponse)
async def list_applications(
    status: Optional[ApplicationStatus] = None,
    search: Optional[str] = Query(default=None),
    company: Optional[str] = Query(default=None),
    sort: Optional[str] = Query(default="updated"),
    today: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.database.models import JobScore

    dismissed = select(DismissedJob.job_id).where(
        DismissedJob.user_id == current_user.id
    )
    base = (
        select(Application, Job)
        .join(Job, Job.id == Application.job_id)
        .where(
            Application.user_id == current_user.id, ~Application.job_id.in_(dismissed)
        )
    )
    if status:
        base = base.where(Application.status == status)
    if search:
        s = f"%{search.strip()}%"
        base = base.where(
            (Job.title.ilike(s)) | (Job.company.ilike(s)) | (Job.location.ilike(s))
        )
    if company:
        c = f"%{company.strip()}%"
        base = base.where(Job.company.ilike(c))
    if today:
        start, end, _tz = _user_today_window(current_user)
        base = _apply_today_filter(base, today, start, end)
        if not (current_user.preferences or {}).get("show_archived"):
            base = base.where(Application.status != ApplicationStatus.ARCHIVED)

    # Sorting
    if sort == "score":
        # need scores join — sort after fetch
        pass
    elif sort == "company":
        base = base.order_by(Job.company.asc())
    elif sort == "created":
        base = base.order_by(Application.created_at.desc())
    else:
        base = base.order_by(Application.updated_at.desc())

    # Count
    count_q = select(func.count()).select_from(base.subquery())
    total = await db.scalar(count_q) or 0

    # Scores map for response
    scores_res = await db.execute(
        select(JobScore).where(JobScore.user_id == current_user.id)
    )
    scores = {s.job_id: s for s in scores_res.scalars().all()}

    base = base.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(base)
    rows = result.all()

    apps = []
    for app, job in rows:
        app_resp = ApplicationResponse.model_validate(app)
        from app.schemas import JobResponse

        app_resp.job = JobResponse.model_validate(job)
        sc = scores.get(app.job_id)
        if sc:
            app_resp.score = sc.score
            app_resp.matched_skills = list(sc.matched_skills or [])
            app_resp.missing_skills = list(sc.missing_skills or [])
        apps.append(app_resp)

    if sort == "score":
        apps.sort(key=lambda a: a.score or 0, reverse=True)

    return ApplicationListResponse(
        applications=apps, total=total, page=page, page_size=page_size
    )


@router.get("/today-stats")
async def get_today_stats(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    start, end, tz_name = _user_today_window(current_user)
    dismissed = select(DismissedJob.job_id).where(
        DismissedJob.user_id == current_user.id
    )
    base = (
        select(Application, Job)
        .join(Job, Job.id == Application.job_id)
        .where(
            Application.user_id == current_user.id,
            ~Application.job_id.in_(dismissed),
        )
    )
    if not (current_user.preferences or {}).get("show_archived"):
        base = base.where(Application.status != ApplicationStatus.ARCHIVED)

    async def _count(today_filter: str) -> int:
        q = _apply_today_filter(base, today_filter, start, end)
        return int(await db.scalar(select(func.count()).select_from(q.subquery())) or 0)

    return {
        "timezone": tz_name,
        "day_start": start.replace(tzinfo=timezone.utc).isoformat(),
        "day_end": end.replace(tzinfo=timezone.utc).isoformat(),
        "applied_today": await _count("applied"),
        "naukri_applied_today": await _count("naukri"),
        "linkedin_applied_today": await _count("linkedin"),
        "discovered_today": await _count("discovered"),
    }


@router.get("/kanban", response_model=List[KanbanColumn])
async def get_kanban(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.database.models import JobScore

    dismissed = select(DismissedJob.job_id).where(
        DismissedJob.user_id == current_user.id
    )
    result = await db.execute(
        select(Application, Job)
        .join(Job, Job.id == Application.job_id)
        .where(Application.user_id == current_user.id)
        .where(~Application.job_id.in_(dismissed))
        .order_by(Application.updated_at.desc())
    )
    rows = result.all()

    scores_result = await db.execute(
        select(JobScore).where(JobScore.user_id == current_user.id)
    )
    scores = {s.job_id: s for s in scores_result.scalars().all()}

    columns = {status: [] for status in ApplicationStatus}
    for app, job in rows:
        app_resp = ApplicationResponse.model_validate(app)
        from app.schemas import JobResponse

        app_resp.job = JobResponse.model_validate(job)
        sc = scores.get(app.job_id)
        if sc:
            app_resp.score = sc.score
            app_resp.matched_skills = list(sc.matched_skills or [])
            app_resp.missing_skills = list(sc.missing_skills or [])
        columns[app.status].append(app_resp)

    kanban = []
    for status in ApplicationStatus:
        apps = columns[status]
        kanban.append(
            KanbanColumn(
                status=status,
                title=status.value.title(),
                applications=apps,
                count=len(apps),
            )
        )

    return kanban


@router.post(
    "", response_model=ApplicationResponse, status_code=status.HTTP_201_CREATED
)
async def create_application(
    data: ApplicationCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # Check job exists
    job_result = await db.execute(select(Job).where(Job.id == data.job_id))
    job = job_result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    # Check not already applied
    existing = await db.execute(
        select(Application).where(
            Application.user_id == current_user.id, Application.job_id == data.job_id
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Already applied to this job")

    app = Application(
        user_id=current_user.id,
        job_id=data.job_id,
        status=ApplicationStatus.DISCOVERED,
        cover_letter=data.cover_letter,
    )
    db.add(app)
    await db.commit()
    await db.refresh(app)

    app_resp = ApplicationResponse.model_validate(app)
    from app.schemas import JobResponse

    app_resp.job = JobResponse.model_validate(job)
    return app_resp


@router.get("/{app_id}", response_model=ApplicationResponse)
async def get_application(
    app_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Application).where(
            Application.id == app_id, Application.user_id == current_user.id
        )
    )
    app = result.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    await assert_not_dismissed(db, current_user.id, app.job_id)

    job_result = await db.execute(select(Job).where(Job.id == app.job_id))
    job = job_result.scalar_one_or_none()

    app_resp = ApplicationResponse.model_validate(app)
    if job:
        from app.schemas import JobResponse

        app_resp.job = JobResponse.model_validate(job)
    return app_resp


@router.patch("/{app_id}", response_model=ApplicationResponse)
async def update_application(
    app_id: UUID,
    data: ApplicationUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Application).where(
            Application.id == app_id, Application.user_id == current_user.id
        )
    )
    app = result.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    await assert_not_dismissed(db, current_user.id, app.job_id)

    # Validate transition
    prev_status = app.status
    if data.status != app.status:
        allowed = VALID_TRANSITIONS.get(app.status, [])
        if data.status not in allowed:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid transition from {app.status.value} to {data.status.value}",
            )

        order = {
            ApplicationStatus.DISCOVERED: 0,
            ApplicationStatus.APPLIED: 1,
            ApplicationStatus.INTERVIEW: 2,
            ApplicationStatus.OFFERED: 3,
            ApplicationStatus.REJECTED: 3,
            ApplicationStatus.ARCHIVED: 4,
        }
        is_backtrack = order.get(data.status, 99) < order.get(prev_status, 99)
        now = _utcnow()
        if is_backtrack:
            if data.status == ApplicationStatus.APPLIED:
                app.interview_scheduled_at = None
                app.offer_received_at = None
                app.rejected_at = None
            elif data.status == ApplicationStatus.INTERVIEW:
                app.offer_received_at = None
                app.rejected_at = None
            elif data.status == ApplicationStatus.DISCOVERED:
                app.applied_at = None
                app.interview_scheduled_at = None
                app.offer_received_at = None
                app.rejected_at = None
        else:
            if data.status == ApplicationStatus.APPLIED:
                app.applied_at = now
            elif data.status == ApplicationStatus.INTERVIEW:
                app.interview_scheduled_at = data.interview_scheduled_at or now
            elif data.status == ApplicationStatus.OFFERED:
                app.offer_received_at = now
            elif data.status == ApplicationStatus.REJECTED:
                app.rejected_at = now
        app.status = data.status
        from app.database.models import ApplicationStatusHistory

        db.add(
            ApplicationStatusHistory(
                application_id=app.id,
                from_status=prev_status,
                to_status=data.status,
                changed_at=now,
                changed_by=current_user.id,
                note=data.notes,
            )
        )

    if data.notes is not None:
        app.notes = data.notes

    if data.duplicate_warning is not None:
        app.duplicate_warning = data.duplicate_warning

    await db.commit()
    await db.refresh(app)

    job_result = await db.execute(select(Job).where(Job.id == app.job_id))
    job = job_result.scalar_one_or_none()

    app_resp = ApplicationResponse.model_validate(app)
    if job:
        from app.schemas import JobResponse

        app_resp.job = JobResponse.model_validate(job)
    return app_resp


@router.get("/{app_id}/history", response_model=List[ApplicationStatusHistoryResponse])
async def get_application_history(
    app_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Application).where(
            Application.id == app_id, Application.user_id == current_user.id
        )
    )
    app = result.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    from app.database.models import ApplicationStatusHistory

    hist = await db.execute(
        select(ApplicationStatusHistory)
        .where(ApplicationStatusHistory.application_id == app_id)
        .order_by(ApplicationStatusHistory.changed_at.asc())
    )
    rows = hist.scalars().all()
    # Seed initial entry if no history yet (backward compat)
    if not rows:
        return [
            ApplicationStatusHistoryResponse(
                id=app.id,
                application_id=app.id,
                from_status=None,
                to_status=app.status,
                changed_at=app.created_at,
                note=None,
            )
        ]
    return [ApplicationStatusHistoryResponse.model_validate(r) for r in rows]


@router.post("/{app_id}/resume", response_model=ApplicationResponse)
async def generate_tailored_resume(
    app_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Application).where(
            Application.id == app_id, Application.user_id == current_user.id
        )
    )
    app = result.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    await assert_not_dismissed(db, current_user.id, app.job_id)

    job_result = await db.execute(select(Job).where(Job.id == app.job_id))
    job = job_result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    from app.utils.resume_text import require_resume_text

    require_resume_text(current_user)

    # Trigger resume generation (async task in real impl)
    from app.agents.resume_builder.adapter import tailor_resume
    from app.agents.resume_builder.formatter import generate_pdf_docx

    from app.config import get_settings

    tailored_content = await tailor_resume(current_user, job, db)
    pdf_path, docx_path = await generate_pdf_docx(
        tailored_content, get_settings().DEFAULT_RESUME_TEMPLATE
    )

    resume_version = ResumeVersion(
        user_id=current_user.id,
        content=tailored_content,
        template_name=get_settings().DEFAULT_RESUME_TEMPLATE,
        pdf_url=pdf_path,
        docx_url=docx_path,
        generated_for_job_id=job.id,
    )
    db.add(resume_version)
    await db.flush()

    app.resume_version_id = resume_version.id
    if app.status == ApplicationStatus.DISCOVERED:
        app.status = ApplicationStatus.APPLIED
        app.applied_at = _utcnow()

    await db.commit()
    await db.refresh(app)

    app_resp = ApplicationResponse.model_validate(app)
    from app.schemas import JobResponse

    app_resp.job = JobResponse.model_validate(job)
    return app_resp


@router.delete("/{app_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_application(
    app_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Application).where(
            Application.id == app_id, Application.user_id == current_user.id
        )
    )
    app = result.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    await assert_not_dismissed(db, current_user.id, app.job_id)

    await db.delete(app)
    await db.commit()
