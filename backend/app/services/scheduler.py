import asyncio
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select, func
import structlog

from app import constants as C
from app.config import get_settings
from app.services.scraper_pool import scraper_pool, BlockedError
from app.database.session import get_db_context
from app.database.models import ScraperRun, ScraperStatus, Job

settings = get_settings()
logger = structlog.get_logger()

scheduler = AsyncIOScheduler(timezone=settings.SCHEDULER_TIMEZONE)


async def start_scheduler():
    # Reconcile: RUNNING rows are from tasks that died with a previous process
    try:
        async with get_db_context() as db:
            result = await db.execute(
                select(ScraperRun).where(ScraperRun.status == ScraperStatus.RUNNING)
            )
            for run in result.scalars().all():
                run.status = ScraperStatus.FAILED
                run.error = "Interrupted by backend restart"
                run.completed_at = datetime.utcnow()
            await db.commit()
    except Exception as e:
        logger.warning("reconcile_runs_failed", error=str(e)[:150])

    if settings.SCRAPE_DEADLINE:
        await schedule_deadline_run()
    else:
        hours = settings.SCRAPE_CRON_HOURS
        hour_list = [h.strip() for h in hours.split(",")]
        for h in hour_list:
            scheduler.add_job(
                run_daily_scrape,
                CronTrigger(hour=int(h), minute=0),
                id=f"daily_scrape_{h}",
                replace_existing=True,
                max_instances=1,
            )
        logger.info("scheduler_started", mode="cron", cron=hours)
    scheduler.start()


async def estimate_durations() -> dict:
    """Rolling mean of successful run durations per source (seconds), with counts."""
    out = {}
    try:
        async with get_db_context() as db:
            for source in ("linkedin", "naukri"):
                rows = (
                    (
                        await db.execute(
                            select(ScraperRun)
                            .where(
                                ScraperRun.source == source,
                                ScraperRun.status == ScraperStatus.SUCCESS,
                                ScraperRun.completed_at.is_not(None),
                            )
                            .order_by(ScraperRun.started_at.desc())
                            .limit(C.SCHEDULE_HISTORY_RUNS)
                        )
                    )
                    .scalars()
                    .all()
                )
                secs = [
                    (r.completed_at - r.started_at).total_seconds()
                    for r in rows
                    if r.completed_at and r.started_at
                ]
                out[source] = {
                    "mean_secs": sum(secs) / len(secs)
                    if secs
                    else C.SCHEDULE_DEFAULT_ESTIMATE_SECS,
                    "samples": len(secs),
                }
    except Exception as e:
        logger.warning("estimate_failed", error=str(e)[:150])
        out = {}
    return out


def _deadline_list() -> list:
    return [d.strip() for d in (settings.SCRAPE_DEADLINE or "").split(",") if d.strip()]


async def compute_deadline_plan(deadline_hhmm: str | None = None) -> dict:
    """When must the scrape START so results land by the deadline?

    start = next_deadline - sum(estimates) - buffer. Never late: if the
    computed start already passed, start ASAP and say so.
    """
    from zoneinfo import ZoneInfo

    tz = ZoneInfo(settings.SCHEDULER_TIMEZONE)
    hh, mm = (deadline_hhmm or "08:00").split(":")
    now = datetime.now(tz)
    deadline = now.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
    if deadline <= now:
        deadline += timedelta(days=1)

    estimates = await estimate_durations()
    total = (
        sum(v["mean_secs"] for v in estimates.values())
        or C.SCHEDULE_DEFAULT_ESTIMATE_SECS
    )
    buffer = max(C.SCHEDULE_MIN_BUFFER_SECS, total * C.SCHEDULE_BUFFER_RATIO)
    start = deadline - timedelta(seconds=total + buffer)
    late = start <= now
    if late:
        start = now + timedelta(seconds=60)
    return {
        "deadline": deadline.isoformat(),
        "start": start.isoformat(),
        "late_start": late,
        "total_estimate_secs": round(total),
        "buffer_secs": round(buffer),
        "per_source": {k: round(v["mean_secs"]) for k, v in estimates.items()},
    }


