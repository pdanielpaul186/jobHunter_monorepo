from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
    Query,
    BackgroundTasks,
    Request,
)
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, or_, text
from typing import List, Optional, Deque, Dict, Tuple
from uuid import UUID
from datetime import timedelta
from collections import defaultdict, deque
from time import monotonic
import asyncio
import structlog

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError

from app.api.deps import (
    get_current_user,
    get_current_admin_user,
    get_optional_user,
    assert_not_dismissed,
)
from app.database.session import AsyncSessionLocal, get_db
from app.database.models import (
    Job,
    JobScore,
    User,
    ScraperRun,
    ScraperStatus,
    DismissedJob,
    Application,
    ApplicationStatus,
)

logger = structlog.get_logger()
from app.schemas import (
    JobResponse,
    JobListResponse,
    JobWithScore,
    JobFilters,
    JobScoreResponse,
    ScraperRunResponse,
    ScraperStatusResponse,
    BulkDismissRequest,
    BulkDismissResponse,
)
from app.config import get_settings
from app import constants as C

settings = get_settings()
router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", response_model=JobListResponse)
async def list_jobs(
    filters: JobFilters = Depends(),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    threshold = current_user.preferences.get(
        "score_threshold", C.DEFAULT_SCORE_THRESHOLD
    )

    # Base query with score join. Excludes dismissed jobs AND jobs already on
    # the user's board — feeds are for discovery, the board owns tracked jobs.
    from app.database.models import Application

    dismissed = select(DismissedJob.job_id).where(
        DismissedJob.user_id == current_user.id
    )
    tracked = select(Application.job_id).where(Application.user_id == current_user.id)
    query = (
        select(Job, JobScore)
        .outerjoin(
            JobScore,
            and_(JobScore.job_id == Job.id, JobScore.user_id == current_user.id),
        )
        .where(JobScore.user_id == current_user.id)
        .where(~Job.id.in_(dismissed))
        .where(~Job.id.in_(tracked))
    )

    if filters.threshold_met is not None:
        query = query.where(JobScore.threshold_met == filters.threshold_met)

    if filters.location:
        query = query.where(Job.location.ilike(f"%{filters.location}%"))
    if filters.company:
        query = query.where(Job.company.ilike(f"%{filters.company}%"))
    if filters.job_type:
        query = query.where(Job.job_type == filters.job_type)
    if filters.salary_min:
        query = query.where(
            or_(
                Job.salary_min >= filters.salary_min,
                Job.salary_max >= filters.salary_min,
            )
        )
    if filters.keywords:
        query = query.where(
            or_(
                Job.title.ilike(f"%{filters.keywords}%"),
                Job.description.ilike(f"%{filters.keywords}%"),
                Job.requirements.ilike(f"%{filters.keywords}%"),
            )
        )

    # Count total
    count_query = select(func.count()).select_from(query.subquery())
    total = await db.scalar(count_query) or 0

    # Pagination
    query = query.order_by(JobScore.score.desc().nullslast(), Job.fetched_at.desc())
    query = query.offset((filters.page - 1) * filters.page_size).limit(
        filters.page_size
    )

    result = await db.execute(query)
    rows = result.all()

    jobs_with_score = [
        JobWithScore(
            job=JobResponse.model_validate(job),
            score=JobScoreResponse.model_validate(score) if score else None,
        )
        for job, score in rows
    ]

    return JobListResponse(
        jobs=jobs_with_score,
        total=total,
        page=filters.page,
        page_size=filters.page_size,
    )


@router.get("/search", response_model=JobListResponse)
async def search_jobs_semantic(
    q: str = Query(..., min_length=3),
    page: int = Query(1, ge=1),
    page_size: int = Query(C.DEFAULT_PAGE_SIZE, ge=1, le=C.MAX_PAGE_SIZE),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.services.model_client import get_embedding

    embedding = await get_embedding(q)

    from app.database.models import Application

    dismissed = select(DismissedJob.job_id).where(
        DismissedJob.user_id == current_user.id
    )
    tracked = select(Application.job_id).where(Application.user_id == current_user.id)
    query = (
        select(Job, JobScore)
        .outerjoin(
            JobScore,
            and_(JobScore.job_id == Job.id, JobScore.user_id == current_user.id),
        )
        .where(Job.embedding.is_not(None))
        .where(~Job.id.in_(dismissed))
        .where(~Job.id.in_(tracked))
        .order_by(Job.embedding.cosine_distance(embedding))
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    result = await db.execute(query)
    rows = result.all()

    jobs_with_score = [
        JobWithScore(
            job=JobResponse.model_validate(job),
            score=JobScoreResponse.model_validate(score) if score else None,
        )
        for job, score in rows
    ]

    total = (
        await db.scalar(
            select(func.count()).select_from(Job).where(Job.embedding.is_not(None))
        )
        or 0
    )

    return JobListResponse(
        jobs=jobs_with_score, total=total, page=page, page_size=page_size
    )


@router.get("/export", include_in_schema=True)
async def export_jobs_excel(
    scope: str = Query("both", pattern="^(both|review|action)$"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Export the user's job scan to an .xlsx workbook.

    Sheets: "Matched for Your Profile" (discovered matches waiting on the
    board) and "For Review" (scored jobs below the user's threshold).
    Columns: Title, Platform, Company, Link, Score.
    """
    from io import BytesIO

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    from app.database.models import Application, ApplicationStatus, JobScore

    dismissed = select(DismissedJob.job_id).where(
        DismissedJob.user_id == current_user.id
    )

    # Need action — applications sitting in the discovered column
    action_rows: List[Job] = []
    if scope in ("both", "action"):
        action_rows = (
            (
                await db.execute(
                    select(Job)
                    .join(Application, Application.job_id == Job.id)
                    .where(Application.user_id == current_user.id)
                    .where(Application.status == ApplicationStatus.DISCOVERED)
                    .where(~Job.id.in_(dismissed))
                    .order_by(Job.company.asc(), Job.title.asc())
                )
            )
            .scalars()
            .all()
        )

    # For review — scored but below the bar, not yet tracked (mirrors /review)
    review_rows: List[Job] = []
    if scope in ("both", "review"):
        tracked = select(Application.job_id).where(
            Application.user_id == current_user.id
        )
        review_rows = (
            (
                await db.execute(
                    select(Job)
                    .join(
                        JobScore,
                        and_(
                            JobScore.job_id == Job.id,
                            JobScore.user_id == current_user.id,
                        ),
                    )
                    .where(JobScore.threshold_met == False)  # noqa: E712
                    .where(~Job.id.in_(dismissed))
                    .where(~Job.id.in_(tracked))
                    .order_by(JobScore.score.desc().nullslast())
                )
            )
            .scalars()
            .all()
        )

    scores_res = await db.execute(
        select(JobScore).where(JobScore.user_id == current_user.id)
    )
    scores = {s.job_id: s for s in scores_res.scalars().all()}

    wb = Workbook()
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="1F4E79")
    header_cells = ["Title", "Platform", "Company", "Link", "Score"]

    def _fill_sheet(ws, rows: List[Job]):
        for col, h in enumerate(header_cells, start=1):
            c = ws.cell(row=1, column=col, value=h)
            c.font = header_font
            c.fill = header_fill
        for i, job in enumerate(rows, start=2):
            ws.cell(row=i, column=1, value=job.title)
            ws.cell(row=i, column=2, value=job.source)
            ws.cell(row=i, column=3, value=job.company)
            link = ws.cell(row=i, column=4, value=job.job_url)
            if job.job_url:
                link.hyperlink = job.job_url
                link.style = "Hyperlink"
            sc = scores.get(job.id)
            ws.cell(row=i, column=5, value=sc.score if sc else None)
        widths = [50, 10, 28, 60, 8]
        for col, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(col)].width = w
        ws.freeze_panes = "A2"

    ws_action = wb.active
    ws_action.title = "Matched for Your Profile"
    _fill_sheet(ws_action, action_rows)

    ws_review = wb.create_sheet("For Review")
    _fill_sheet(ws_review, review_rows)

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)

    from app.utils.time import utcnow_naive

    stamp = utcnow_naive().strftime("%Y%m%d_%H%M")
    fname = f"jobhunter_job_scan_{stamp}.xlsx"
    return Response(
        content=buf.getvalue(),
        media_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


DismissOutcome = str  # dismissed | already_dismissed | engaged | not_found

_BULK_DISMISS_RATE_LIMIT = 12
_BULK_DISMISS_RATE_WINDOW_SEC = 60.0
_bulk_dismiss_rate_lock = asyncio.Lock()
_bulk_dismiss_rate_hits: Dict[UUID, Deque[float]] = defaultdict(deque)


async def _enforce_bulk_dismiss_rate_limit(user_id: UUID) -> None:
    """Per-user cap on bulk dismiss API calls (in-process; sufficient for single-node deploys)."""
    now = monotonic()
    async with _bulk_dismiss_rate_lock:
        hits = _bulk_dismiss_rate_hits[user_id]
        while hits and now - hits[0] > _BULK_DISMISS_RATE_WINDOW_SEC:
            hits.popleft()
        if len(hits) >= _BULK_DISMISS_RATE_LIMIT:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many bulk dismiss requests. Try again in a moment.",
            )
        hits.append(now)


async def _clear_stale_discovered_applications(
    db: AsyncSession, user_id: UUID, job_id: UUID
) -> bool:
    """Drop orphan discovered board rows for a dismissed/hidden job."""
    stale = await db.execute(
        select(Application).where(
            Application.user_id == user_id,
            Application.job_id == job_id,
            Application.status == ApplicationStatus.DISCOVERED,
        )
    )
    deleted_any = False
    for app in stale.scalars().all():
        await db.delete(app)
        deleted_any = True
    return deleted_any


async def _dismiss_job_for_user(
    db: AsyncSession, user_id: UUID, job_id: UUID
) -> Tuple[DismissOutcome, bool]:
    """Hide a job for one user without committing. Second value: session has writes."""
    job = await db.execute(select(Job).where(Job.id == job_id))
    if not job.scalar_one_or_none():
        return "not_found", False
    tracked = await db.execute(
        select(Application).where(
            Application.user_id == user_id,
            Application.job_id == job_id,
            Application.status.notin_(
                [ApplicationStatus.DISCOVERED, ApplicationStatus.ARCHIVED]
            ),
        )
    )
    if tracked.scalar_one_or_none() is not None:
        return "engaged", False
    insert_row = await db.execute(
        pg_insert(DismissedJob)
        .values(user_id=user_id, job_id=job_id)
        .on_conflict_do_nothing(constraint="uq_dismissed_user_job")
        .returning(DismissedJob.id)
    )
    inserted = insert_row.scalar_one_or_none() is not None
    cleaned = await _clear_stale_discovered_applications(db, user_id, job_id)
    session_dirty = inserted or cleaned
    if inserted:
        return "dismissed", session_dirty
    return "already_dismissed", session_dirty


async def _commit_dismiss_session(db: AsyncSession) -> None:
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Dismiss conflict — retry the request.",
        )


@router.post("/bulk-dismiss", response_model=BulkDismissResponse)
async def bulk_dismiss_jobs(
    body: BulkDismissRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Dismiss multiple jobs in one request (max 100 IDs per call)."""
    await _enforce_bulk_dismiss_rate_limit(current_user.id)
    seen: set[UUID] = set()
    job_ids: List[UUID] = []
    for job_id in body.job_ids:
        if job_id in seen:
            continue
        seen.add(job_id)
        job_ids.append(job_id)

    dismissed_ids: List[UUID] = []
    skipped_engaged: List[UUID] = []
    skipped_missing_count = 0
    skipped_already: List[UUID] = []
    needs_commit = False
    for job_id in job_ids:
        outcome, session_dirty = await _dismiss_job_for_user(
            db, current_user.id, job_id
        )
        if session_dirty:
            needs_commit = True
        if outcome == "dismissed":
            dismissed_ids.append(job_id)
        elif outcome == "engaged":
            skipped_engaged.append(job_id)
        elif outcome == "not_found":
            skipped_missing_count += 1
        elif outcome == "already_dismissed":
            skipped_already.append(job_id)
    if needs_commit:
        await _commit_dismiss_session(db)
    return BulkDismissResponse(
        dismissed=len(dismissed_ids),
        dismissed_ids=dismissed_ids,
        skipped_engaged=skipped_engaged,
        skipped_missing_count=skipped_missing_count,
        skipped_already=skipped_already,
    )


@router.get("/{job_id}", response_model=JobWithScore)
async def get_job(
    job_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Job, JobScore)
        .outerjoin(
            JobScore,
            and_(JobScore.job_id == Job.id, JobScore.user_id == current_user.id),
        )
        .where(Job.id == job_id)
    )
    row = result.one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Job not found")

    job, score = row
    await assert_not_dismissed(db, current_user.id, job.id)
    return JobWithScore(
        job=JobResponse.model_validate(job),
        score=JobScoreResponse.model_validate(score) if score else None,
    )


@router.post("/{job_id}/dismiss", status_code=status.HTTP_204_NO_CONTENT)
async def dismiss_job(
    job_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Hide a job from all feeds for this user.

    Allowed while merely discovered (wrong match? dismiss it). Once you've
    engaged — applied/interview/rejected/offered — dismissal is refused so a
    tracked job can never vanish by accident; move or archive it instead.
    """
    outcome, session_dirty = await _dismiss_job_for_user(db, current_user.id, job_id)
    if outcome == "not_found":
        raise HTTPException(status_code=404, detail="Job not found")
    if outcome == "engaged":
        raise HTTPException(
            status_code=400,
            detail="You've engaged this job beyond discovery — move or archive it on the board instead of dismissing.",
        )
    if session_dirty:
        await _commit_dismiss_session(db)


@router.delete("/{job_id}/dismiss", status_code=status.HTTP_204_NO_CONTENT)
async def undismiss_job(
    job_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(DismissedJob).where(
            DismissedJob.user_id == current_user.id, DismissedJob.job_id == job_id
        )
    )
    row = result.scalar_one_or_none()
    if row:
        await db.delete(row)
        await db.commit()


@router.post("/rescore", status_code=status.HTTP_202_ACCEPTED)
async def rescore_jobs(
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
):
    """Re-match all jobs against your current skills (e.g. after editing skills). Runs in background."""
    background_tasks.add_task(_rescore_user_jobs, str(current_user.id))
    return {"detail": "Rescoring started — refresh the dashboard in a bit"}


async def _rescore_user_jobs(user_id: str):
    from app.agents.scoring.matcher import score_job_for_user
    from app.agents.scoring.threshold import threshold_manager

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).where(User.id == UUID(user_id)))
        user = result.scalar_one_or_none()
        if not user:
            return
        user_skills = list(user.skills or [])
        jobs_result = await db.execute(select(Job))
        jobs = jobs_result.scalars().all()
        # Clear old scores for fresh matching
        for job in jobs:
            old = await db.execute(
                select(JobScore).where(
                    JobScore.user_id == user.id, JobScore.job_id == job.id
                )
            )
            for s in old.scalars().all():
                await db.delete(s)
        await db.commit()

    for job in jobs:
        try:
            score_result = await score_job_for_user(
                user_skills, list(job.skills_required or [])
            )
            async with AsyncSessionLocal() as db:
                result = await db.execute(select(User).where(User.id == UUID(user_id)))
                user = result.scalar_one_or_none()
                threshold = (
                    threshold_manager.get_user_threshold(user)
                    if user
                    else C.DEFAULT_SCORE_THRESHOLD
                )
                from app.utils.skills import location_ok, stack_conflict
                from app.utils.seniority import seniority_ok

                stack_mismatch = stack_conflict(
                    job.title, list(job.skills_required or []), user_skills
                )
                seniority_pass, seniority_reason = seniority_ok(
                    job.title,
                    job.description or "",
                    job.requirements or "",
                    (user.preferences or {}).get("experience_years")
                    if user
                    else None,
                )
                met = (
                    score_result["score"] >= C.MIN_DISCOVERY_SCORE
                    and (
                        score_result["score"] >= threshold
                        or score_result.get("language_pass", False)
                    )
                ) and location_ok(
                    job.location,
                    (user.preferences or {}).get("locations") if user else [],
                ) and not stack_mismatch and seniority_pass
                if stack_mismatch:
                    logger.info(
                        "stack_conflict_blocked",
                        job_id=str(job.id),
                        user_id=user_id,
                        title=(job.title or "")[:80],
                    )
                if not seniority_pass:
                    logger.info(
                        "seniority_blocked",
                        job_id=str(job.id),
                        user_id=user_id,
                        title=(job.title or "")[:80],
                        reason=seniority_reason,
                    )
                db.add(
                    JobScore(
                        user_id=UUID(user_id),
                        job_id=job.id,
                        score=score_result["score"],
                        matched_skills=score_result.get("matched_skills", []),
                        missing_skills=score_result.get("missing_skills", []),
                        languages_matched=score_result.get("languages_matched", []),
                        language_pass=score_result.get("language_pass", False),
                        threshold_met=met,
                    )
                )
                await db.flush()
                if met:
                    from app.agents.graph import get_or_create_discovered

                    await get_or_create_discovered(db, UUID(user_id), job.id)
                await db.commit()
        except Exception as e:
            logger.error("rescore_job_failed", job_id=str(job.id), error=str(e))

    # Prune auto-discovered rows that no longer meet the bar (manual tracks stay)
    try:
        from app.database.models import Application, ApplicationStatus

        async with AsyncSessionLocal() as db:
            stale = (
                (
                    await db.execute(
                        select(Application).where(
                            Application.user_id == UUID(user_id),
                            Application.status == ApplicationStatus.DISCOVERED,
                            Application.auto_discovered == True,  # noqa: E712
                        )
                    )
                )
                .scalars()
                .all()
            )
            for app in stale:
                ok = await db.execute(
                    select(JobScore).where(
                        JobScore.user_id == UUID(user_id),
                        JobScore.job_id == app.job_id,
                        JobScore.threshold_met == True,  # noqa: E712
                    )
                )
                if ok.scalar_one_or_none() is None:
                    await db.delete(app)
            await db.commit()
    except Exception as e:
        logger.error("rescore_prune_failed", error=str(e)[:150])


@router.post("/scrape/trigger", status_code=status.HTTP_202_ACCEPTED)
async def trigger_scrape(
    background_tasks: BackgroundTasks,
    request: Request,
    source: Optional[str] = Query(None),
    force: bool = Query(False),
    current_user: Optional[User] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
):
    from app.services.scheduler import trigger_manual_scrape
    from app.utils.time import utcnow_naive as _utcnow

    is_cron = bool(
        settings.CRON_SECRET
        and request.headers.get("X-Cron-Secret") == settings.CRON_SECRET
    )
    if not is_cron:
        if not current_user:
            raise HTTPException(status_code=401, detail="Not authenticated")
        if not current_user.is_admin:
            raise HTTPException(status_code=403, detail="Admin required")
        cooldown = timedelta(minutes=settings.SCRAPE_TRIGGER_COOLDOWN_MINUTES)
        if not force and current_user.last_scrape_trigger_at:
            elapsed = _utcnow() - current_user.last_scrape_trigger_at
            if elapsed < cooldown:
                retry_after = int((cooldown - elapsed).total_seconds())
                raise HTTPException(
                    status_code=429,
                    detail=f"Scrape cooldown: {retry_after // 60}m {retry_after % 60}s remaining. Retry with ?force=true to trigger anyway.",
                    headers={"Retry-After": str(retry_after)},
                )
        current_user.last_scrape_trigger_at = _utcnow()
        await db.commit()
    background_tasks.add_task(
        trigger_manual_scrape,
        source,
        str(current_user.id) if current_user else None,
        force,
    )
    return {
        "detail": "Scrape started in background — watch Recent Runs below",
        "source": source or "all",
    }


@router.get("/scraper/runs", response_model=List[ScraperRunResponse])
async def list_scraper_runs(
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(ScraperRun).order_by(ScraperRun.started_at.desc()).limit(limit)
    )
    return [ScraperRunResponse.model_validate(r) for r in result.scalars().all()]


@router.get("/scheduler/status")
async def get_scheduler_status(
    current_user: User = Depends(get_current_user),
):
    from app.services.scheduler import estimate_durations
    from app.utils.schedule import schedule_payload

    payload = schedule_payload(current_user.preferences or {})
    return {
        "mode": "user",
        "enabled": payload["enabled"],
        "times": payload["times"],
        "timezone": payload["timezone"],
        "times_utc": payload["times_utc"],
        "estimates": await estimate_durations(),
    }


@router.get("/scraper/status", response_model=List[ScraperStatusResponse])
async def get_scraper_status(
    current_user: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    from datetime import timedelta

    from app.utils.time import utcnow_naive as _utcnow

    sources = ["linkedin", "naukri"]
    response = []

    for source in sources:
        last_run_result = await db.execute(
            select(ScraperRun)
            .where(ScraperRun.source == source)
            .order_by(ScraperRun.started_at.desc())
            .limit(1)
        )
        last_run = last_run_result.scalar_one_or_none()

        since = _utcnow() - timedelta(hours=24)
        runs_result = await db.execute(
            select(ScraperRun).where(
                ScraperRun.source == source, ScraperRun.started_at >= since
            )
        )
        runs_24h = runs_result.scalars().all()

        success_rate = 0.0
        if runs_24h:
            success_count = sum(
                1 for r in runs_24h if r.status == ScraperStatus.SUCCESS
            )
            success_rate = success_count / len(runs_24h)

        from app.services.scraper_pool import scraper_pool

        db_frozen = bool(
            last_run
            and last_run.frozen_until
            and last_run.frozen_until > _utcnow()
        )
        mem_frozen = scraper_pool.is_frozen(source)
        is_frozen = db_frozen or mem_frozen
        frozen_until = None
        if db_frozen and last_run:
            frozen_until = last_run.frozen_until
        elif mem_frozen:
            frozen_until = scraper_pool.get_freeze_until(source)

        response.append(
            ScraperStatusResponse(
                source=source,
                is_frozen=is_frozen,
                frozen_until=frozen_until,
                last_run=ScraperRunResponse.model_validate(last_run)
                if last_run
                else None,
                success_rate_24h=success_rate,
                total_runs_24h=len(runs_24h),
            )
        )

    return response
