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
from app.utils.time import utcnow_naive as _utcnow
from app.utils.naukri_url import absolute_naukri_url, normalize_job_row_for_storage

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
                run.completed_at = _utcnow()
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
    from app.utils.schedule import clean_times, resolve_timezone

    prefs = user.preferences or {}
    if not prefs.get("scrape_enabled", True):
        return False
    times = clean_times(prefs.get("scrape_times")) or ["08:00", "20:00"]
    tz_str = resolve_timezone(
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
    last = user.last_scrape_trigger_at
    if last is not None and last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    for tm in times:
        try:
            h, m = map(int, str(tm).strip().split(":"))
            scheduled = now_local.replace(hour=h, minute=m, second=0, microsecond=0)
            # Catch up for the rest of the local day. Worker ticks sleep after
            # each run, so a 15-minute window can be skipped when a tick is late.
            if now_local >= scheduled:
                if last is not None:
                    last_local = last.astimezone(tz)
                    if last_local >= scheduled:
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


async def _load_users(user_ids: list[str]) -> list:
    from app.database.models import User

    uuids = []
    for uid in user_ids:
        try:
            uuids.append(UUID(uid))
        except Exception:
            continue
    if not uuids:
        return []
    async with get_db_context() as db:
        result = await db.execute(select(User).where(User.id.in_(uuids)))
        return result.scalars().all()


async def run_scrape_for_users(
    user_ids: list[str], source_filter: Optional[str] = None
) -> int:
    users = await _load_users(user_ids)
    if not users:
        return 0
    async with get_db_context() as db:
        for u in users:
            u.last_scrape_trigger_at = _utcnow()
        await db.commit()
        logger.info(
            "per_user_scrape_start", users=[u.email for u in users], count=len(users)
        )
    return await run_daily_scrape(source_filter, users=users)


async def _thaw_source_if_expired(db, source: str) -> None:
    """If the last DB freeze window ended, reset the in-memory breaker."""
    from app.database.models import ScraperRun, ScraperStatus

    last = (
        await db.execute(
            select(ScraperRun)
            .where(ScraperRun.source == source)
            .order_by(ScraperRun.started_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if (
        last
        and last.status == ScraperStatus.FROZEN
        and last.frozen_until
        and last.frozen_until <= _utcnow()
    ):
        scraper_pool.reset_source(source)


def _user_id_uuid(user_id) -> Optional[UUID]:
    if user_id is None:
        return None
    if isinstance(user_id, UUID):
        return user_id
    return UUID(str(user_id))


async def trigger_manual_scrape(
    source: Optional[str] = None,
    triggered_by: Optional[str] = None,
    force: bool = False,
):
    logger.info(
        "manual_scrape_start",
        source=source or "all",
        triggered_by=triggered_by,
        force=force,
    )
    users = None
    if triggered_by:
        loaded = await _load_users([str(triggered_by)])
        if not loaded:
            logger.warning(
                "manual_scrape_aborted",
                reason="trigger_user_not_found",
                id=triggered_by,
            )
            return
        users = loaded
        async with get_db_context() as db:
            for u in users:
                u.last_scrape_trigger_at = _utcnow()
            await db.commit()
    total_new = await run_daily_scrape(source, users=users, force=force)
    logger.info("manual_scrape_done", source=source or "all", new_jobs=total_new)
    if total_new == 0 and triggered_by:
        try:
            async with get_db_context() as db:
                from app.database.models import User

                uid = _user_id_uuid(triggered_by)
                if not uid:
                    raise ValueError("missing triggered_by")
                result = await db.execute(select(User).where(User.id == uid))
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

                uid = _user_id_uuid(triggered_by)
                if not uid:
                    raise ValueError("missing triggered_by")
                result = await db.execute(select(User).where(User.id == uid))
                user = result.scalar_one_or_none()
                if user:
                    user.last_scrape_trigger_at = _utcnow()
                    await db.commit()
        except Exception as e:
            logger.warning("cooldown_set_failed", error=str(e)[:150])


def _dedupe(items) -> list:
    seen, out = set(), []
    for i in items:
        k = str(i).strip()
        if k and k.lower() not in seen:
            seen.add(k.lower())
            out.append(k)
    return out


def _user_has_profile(user) -> bool:
    if user.skills:
        return True
    prefs = user.preferences or {}
    if prefs.get("locations"):
        return True
    return bool((user.resume_text or "").strip())


async def _queries_for_user(user) -> tuple[list, list]:
    """Build search queries for ONE user, anchored on their PRIMARY skills.

    Each user gets their own pass so no user's results are diluted by another
    user's mix. Keyword order = rotated PRIMARY skills only; secondary skills
    are appended INTO the same query string (never searched as standalone
    entities, since standalone secondaries pull jobs that don't match the
    user's profile). Both lists rotate across runs within the
    FETCH_KEYWORDS_LIMIT width so repeated scrapes vary coverage.
    """
    from app.database.models import ScraperRun

    prefs = user.preferences or {}
    primaries = _dedupe(prefs.get("primary_skills") or [])
    primary_set = {str(s).lower() for s in primaries}
    secondaries = _dedupe(
        [s for s in (user.skills or []) if str(s).lower() not in primary_set]
    )
    role_words = _dedupe(
        (prefs.get("roles") or [])
        + (prefs.get("keywords") or [])
        + ([prefs["current_title"]] if prefs.get("current_title") else [])
    )
    locations = _dedupe(prefs.get("locations") or [])

    if primaries:
        width = C.FETCH_KEYWORDS_LIMIT
        sec_per_q = C.FETCH_SECONDARIES_PER_QUERY
        try:
            async with get_db_context() as db:
                total_runs = (
                    await db.scalar(select(func.count()).select_from(ScraperRun))
                    or 0
                )
        except Exception:
            total_runs = 0
        offset = (total_runs * width) % len(primaries)
        pri_rot = primaries[offset:] + primaries[:offset]
        if secondaries:
            sec_offset = (total_runs * sec_per_q) % len(secondaries)
            sec_rot = secondaries[sec_offset:] + secondaries[:sec_offset]
        else:
            sec_rot = []
        keywords = []
        si = 0
        for p in pri_rot[:width]:
            if not sec_rot:
                keywords.append(p)
                continue
            chunk = []
            for _ in range(sec_per_q):
                k = sec_rot[si % len(sec_rot)]
                si += 1
                if k.lower() not in [c.lower() for c in chunk]:
                    chunk.append(k)
            keywords.append(" ".join([p] + chunk))
    else:
        keywords = role_words or [
            "software engineer",
            "developer",
            "data scientist",
            "product manager",
        ]
    if not locations:
        locations = ["India", "Remote", "Bangalore", "Mumbai"]
    if len(locations) > C.FETCH_LOCATIONS_LIMIT:
        # Rotate so the FETCH_LOCATIONS_LIMIT-wide slice covers different
        # cities each run instead of only the first entries.
        try:
            async with get_db_context() as db:
                total_runs = (
                    await db.scalar(select(func.count()).select_from(ScraperRun))
                    or 0
                )
        except Exception:
            total_runs = 0
        loc_off = (total_runs * C.FETCH_LOCATIONS_LIMIT) % len(locations)
        locations = locations[loc_off:] + locations[:loc_off]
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


async def _score_inserted_after_failure(source: str) -> None:
    """Score jobs committed by earlier passes when a later pass fails or
    times out, so partial results aren't left unscored."""
    try:
        from app.agents.graph import run_scoring_pipeline

        await run_scoring_pipeline(source)
    except Exception as e:  # never mask the original run failure
        logger.warning("scoring_after_failure_skipped", source=source, error=str(e))


async def run_daily_scrape(
    source_filter: Optional[str] = None,
    users: Optional[list] = None,
    force: bool = False,
) -> int:
    from app.database.models import User
    from app.agents.fetcher.linkedin_guest import fetch_linkedin_jobs
    from app.agents.fetcher.naukri import fetch_naukri_jobs

    run_started_at = _utcnow()
    total_new = 0
    if users is None:
        async with get_db_context() as db:
            result = await db.execute(select(User).where(User.is_active == True))
            users = result.scalars().all()
    if not users:
        logger.info("scrape_no_users", users=0)
        return 0
    sources = ["linkedin", "naukri"]
    if source_filter:
        sources = [source_filter]

    for source in sources:
        logger.info("scrape_source_start", source=source)
        if not getattr(settings, f"SCRAPE_{source.upper()}_ENABLED", True):
            logger.info("scrape_source_disabled", source=source)
            continue
        async with get_db_context() as db:
            await _thaw_source_if_expired(db, source)
        if force:
            scraper_pool.reset_source(source)
        if scraper_pool.is_frozen(source) and not force:
            logger.warning(
                "scraper_frozen_skipping",
                source=source,
                hint="wait for thaw or use Trigger with cooldown bypass (force)",
            )
            continue

        jobs_found, jobs_new = 0, 0
        skipped_total = dupes_total = blank_total = 0
        run_id = None
        logger.info("scrape_creating_run", source=source)
        async with get_db_context() as db:
            run = ScraperRun(
                source=source,
                status=ScraperStatus.RUNNING,
                started_at=_utcnow(),
            )
            db.add(run)
            await db.flush()
            run_id = run.id
            await db.commit()

        try:
            from sqlalchemy.dialects.postgresql import insert as pg_insert

            from app.utils.skills import location_ok
            from app.utils.dedupe import job_fingerprint, jd_duplicate

            # Coarse-key candidates with descriptions for JD similarity check —
            # loaded once per source so later user passes also dedupe against
            # jobs earlier passes inserted.
            async with get_db_context() as db:
                existing_rows = (
                    (
                        await db.execute(
                            select(Job.id, Job.dedup_key, Job.description).where(
                                Job.dedup_key.is_not(None)
                            )
                        )
                    ).all()
                )
            by_key: dict = {}
            for jid, key, desc in existing_rows:
                by_key.setdefault(key, []).append((jid, desc or ""))

            # One pass per DISTINCT user query plan. Users with profiles get
            # their own keywords+locations and run FIRST. Empty profiles only
            # produce a single generic catch-all pass when NO user has a
            # profile (jobs are global and scored for every user regardless of
            # which pass found them, so junk/empty test accounts need no pass).
            profiled = [u for u in users if _user_has_profile(u)]
            fallback = [u for u in users if not _user_has_profile(u)]
            plan_users = profiled if profiled else fallback[:1]
            seen_plans: set = set()
            plans: list = []
            for u in plan_users:
                keywords, locations = await _queries_for_user(u)
                exp_years = (u.preferences or {}).get("experience_years")
                plan_key = (tuple(keywords), tuple(locations), exp_years)
                if plan_key in seen_plans:
                    logger.info(
                        "scrape_user_plan_reused",
                        source=source,
                        user=u.email,
                        keywords=keywords,
                    )
                    continue
                seen_plans.add(plan_key)
                plans.append((u, keywords, locations, exp_years))

            for u, keywords, locations, exp_years in plans:
                logger.info(
                    "scrape_user_queries",
                    source=source,
                    user=u.email,
                    keywords=keywords,
                    locations=locations,
                    experience_years=exp_years,
                )
                try:
                    if source == "linkedin":
                        jobs = await asyncio.wait_for(
                            fetch_linkedin_jobs(keywords, locations),
                            timeout=C.SCRAPE_RUN_TIMEOUT_SECONDS,
                        )
                    elif source == "naukri":
                        jobs = await asyncio.wait_for(
                            fetch_naukri_jobs(
                                keywords, locations, experience_years=exp_years
                            ),
                            timeout=C.SCRAPE_RUN_TIMEOUT_SECONDS,
                        )
                    else:
                        break
                except asyncio.TimeoutError:
                    raise RuntimeError(
                        f"{source} scrape for {u.email} exceeded "
                        f"{C.SCRAPE_RUN_TIMEOUT_SECONDS}s — jobs found in "
                        "earlier passes are kept and scored, rotation continues "
                        "next run"
                    )
                jobs_found += len(jobs)

                async with get_db_context() as db:
                    enriched_job_ids: list[str] = []
                    wanted = await _wanted_locations(db)
                    rows = []
                    enrich_candidates: dict[str, dict] = {}
                    linkedin_corrupt_sids: set[str] = set()
                    if source == "linkedin":
                        from app.utils.linkedin_jd import (
                            linkedin_stored_description_corrupt,
                        )

                        corrupt_rows = (
                            await db.execute(
                                select(Job.source_job_id, Job.description).where(
                                    Job.source == "linkedin"
                                )
                            )
                        ).all()
                        linkedin_corrupt_sids = {
                            sid
                            for sid, desc in corrupt_rows
                            if sid
                            and linkedin_stored_description_corrupt(desc)
                        }
                    skipped = 0
                    dupes = 0
                    blank = 0
                    for job_data in jobs:
                        row = {k: v for k, v in job_data.items() if hasattr(Job, k)}
                        row = normalize_job_row_for_storage(row)
                        sid = row.get("source_job_id")
                        desc = row.get("description") or ""
                        if sid and (
                            desc.strip()
                            or source == "linkedin"
                            or sid in linkedin_corrupt_sids
                        ):
                            enrich_candidates[sid] = row
                        if not location_ok(job_data.get("location"), wanted):
                            skipped += 1
                            continue
                        row["dedup_key"] = job_fingerprint(
                            row.get("title"), row.get("company")
                        )
                        # No description and no tags → nothing to score/verify.
                        # Never store a content-less listing (it only becomes
                        # 0% Review spam); re-appears once a scrape carries the
                        # real JD.
                        if not desc.strip() and not (row.get("skills_required") or []):
                            blank += 1
                            continue
                        existing_key = by_key.get(row["dedup_key"], [])
                        described_key = [
                            (jid, d) for jid, d in existing_key if d.strip()
                        ]
                        # Same title+company is only a candidate — the JD
                        # decides. Different teams, different JD → kept as a
                        # separate posting.
                        is_dupe = any(
                            jd_duplicate(row.get("description"), d)
                            for _, d in existing_key
                        )
                        # Same title+company repost whose snippet can't prove a
                        # different JD (e.g. LinkedIn reposts scraped without a
                        # description) → treat as the same role, don't re-insert.
                        if is_dupe or (not desc.strip() and described_key):
                            dupes += 1
                            await _flag_reposts(
                                db, row["dedup_key"], row.get("description")
                            )
                            continue
                        by_key.setdefault(row["dedup_key"], []).append(
                            (None, row.get("description") or "")
                        )
                        row.setdefault("fetched_at", _utcnow())
                        rows.append(row)
                    # Revisit enrichment: same source+id seen before with a thin
                    # snippet, now carrying the full JD → upgrade stored text+tags
                    enriched = 0
                    if enrich_candidates:
                        from app.utils.skills import merge_skills
                        from app.utils.linkedin_jd import (
                            linkedin_enrichment_description,
                            linkedin_stored_description_corrupt,
                        )

                        existing = (
                            (
                                await db.execute(
                                    select(Job).where(
                                        Job.source == source,
                                        Job.source_job_id.in_(
                                            list(enrich_candidates.keys())
                                        ),
                                    )
                                )
                            )
                            .scalars()
                            .all()
                        )
                        for job in existing:
                            fresh = enrich_candidates.get(job.source_job_id)
                            if not fresh:
                                continue
                            stored_corrupt = job.source == "linkedin" and (
                                linkedin_stored_description_corrupt(job.description)
                            )
                            if job.source == "naukri" and fresh.get("job_url"):
                                fixed = absolute_naukri_url(fresh["job_url"])
                                if fixed and job.job_url != fixed:
                                    job.job_url = fixed
                            new_desc = None
                            if job.source == "linkedin":
                                new_desc = linkedin_enrichment_description(
                                    job.description,
                                    fresh.get("description"),
                                    min_full_chars=C.JD_MIN_FULL_CHARS,
                                )
                            elif (
                                len(fresh.get("description") or "")
                                > len(job.description or "") + 200
                            ):
                                new_desc = fresh.get("description")
                            if new_desc is not None:
                                job.description = new_desc
                                if job.source == "linkedin" and stored_corrupt:
                                    job.skills_required = list(
                                        fresh.get("skills_required") or []
                                    )
                                else:
                                    job.skills_required = merge_skills(
                                        job.skills_required,
                                        fresh.get("skills_required"),
                                    )
                                enriched += 1
                                enriched_job_ids.append(str(job.id))
                        if enriched:
                            logger.info(
                                "descriptions_enriched",
                                source=source,
                                enriched=enriched,
                            )
                    skipped_total += skipped
                    dupes_total += dupes
                    blank_total += blank
                    if skipped:
                        logger.info(
                            "location_filtered", source=source, skipped=skipped
                        )
                    if dupes:
                        logger.info(
                            "content_dupes_skipped", source=source, dupes=dupes
                        )
                    if blank:
                        logger.info(
                            "blank_listings_skipped", source=source, blank=blank
                        )
                    if rows:
                        result = await db.execute(
                            pg_insert(Job)
                            .values(rows)
                            .on_conflict_do_nothing(
                                index_elements=["source", "source_job_id"]
                            )
                        )
                        jobs_new += result.rowcount or 0
                    await db.commit()
                    if enriched_job_ids:
                        from app.agents.graph import run_scoring_pipeline

                        try:
                            await run_scoring_pipeline(
                                job_ids=enriched_job_ids,
                                rescoring=True,
                            )
                        except Exception as e:
                            logger.error(
                                "enrichment_rescore_failed",
                                source=source,
                                count=len(enriched_job_ids),
                                error=str(e)[:200],
                            )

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
                    run.frozen_until = None
                    run.error = None
                    run.completed_at = _utcnow()
                    await db.commit()
        except BlockedError as e:
            scraper_pool.record_failure(source)
            if jobs_new > 0:
                await _score_inserted_after_failure(source)
            async with get_db_context() as db:
                result = await db.execute(
                    select(ScraperRun).where(ScraperRun.id == run_id)
                )
                run = result.scalar_one_or_none()
                if run:
                    run.status = ScraperStatus.FROZEN
                    run.error = str(e)
                    run.frozen_until = _utcnow() + timedelta(
                        hours=settings.SCRAPE_FREEZE_HOURS
                    )
                    run.completed_at = _utcnow()
                    await db.commit()
        except Exception as e:
            scraper_pool.record_failure(source)
            msg = str(e)
            is_blocked = "403" in msg or "429" in msg or "blocked" in msg.lower()
            if jobs_new > 0:
                await _score_inserted_after_failure(source)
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
                        run.frozen_until = _utcnow() + timedelta(
                            hours=settings.SCRAPE_FREEZE_HOURS
                        )
                    run.jobs_found = jobs_found
                    run.jobs_new = jobs_new
                    run.completed_at = _utcnow()
                    await db.commit()

        total_new += jobs_new
        logger.info(
            "scrape_completed",
            source=source,
            jobs_found=jobs_found,
            jobs_new=jobs_new,
            location_skipped=skipped_total,
            dupes_skipped=dupes_total,
            blank_skipped=blank_total,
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