async def _deadline_tick():
    logger.info("deadline_run_start")
    await run_daily_scrape()
    await schedule_deadline_run()


async def schedule_deadline_run() -> list:
    """Schedule one run per deadline to FINISH by it, re-arming after each run."""
    from apscheduler.triggers.date import DateTrigger

    plans = []
    for i, hhmm in enumerate(_deadline_list()):
        plan = await compute_deadline_plan(hhmm)
        plan["deadline_hhmm"] = hhmm
        scheduler.add_job(
            _deadline_tick,
            DateTrigger(run_date=datetime.fromisoformat(plan["start"])),
            id=f"deadline_scrape_{i}",
            replace_existing=True,
            max_instances=1,
        )
        plans.append(plan)
    logger.info("scheduler_started", mode="deadline", plans=plans)
    return plans


async def shutdown_scheduler():
    if scheduler.running:
        scheduler.shutdown(wait=True)
    logger.info("scheduler_stopped")


# ---------- Per-user schedule helpers (decoupled cron) ----------


def _is_user_due(user, now_utc: datetime) -> bool:
    from zoneinfo import ZoneInfo

    prefs = user.preferences or {}
    if not prefs.get("scrape_enabled", True):
        return False
    times = prefs.get("scrape_times") or ["08:00", "20:00"]
    tz_str = (
        prefs.get("scrape_timezone")
        or getattr(settings, "SCHEDULER_TIMEZONE", "Asia/Kolkata")
        or "UTC"
    )
    try:
        tz = ZoneInfo(tz_str)
    except Exception:
        try:
            tz = ZoneInfo("UTC")
        except Exception:
            return False
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    now_local = now_utc.astimezone(tz)
    for tm in times:
        try:
            h, m = map(int, str(tm).strip().split(":"))
            scheduled = now_local.replace(hour=h, minute=m, second=0, microsecond=0)
            diff_min = (now_local - scheduled).total_seconds() / 60
            if 0 <= diff_min < 15:
                if user.last_scrape_trigger_at:
                    last = user.last_scrape_trigger_at
                    if last.tzinfo is None:
                        last = last.replace(tzinfo=timezone.utc)
                    last_local = last.astimezone(tz)
                    if (
                        last_local.date() == now_local.date()
                        and last_local.strftime("%H:%M") == f"{h:02d}:{m:02d}"
                    ):
                        continue
                return True
        except Exception:
            continue
    return False


async def get_due_users(db=None) -> list:
    from app.database.models import User

    close = False
    if db is None:
        from app.database.session import get_db_context as _ctx

        ctx = _ctx()
        db = await ctx.__aenter__()
        close = True
    try:
        result = await db.execute(select(User).where(User.is_active == True))
        users = result.scalars().all()
        now = datetime.now(timezone.utc)
        return [u for u in users if _is_user_due(u, now)]
    finally:
        if close:
            try:
                await ctx.__aexit__(None, None, None)
            except Exception:
                pass


