#!/usr/bin/env python3
"""
Standalone scraper worker — decoupled from the FastAPI API process.

Run via:
  python worker.py --once                 # single global scrape (all users)
  python worker.py --tick                 # cron tick: only users whose schedule is due
  python worker.py --user email@x.com     # scrape for one user
  python worker.py --loop --interval 900  # loop every 15 min, checking due users

Designed for free cron hosts that run a command or hit an HTTP endpoint:
  - Render Cron Job: `python worker.py --tick`
  - GitHub Actions / cron-job.org: `curl -X POST https://api.example.com/api/v1/cron/tick -H "X-Cron-Secret: $CRON_SECRET"`
  - Local cron: `*/15 * * * * /usr/bin/python /app/worker.py --tick`

This process owns the heavy scraping work; the API process stays light and
never blocks on Playwright.
"""

import argparse
import asyncio
import sys


async def _ensure_pools():
    from app.services.scraper_pool import scraper_pool
    from app.services.camoufox_pool import camoufox_pool

    try:
        await scraper_pool.start()
    except Exception as e:
        print(f"[worker] scraper_pool start failed: {e}", file=sys.stderr)
    try:
        await camoufox_pool.start()
    except Exception as e:
        print(f"[worker] camoufox_pool start failed: {e}", file=sys.stderr)


async def _run_once(source=None):
    await _ensure_pools()
    from app.services.scheduler import run_daily_scrape

    total = await run_daily_scrape(source)
    print(f"[worker] global scrape done: new={total} source={source or 'all'}")
    return total


async def _run_tick(source=None):
    await _ensure_pools()
    from app.utils.time import utcnow_naive as utcnow
    from sqlalchemy import select
    from app.database.session import get_db_context
    from app.database.models import ScraperRun, ScraperStatus
    from app.services.scheduler import get_due_users, run_scrape_for_users, run_daily_scrape
    from app.services.scraper_pool import scraper_pool

    total = 0
    async with get_db_context() as db:
        result = await db.execute(
            select(ScraperRun.source)
            .where(
                ScraperRun.status == ScraperStatus.FROZEN,
                ScraperRun.frozen_until.is_not(None),
                ScraperRun.frozen_until <= utcnow(),
            )
            .distinct()
        )
        expired = result.scalars().all()
    for src in expired:
        if scraper_pool.is_frozen(src):
            print(f"[worker] tick: frozen source not yet recoverable: {src}")
            continue
        print(f"[worker] tick: retrying expired frozen source: {src}")
        total += await run_daily_scrape(src)

    async with get_db_context() as db:
        due = await get_due_users(db)
    if not due:
        if total > 0:
            return total
        print("[worker] tick: no users due")
        return 0
    ids = [str(u.id) for u in due]
    print(f"[worker] tick: due users={[u.email for u in due]} ids={ids}")
    total += await run_scrape_for_users(ids, source_filter=source)
    print(f"[worker] tick done: new={total}")
    return total


async def _run_user(email, source=None):
    await _ensure_pools()
    from sqlalchemy import select
    from app.database.session import get_db_context
    from app.database.models import User
    from app.services.scheduler import run_scrape_for_users

    async with get_db_context() as db:
        result = await db.execute(select(User).where(User.email == email))
        user = result.scalar_one_or_none()
        if not user:
            print(f"[worker] user not found: {email}", file=sys.stderr)
            sys.exit(1)
        uid = str(user.id)
    total = await run_scrape_for_users([uid], source_filter=source)
    print(f"[worker] user scrape done: {email} new={total}")
    return total


async def _loop(interval: int, source=None):
    import signal

    stop = asyncio.Event()

    def _handler(*_):
        stop.set()

    try:
        signal.signal(signal.SIGTERM, _handler)
        signal.signal(signal.SIGINT, _handler)
    except Exception:
        pass
    print(f"[worker] loop start: interval={interval}s (tick mode)")
    while not stop.is_set():
        try:
            await _run_tick(source)
        except Exception as e:
            print(f"[worker] tick error: {e}", file=sys.stderr)
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue
    print("[worker] loop stopped")


def main():
    p = argparse.ArgumentParser(description="Job Hunter scraper worker")
    p.add_argument("--once", action="store_true", help="single global scrape")
    p.add_argument(
        "--tick", action="store_true", help="cron tick: scrape only due users"
    )
    p.add_argument("--loop", action="store_true", help="loop tick every interval")
    p.add_argument(
        "--interval",
        type=int,
        default=900,
        help="loop interval seconds (default 900 = 15 min)",
    )
    p.add_argument("--user", type=str, default=None, help="email of user to scrape for")
    p.add_argument(
        "--source",
        type=str,
        default=None,
        choices=["linkedin", "naukri"],
        help="limit to one source",
    )
    args = p.parse_args()

    if args.user:
        asyncio.run(_run_user(args.user, args.source))
    elif args.tick:
        asyncio.run(_run_tick(args.source))
    elif args.loop:
        asyncio.run(_loop(args.interval, args.source))
    elif args.once:
        asyncio.run(_run_once(args.source))
    else:
        p.print_help()
        sys.exit(2)


if __name__ == "__main__":
    main()
