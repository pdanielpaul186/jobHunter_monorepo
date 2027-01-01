#!/usr/bin/env python3
"""Clear corrupt LinkedIn job descriptions so the next scrape can refill them.

Usage (from repo root, with stack up):
  docker compose exec backend python scripts/remediate_linkedin_descriptions.py
  docker compose exec backend python scripts/remediate_linkedin_descriptions.py --dry-run

Clears corrupt text and removes stale scores only. Run a LinkedIn job scrape (or wait for
the scheduled scrape) so descriptions and match scores are rebuilt.
"""
from __future__ import annotations

import argparse
import asyncio

from sqlalchemy import select

from app.database.session import get_db_context
from app.database.models import Job, JobScore
from app.utils.linkedin_jd import linkedin_stored_description_corrupt


async def main(dry_run: bool) -> int:
    cleared = 0
    async with get_db_context() as db:
        rows = (
            await db.execute(select(Job).where(Job.source == "linkedin"))
        ).scalars().all()
        for job in rows:
            if not linkedin_stored_description_corrupt(job.description):
                continue
            cleared += 1
            if dry_run:
                continue
            job.description = ""
            job.skills_required = []
            scores = (
                await db.execute(
                    select(JobScore).where(JobScore.job_id == job.id)
                )
            ).scalars().all()
            for s in scores:
                await db.delete(s)
        if not dry_run:
            await db.commit()

    print(
        f"{'Would clear' if dry_run else 'Cleared'} {cleared} corrupt LinkedIn description(s)."
    )
    return cleared


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    asyncio.run(main(args.dry_run))