async def _scrape_queries_for_users(user_ids: list[str]) -> tuple[list, list]:
    from app.database.models import User, ScraperRun

    wanted_ids = set()
    for uid in user_ids:
        try:
            wanted_ids.add(UUID(uid))
        except Exception:
            continue
    primary: list = []
    locations: list = []
    role_words: list = []
    try:
        async with get_db_context() as db:
            result = await db.execute(select(User).where(User.id.in_(wanted_ids)))
            for user in result.scalars().all():
                prefs = user.preferences or {}
                locations.extend(prefs.get("locations") or [])
                primary.extend(prefs.get("primary_skills") or [])
                role_words.extend(prefs.get("roles") or [])
                role_words.extend(prefs.get("keywords") or [])
                if prefs.get("current_title"):
                    role_words.append(prefs["current_title"])
    except Exception as e:
        logger.warning("scrape_queries_for_users_fallback", error=str(e)[:150])

    def dedupe(items):
        seen, out = set(), []
        for i in items:
            k = str(i).strip()
            if k and k.lower() not in seen:
                seen.add(k.lower())
                out.append(k)
        return out

    ordered = dedupe(primary) if primary else []
    role_words, locations = dedupe(role_words), dedupe(locations)
    if ordered:
        try:
            async with get_db_context() as db:
                total_runs = (
                    await db.scalar(select(func.count()).select_from(ScraperRun)) or 0
                )
        except Exception:
            total_runs = 0
        width = C.FETCH_KEYWORDS_LIMIT
        offset = (total_runs * width) % len(ordered)
        rotated = ordered[offset:] + ordered[:offset]
        keywords = rotated[:width]
    else:
        keywords = role_words or [
            "software engineer",
            "developer",
            "data scientist",
            "product manager",
        ]
    if not locations:
        locations = ["India", "Remote", "Bangalore", "Mumbai"]
    return keywords, locations


async def run_scrape_for_users(
    user_ids: list[str], source_filter: Optional[str] = None
) -> int:
    from app.database.models import User

    if not user_ids:
        return 0
    uuids = []
    for uid in user_ids:
        try:
            uuids.append(UUID(uid))
        except Exception:
            continue
    async with get_db_context() as db:
        result = await db.execute(select(User).where(User.id.in_(uuids)))
        users = result.scalars().all()
        for u in users:
            u.last_scrape_trigger_at = datetime.utcnow()
        await db.commit()
        logger.info(
            "per_user_scrape_start", users=[u.email for u in users], count=len(users)
        )

    keywords, locations = await _scrape_queries_for_users(user_ids)
    logger.info(
        "per_user_scrape_queries",
        users=user_ids,
        keywords=keywords,
        locations=locations,
    )

    original_q = _scrape_queries

    async def _patched(source=None):
        return keywords, locations

    import app.services.scheduler as _mod

    _orig = _mod._scrape_queries
    _mod._scrape_queries = _patched  # type: ignore
    try:
        total = await run_daily_scrape(source_filter)
    finally:
        _mod._scrape_queries = _orig
    return total


async def trigger_manual_scrape(
    source: Optional[str] = None, triggered_by: Optional[str] = None
):
    logger.info(
        "manual_scrape_start", source=source or "all", triggered_by=triggered_by
    )
    total_new = await run_daily_scrape(source)
    logger.info("manual_scrape_done", source=source or "all", new_jobs=total_new)
    if total_new == 0 and triggered_by:
        try:
            async with get_db_context() as db:
                from app.database.models import User

                result = await db.execute(
                    select(User).where(User.id == __import__("uuid").UUID(triggered_by))
                )
                user = result.scalar_one_or_none()
                if user:
                    user.last_scrape_trigger_at = None
                    await db.commit()
                    logger.info("cooldown_cleared_empty_fetch", user=user.email)
        except Exception as e:
            logger.warning("cooldown_clear_failed", error=str(e)[:150])
    elif triggered_by:
        try:
            async with get_db_context() as db:
                from app.database.models import User

                result = await db.execute(
                    select(User).where(User.id == __import__("uuid").UUID(triggered_by))
                )
                user = result.scalar_one_or_none()
                if user:
                    user.last_scrape_trigger_at = datetime.utcnow()
                    await db.commit()
        except Exception as e:
            logger.warning("cooldown_set_failed", error=str(e)[:150])


