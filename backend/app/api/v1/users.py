from app import constants as C
from fastapi import APIRouter, Depends, HTTPException, status, Query, Body
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from typing import List, Optional
from uuid import UUID

from app.api.deps import get_current_user, get_current_admin_user
from app.database.session import get_db
from app.database.models import User
from app.schemas import (
    UserProfile,
    UserProfileUpdate,
    UserPreferences,
    JobWithScore,
    JobFilters,
    JobListResponse,
    ScraperStatusResponse,
    ScrapeSchedule,
    ScrapeScheduleUpdate,
)
from app.utils.skills import normalize_skills

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserProfile)
async def get_me(current_user: User = Depends(get_current_user)):
    return current_user


@router.put("/me", response_model=UserProfile)
async def update_me(
    update_data: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if update_data.name is not None:
        current_user.name = update_data.name
    if update_data.skills is not None:
        current_user.skills = normalize_skills(update_data.skills)
    if update_data.preferences is not None:
        current_user.preferences = update_data.preferences.model_dump()

    await db.commit()
    await db.refresh(current_user)
    return current_user


@router.put("/me/preferences", response_model=UserPreferences)
async def update_preferences(
    prefs: dict,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # Merge partial updates so single-field edits (e.g. current_title) never wipe experience etc.
    merged = {**(current_user.preferences or {}), **prefs}
    validated = UserPreferences(**merged)
    current_user.preferences = validated.model_dump()
    await db.commit()
    await db.refresh(current_user)
    return validated


@router.put("/me/skills", response_model=list)
async def update_skills(
    skills: List[str] = Body(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Replace skill tags. Names only — matching is presence-based."""
    current_user.skills = normalize_skills(skills)
    await db.commit()
    await db.refresh(current_user)
    return current_user.skills


@router.get("/me/skill-confidence")
async def skill_confidence(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Per-skill confidence from YOUR history: how often each skill appeared in
    jobs you applied to / interviewed / got offered. Guides whether to apply now."""
    from app.database.models import Application, ApplicationStatus, JobScore

    weights = {
        ApplicationStatus.APPLIED: 1,
        ApplicationStatus.INTERVIEW: 2,
        ApplicationStatus.OFFERED: 3,
    }
    rows = (
        await db.execute(
            select(Application.status, JobScore.matched_skills)
            .join(
                JobScore,
                (JobScore.job_id == Application.job_id)
                & (JobScore.user_id == current_user.id),
            )
            .where(Application.user_id == current_user.id)
        )
    ).all()

    from app.utils.skills import canonical_skill

    stats: dict = {}
    for st, matched in rows:
        w = weights.get(st, 0)
        if not w:
            continue
        for s in matched or []:
            key = canonical_skill(s)
            e = stats.setdefault(
                key,
                {"skill": s, "applied": 0, "interview": 0, "offered": 0, "points": 0},
            )
            e["skill"] = s
            if st == ApplicationStatus.APPLIED:
                e["applied"] += 1
            elif st == ApplicationStatus.INTERVIEW:
                e["interview"] += 1
            elif st == ApplicationStatus.OFFERED:
                e["offered"] += 1
            e["points"] += w

    peak = max([e["points"] for e in stats.values()] + [1])
    out = []
    for s in normalize_skills(current_user.skills or []):
        e = stats.get(
            canonical_skill(s),
            {"applied": 0, "interview": 0, "offered": 0, "points": 0},
        )
        out.append(
            {
                "skill": s,
                "applied": e["applied"],
                "interview": e["interview"],
                "offered": e["offered"],
                "confidence": round(e["points"] / peak * 100),
            }
        )
    out.sort(key=lambda x: (-x["confidence"], x["skill"].lower()))
    return out


@router.get("/me/dashboard-stats")
async def get_dashboard_stats(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.database.models import JobScore, Application, ApplicationStatus

    total_jobs = await db.scalar(
        select(func.count())
        .select_from(JobScore)
        .where(JobScore.user_id == current_user.id)
    )
    threshold_met = await db.scalar(
        select(func.count())
        .select_from(JobScore)
        .where(JobScore.user_id == current_user.id, JobScore.threshold_met == True)
    )

    from app.database.models import DismissedJob

    dismissed = select(DismissedJob.job_id).where(
        DismissedJob.user_id == current_user.id
    )
    apps_result = await db.execute(
        select(Application.status, func.count())
        .where(
            Application.user_id == current_user.id,
            ~Application.job_id.in_(dismissed),
        )
        .group_by(Application.status)
    )
    apps_by_status = {row[0].value: row[1] for row in apps_result.all()}

    return {
        "total_jobs_scored": total_jobs or 0,
        "above_threshold": threshold_met or 0,
        "applications": apps_by_status,
        "threshold": current_user.preferences.get(
            "score_threshold", C.DEFAULT_SCORE_THRESHOLD
        ),
    }


@router.get("/me/scrape-schedule", response_model=ScrapeSchedule)
async def get_scrape_schedule(current_user: User = Depends(get_current_user)):
    prefs = current_user.preferences or {}
    return ScrapeSchedule(
        enabled=prefs.get("scrape_enabled", True),
        times=prefs.get("scrape_times", ["08:00", "20:00"]),
        timezone=prefs.get("scrape_timezone", "Asia/Kolkata"),
    )


@router.put("/me/scrape-schedule", response_model=ScrapeSchedule)
async def update_scrape_schedule(
    data: ScrapeScheduleUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    prefs = dict(current_user.preferences or {})
    if data.enabled is not None:
        prefs["scrape_enabled"] = data.enabled
    if data.times is not None:
        cleaned = []
        for t in data.times:
            t = str(t).strip()
            try:
                h, m = t.split(":")
                h, m = int(h), int(m)
                if 0 <= h <= 23 and 0 <= m <= 59:
                    cleaned.append(f"{h:02d}:{m:02d}")
            except Exception:
                continue
        prefs["scrape_times"] = cleaned or ["08:00"]
    if data.timezone is not None:
        prefs["scrape_timezone"] = data.timezone.strip() or "Asia/Kolkata"
    validated = UserPreferences(
        **{
            **prefs,
            "scrape_enabled": prefs.get("scrape_enabled", True),
            "scrape_times": prefs.get("scrape_times", ["08:00", "20:00"]),
            "scrape_timezone": prefs.get("scrape_timezone", "Asia/Kolkata"),
        }
    )
    current_user.preferences = validated.model_dump()
    await db.commit()
    await db.refresh(current_user)
    return ScrapeSchedule(
        enabled=prefs.get("scrape_enabled", True),
        times=prefs.get("scrape_times", ["08:00", "20:00"]),
        timezone=prefs.get("scrape_timezone", "Asia/Kolkata"),
    )


@router.delete("/admin/jobs", status_code=204)
async def delete_all_jobs(
    current_user: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import text
    from app.database.models import Job

    await db.execute(text("DELETE FROM job_scores"))
    await db.execute(text("DELETE FROM applications"))
    await db.execute(text("DELETE FROM interview_prep"))
    await db.execute(text("DELETE FROM dismissed_jobs"))
    await db.execute(text("DELETE FROM scraper_runs"))
    await db.execute(text("DELETE FROM resume_versions"))
    await db.execute(text("DELETE FROM jobs"))
    await db.commit()


@router.delete("/admin/jobs-and-resume", status_code=204)
async def delete_jobs_and_resume(
    current_user: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import text

    await db.execute(text("DELETE FROM job_scores"))
    await db.execute(text("DELETE FROM applications"))
    await db.execute(text("DELETE FROM interview_prep"))
    await db.execute(text("DELETE FROM dismissed_jobs"))
    await db.execute(text("DELETE FROM scraper_runs"))
    await db.execute(text("DELETE FROM resume_versions"))
    await db.execute(text("DELETE FROM jobs"))
    await db.execute(
        text(
            "UPDATE users SET resume_text=NULL, skills='[]', preferences = preferences - 'experience' - 'education' - 'projects' - 'certifications'"
        )
    )
    await db.commit()


@router.get("/admin/all", response_model=List[UserProfile])
async def list_users(
    skip: int = 0,
    limit: int = C.USER_LIST_DEFAULT_LIMIT,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(get_current_admin_user),
):
    result = await db.execute(
        select(User).offset(skip).limit(limit).order_by(User.created_at.desc())
    )
    return result.scalars().all()


@router.get("/admin/scraper-status", response_model=List[ScraperStatusResponse])
async def scraper_status(
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(get_current_admin_user),
):
    from app.database.models import ScraperRun, ScraperStatus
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

        is_frozen = bool(
            last_run
            and last_run.frozen_until
            and last_run.frozen_until > _utcnow()
        )

        response.append(
            ScraperStatusResponse(
                source=source,
                is_frozen=is_frozen,
                frozen_until=last_run.frozen_until if last_run else None,
                last_run=last_run,
                success_rate_24h=success_rate,
                total_runs_24h=len(runs_24h),
            )
        )

    return response
