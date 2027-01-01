#!/usr/bin/env python3
"""Live smoke: one LinkedIn guest search page + detail fetches (no DB writes)."""
from __future__ import annotations

import asyncio
import sys

from app import constants as C
from app.agents.fetcher.linkedin_guest import LinkedInGuestFetcher
from app.services.scraper_pool import scraper_pool
from app.utils.linkedin_jd import (
    is_linkedin_auth_wall,
    linkedin_description_usable,
)


async def main() -> int:
    await scraper_pool.start()
    try:
        fetcher = LinkedInGuestFetcher()
        jobs = await fetcher._fetch_page("software engineer", "Bangalore", 0)
    finally:
        await scraper_pool.stop()

    if not jobs:
        print("FAIL: no job cards returned from LinkedIn guest search")
        return 1

    with_desc = [j for j in jobs if (j.get("description") or "").strip()]
    detail_cap = min(C.LINKEDIN_DETAIL_CAP, len(jobs))
    print(f"cards={len(jobs)} with_description={len(with_desc)} detail_cap={detail_cap}")

    failures = []
    for j in with_desc[:detail_cap]:
        desc = j["description"]
        if is_linkedin_auth_wall(desc):
            failures.append(
                (j.get("source_job_id"), "auth_wall", desc[:120].replace("\n", " "))
            )
        elif not linkedin_description_usable(desc, min_chars=C.JD_MIN_FULL_CHARS):
            failures.append(
                (
                    j.get("source_job_id"),
                    "too_short_or_invalid",
                    f"len={len(desc)}",
                )
            )

    if failures:
        print("FAIL: bad descriptions:")
        for item in failures:
            print(" ", item)
        return 1

    sample = with_desc[0] if with_desc else jobs[0]
    print("PASS: live LinkedIn scrape descriptions look valid")
    print(
        f"sample job_id={sample.get('source_job_id')} "
        f"title={sample.get('title')!r} company={sample.get('company')!r} "
        f"desc_len={len(sample.get('description') or '')}"
    )
    snippet = (sample.get("description") or "")[:280].replace("\n", " ")
    print(f"sample_snippet={snippet!r}...")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))