async def _scrape_queries(source: str | None = None) -> tuple[list, list]:
    """Build search queries from users' PRIMARY / preferred SKILL tags only.

    Secondary skills are additional, not mandatory — scraping them wastes the
    hourly budget on weak matches on both platforms. Falls back to roles/titles,
    then defaults when no primary exists.
    """
    from app.database.models import User, ScraperRun

    primary: list = []
    secondary: list = []
    role_words: list = []
    locations: list = []
    try:
        async with get_db_context() as db:
            result = await db.execute(select(User).where(User.is_active == True))
            for user in result.scalars().all():
                prefs = user.preferences or {}
                locations.extend(prefs.get("locations") or [])
                user_primary = prefs.get("primary_skills") or []
                primary.extend(user_primary)
                primary_set = {str(s).lower() for s in user_primary}
                secondary.extend(
                    [
                        s
                        for s in (user.skills or [])
                        if str(s).lower() not in primary_set
                    ]
                )
                role_words.extend(prefs.get("roles") or [])
                role_words.extend(prefs.get("keywords") or [])
                if prefs.get("current_title"):
                    role_words.append(prefs["current_title"])
    except Exception as e:
        logger.warning("scrape_queries_fallback", error=str(e)[:150])

    def dedupe(items):
        seen, out = set(), []
        for i in items:
            k = str(i).strip()
            if k and k.lower() not in seen:
                seen.add(k.lower())
                out.append(k)
        return out

    ordered = dedupe(primary) if primary else []
    role_words, locations = dedupe(role_words), dedupe(locations)

    if ordered:
        try:
            async with get_db_context() as db:
                total_runs = (
                    await db.scalar(select(func.count()).select_from(ScraperRun)) or 0
                )
        except Exception:
            total_runs = 0
        width = C.FETCH_KEYWORDS_LIMIT
        offset = (total_runs * width) % len(ordered)
        rotated = ordered[offset:] + ordered[:offset]
        keywords = rotated[:width]
    else:
        keywords = role_words or [
            "software engineer",
            "developer",
            "data scientist",
            "product manager",
        ]
    if not locations:
        locations = ["India", "Remote", "Bangalore", "Mumbai"]
    return keywords, locations


async def _flag_reposts(db, dedup_key: str, description: str = "") -> int:
    """Same posting resurfaced (JD-confirmed): warn on applications already past
    discovery so the human decides re-apply vs hide. Returns flagged count."""
    from app.database.models import Application, ApplicationStatus
    from app.utils.dedupe import jd_duplicate

    matches = (
        await db.execute(
            select(Application, Job)
            .join(Job, Job.id == Application.job_id)
            .where(
                Application.status.in_(
                    [
                        ApplicationStatus.APPLIED,
                        ApplicationStatus.INTERVIEW,
                        ApplicationStatus.OFFERED,
                    ]
                )
            )
        )
    ).all()
    flagged = 0
    for app, job in matches:
        from app.utils.dedupe import job_fingerprint as _fp

        stored = job.dedup_key or _fp(job.title, job.company)
        if stored == dedup_key and jd_duplicate(job.description, description):
            if not app.duplicate_warning:
                app.duplicate_warning = True
                flagged += 1
    if flagged:
        await db.flush()
        logger.info("repost_warnings", key=dedup_key[:60], flagged=flagged)
    return flagged


async def _wanted_locations(db) -> list:
    """Union of all active users' preferred locations for insert-time filtering."""
    from app.database.models import User

    locs: list = []
    result = await db.execute(select(User).where(User.is_active == True))
    for user in result.scalars().all():
        locs.extend((user.preferences or {}).get("locations") or [])
    return locs


async def run_daily_scrape(source_filter: Optional[str] = None) -> int:
    from app.agents.fetcher.linkedin_guest import fetch_linkedin_jobs
    from app.agents.fetcher.naukri import fetch_naukri_jobs

    run_started_at = datetime.utcnow()
    total_new = 0
    sources = ["linkedin", "naukri"]
    if source_filter:
        sources = [source_filter]

    for source in sources:
        logger.info("scrape_source_start", source=source)
        if not getattr(settings, f"SCRAPE_{source.upper()}_ENABLED", True):
            logger.info("scrape_source_disabled", source=source)
            continue
        if scraper_pool.is_frozen(source):
            logger.info("scraper_frozen_skipping", source=source)
            continue

        jobs_found, jobs_new = 0, 0
        run_id = None
        logger.info("scrape_creating_run", source=source)
        async with get_db_context() as db:
            run = ScraperRun(
                source=source,
                status=ScraperStatus.RUNNING,
                started_at=datetime.utcnow(),
            )
            db.add(run)
            await db.flush()
            run_id = run.id
            await db.commit()

        try:
            keywords, locations = await _scrape_queries(source)
            logger.info(
                "scrape_queries", source=source, keywords=keywords, locations=locations
            )
            try:
                if source == "linkedin":
                    jobs = await asyncio.wait_for(
                        fetch_linkedin_jobs(keywords, locations),
                        timeout=C.SCRAPE_RUN_TIMEOUT_SECONDS,
                    )
                elif source == "naukri":
                    jobs = await asyncio.wait_for(
                        fetch_naukri_jobs(keywords, locations),
                        timeout=C.SCRAPE_RUN_TIMEOUT_SECONDS,
                    )
                else:
                    continue
            except asyncio.TimeoutError:
                raise RuntimeError(
                    f"{source} scrape exceeded {C.SCRAPE_RUN_TIMEOUT_SECONDS}s — "
                    "partial results discarded, rotation continues next run"
                )
            jobs_found = len(jobs)

            from sqlalchemy.dialects.postgresql import insert as pg_insert

            from app.utils.skills import location_ok
            from app.utils.dedupe import job_fingerprint, jd_duplicate

            async with get_db_context() as db:
                wanted = await _wanted_locations(db)
                # Coarse-key candidates with descriptions for JD similarity check
                existing_rows = (
                    await db.execute(
                        select(Job.id, Job.dedup_key, Job.description).where(
                            Job.dedup_key.is_not(None)
                        )
                    )
                ).all()
                by_key: dict = {}
                for jid, key, desc in existing_rows:
                    by_key.setdefault(key, []).append((jid, desc or ""))
                rows = []
                skipped = 0
                dupes = 0
                for job_data in jobs:
                    if not location_ok(job_data.get("location"), wanted):
                        skipped += 1
                        continue
                    row = {k: v for k, v in job_data.items() if hasattr(Job, k)}
                    row["dedup_key"] = job_fingerprint(
                        row.get("title"), row.get("company")
                    )
                    # Same title+company is only a candidate — the JD decides.
                    # Different teams, different JD → kept as a separate posting.
                    is_dupe = any(
                        jd_duplicate(row.get("description"), desc)
                        for _, desc in by_key.get(row["dedup_key"], [])
                    )
                    if is_dupe:
                        dupes += 1
                        await _flag_reposts(
                            db, row["dedup_key"], row.get("description")
                        )
                        continue
                    by_key.setdefault(row["dedup_key"], []).append(
                        (None, row.get("description") or "")
                    )
                    row.setdefault("fetched_at", datetime.utcnow())
                    rows.append(row)
                # Revisit enrichment: same source+id seen before with a thin
                # snippet, now carrying the full JD → upgrade stored text+tags
                enriched = 0
                if rows:
                    from app.utils.skills import merge_skills

                    have = {(r.get("source"), r.get("source_job_id")) for r in rows}
                    existing = (
                        (
                            await db.execute(
                                select(Job).where(
                                    Job.source == source,
                                    Job.source_job_id.in_([sid for _, sid in have]),
                                )
                            )
                        )
                        .scalars()
                        .all()
                    )
                    for job in existing:
                        fresh = next(
                            (
                                r
                                for r in rows
                                if r.get("source_job_id") == job.source_job_id
                            ),
                            None,
                        )
                        if (
                            fresh
                            and len(fresh.get("description") or "")
                            > len(job.description or "") + 200
                        ):
                            job.description = fresh["description"]
                            job.skills_required = merge_skills(
                                job.skills_required, fresh.get("skills_required")
                            )
                            enriched += 1
                    if enriched:
                        logger.info(
                            "descriptions_enriched", source=source, enriched=enriched
                        )
                if skipped:
                    logger.info("location_filtered", source=source, skipped=skipped)
                if dupes:
                    logger.info("content_dupes_skipped", source=source, dupes=dupes)
                if rows:
                    result = await db.execute(
                        pg_insert(Job)
                        .values(rows)
                        .on_conflict_do_nothing(
                            index_elements=["source", "source_job_id"]
                        )
                    )
                    jobs_new = result.rowcount or 0
                await db.commit()

            if jobs_new > 0:
                from app.agents.graph import run_scoring_pipeline

                await run_scoring_pipeline(source)

            scraper_pool.record_success(source)
            async with get_db_context() as db:
                result = await db.execute(
                    select(ScraperRun).where(ScraperRun.id == run_id)
                )
                run = result.scalar_one_or_none()
                if run:
                    run.status = ScraperStatus.SUCCESS
                    run.jobs_found = jobs_found
                    run.jobs_new = jobs_new
                    run.completed_at = datetime.utcnow()
                    await db.commit()
        except BlockedError as e:
            scraper_pool.record_failure(source)
            async with get_db_context() as db:
                result = await db.execute(
                    select(ScraperRun).where(ScraperRun.id == run_id)
                )
                run = result.scalar_one_or_none()
                if run:
                    run.status = ScraperStatus.FROZEN
                    run.error = str(e)
                    run.frozen_until = datetime.utcnow() + timedelta(
                        hours=settings.SCRAPE_FREEZE_HOURS
                    )
                    run.completed_at = datetime.utcnow()
                    await db.commit()
        except Exception as e:
            scraper_pool.record_failure(source)
            msg = str(e)
            is_blocked = "403" in msg or "429" in msg or "blocked" in msg.lower()
            async with get_db_context() as db:
                result = await db.execute(
                    select(ScraperRun).where(ScraperRun.id == run_id)
                )
                run = result.scalar_one_or_none()
                if run:
                    run.status = (
                        ScraperStatus.FROZEN if is_blocked else ScraperStatus.FAILED
                    )
                    run.error = msg
                    if is_blocked:
                        run.frozen_until = datetime.utcnow() + timedelta(
                            hours=settings.SCRAPE_FREEZE_HOURS
                        )
                    run.jobs_found = jobs_found
                    run.jobs_new = jobs_new
                    run.completed_at = datetime.utcnow()
                    await db.commit()

        total_new += jobs_new
        logger.info(
            "scrape_completed", source=source, jobs_found=jobs_found, new=jobs_new
        )

    await _send_digests(run_started_at)
    return total_new


async def _send_digests(run_started_at: datetime) -> None:
    """Email each user their newly discovered above-threshold jobs with match scores."""
    from app.database.models import User, JobScore
    from app.services.notification import send_job_digest_email

    try:
        async with get_db_context() as db:
            users = (
                (await db.execute(select(User).where(User.is_active == True)))
                .scalars()
                .all()
            )
            for user in users:
                rows = (
                    await db.execute(
                        select(Job, JobScore)
                        .join(JobScore, JobScore.job_id == Job.id)
                        .where(
                            JobScore.user_id == user.id,
                            JobScore.threshold_met == True,  # noqa: E712
                            JobScore.scored_at >= run_started_at,
                        )
                        .order_by(JobScore.score.desc())
                    )
                ).all()
                if not rows:
                    logger.info("digest_empty", user=user.email)
                    continue
                jobs = [
                    {
                        "title": job.title,
                        "company": job.company,
                        "location": job.location,
                        "score": f"{score.score:.0f}%",
                        "matched": ", ".join(score.matched_skills or [])[:200],
                        "url": job.job_url or "#",
                    }
                    for job, score in rows
                ]
                await send_job_digest_email(user.email, user.name or user.email, jobs)
                await asyncio.sleep(C.EMAIL_SEND_GAP_SECONDS)
    except Exception as e:
        logger.error("digest_failed", error=str(e)[:200])
