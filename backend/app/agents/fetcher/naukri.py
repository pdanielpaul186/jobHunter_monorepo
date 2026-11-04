import asyncio
import re
from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta

from app.agents.fetcher.base_fetcher import BaseFetcher
from app.services.camoufox_pool import camoufox_pool
from app.services.scraper_pool import BlockedError
from app.config import get_settings
from app import constants as C
from app.utils.skills import normalize_skills
from app.utils.time import utcnow_naive as _utcnow
import structlog

settings = get_settings()
logger = structlog.get_logger()


class NaukriFetcher(BaseFetcher):
    """Naukri via Camoufox stealth browser + HTML search pages.

    The JSON API and plain Chromium are both stopped by Akamai; the patched
    Firefox with humanized behavior passes.
    """

    def __init__(self):
        super().__init__("naukri")

    def _slug(self, text: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
        return slug or "jobs"

    def _search_url(self, keyword: str, location: str) -> str:
        return f"https://www.naukri.com/{self._slug(keyword)}-jobs-in-{self._slug(location)}"

    async def fetch(
        self, keywords: List[str] = None, locations: List[str] = None
    ) -> List[Dict[str, Any]]:
        keywords = keywords or [
            "software engineer",
            "developer",
            "data scientist",
            "product manager",
        ]
        locations = locations or [
            "bangalore",
            "mumbai",
            "delhi",
            "hyderabad",
            "pune",
            "chennai",
            "remote",
        ]

        all_jobs = []
        self._details_this_run = 0
        for keyword in keywords[: C.FETCH_KEYWORDS_LIMIT]:
            for location in locations[: C.FETCH_LOCATIONS_LIMIT]:
                try:
                    jobs = await self._fetch_page(keyword, location)
                except BlockedError:
                    raise
                except Exception as e:
                    logger.warning(
                        "naukri_page_failed",
                        keyword=keyword,
                        location=location,
                        error=str(e)[:150],
                    )
                    jobs = []
                all_jobs.extend(jobs)
                await asyncio.sleep(C.FETCH_SLEEP_SECONDS)

        return all_jobs

    async def _fetch_page(self, keyword: str, location: str) -> List[Dict[str, Any]]:
        url = self._search_url(keyword, location)
        jobs = []

        async with camoufox_pool.get_page(
            limit_per_hour=settings.SCRAPE_RATE_LIMIT_NAUKRI
        ) as page:
            try:
                await page.goto(
                    url,
                    wait_until="domcontentloaded",
                    timeout=settings.SCRAPE_TIMEOUT * 1000,
                )
            except Exception as e:
                logger.warning("goto_failed", url=url, error=str(e)[:150])
                return jobs

            await self._assert_not_blocked(page, self.source)

            try:
                await page.wait_for_selector("div.srp-jobtuple-wrapper", timeout=20000)
            except Exception:
                logger.warning("no_job_cards_found", keyword=keyword, location=location)
                return jobs

            # Human-like scroll to trigger lazy content
            await page.evaluate("() => window.scrollBy(0, 1200)")
            await page.wait_for_timeout(1500)

            cards = await page.locator("div.srp-jobtuple-wrapper").all()
            for card in cards[: C.RESULTS_PER_PAGE_NAUKRI]:
                try:
                    job = await self._parse_card(card)
                    if job:
                        jobs.append(job)
                except Exception as e:
                    logger.warning("parse_card_failed", error=str(e)[:150])

            # Phase 2: full description from the job page (card snippets truncate
            # mid-sentence, hiding skills). Capped per run for rate limits.
            detail_budget = max(
                0, C.NAUKRI_DETAIL_CAP - getattr(self, "_details_this_run", 0)
            )
            done = 0
            for job in jobs:
                if done >= detail_budget:
                    break
                if not job.get("job_url"):
                    continue
                done += 1
                try:
                    await page.goto(
                        job["job_url"], timeout=settings.SCRAPE_TIMEOUT * 1000
                    )
                    await page.wait_for_timeout(2000)
                    await self._assert_not_blocked(page, self.source)
                    desc = await self._extract_full_description(page)
                    if desc and (
                        len(desc) >= C.JD_MIN_FULL_CHARS
                        or len(desc) > len(job.get("description") or "")
                    ):
                        job["description"] = desc
                except Exception as e:
                    logger.warning(
                        "detail_failed", job_id=job["source_job_id"], error=str(e)[:120]
                    )
                if done % 5 == 0:
                    logger.info("naukri_details_progress", done=done)
            self._details_this_run = getattr(self, "_details_this_run", 0) + done

        logger.info(
            "naukri_page_done", keyword=keyword, location=location, jobs=len(jobs)
        )
        return jobs

    _DESC_SELECTORS = (
        "section[class*=job-desc]",
        "section.job-desc",
        "div[class*=job-description]",
        "div[class*=job-desc]",
        "#job-description",
    )

    async def _extract_full_description(self, page) -> str:
        text = await self._try_description(page)
        if len(text) >= C.JD_MIN_FULL_CHARS:
            return text[: C.JOB_DESC_MAX_CHARS]
        # Lazy-loaded JD: Naukri often renders the description only after
        # scrolling. Scroll to the bottom, then try the selectors again.
        try:
            await page.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
            await page.wait_for_timeout(1500)
            text = await self._try_description(page)
        except Exception:
            pass
        return text[: C.JOB_DESC_MAX_CHARS] if len(text) >= 100 else ""

    async def _try_description(self, page) -> str:
        try:
            await page.wait_for_selector(self._DESC_SELECTORS[0], timeout=6000)
        except Exception:
            pass
        best = ""
        for sel in self._DESC_SELECTORS:
            try:
                loc = page.locator(sel).first
                if await loc.count() == 0:
                    continue
                text = (await loc.inner_text(timeout=5000)).strip()
            except Exception:
                continue
            if len(text) > len(best):
                best = text
            if len(text) >= 100:
                break
        return best

    async def _parse_card(self, card) -> Optional[Dict[str, Any]]:
        job_id = await card.get_attribute("data-job-id")

        title_el = card.locator("a.title").first
        title = (await title_el.get_attribute("title")) or (await title_el.inner_text())
        href = (await title_el.get_attribute("href")) or ""
        job_url = href.split("?")[0] if href else ""

        if not job_id:
            m = re.search(r"(\d{8,})", job_url)
            job_id = m.group(1) if m else None
        if not job_id or not title:
            return None

        async def text_of(selector: str) -> str:
            try:
                el = card.locator(selector).first
                if await el.count() == 0:
                    return ""
                return (
                    (await el.get_attribute("title")) or (await el.inner_text()) or ""
                )
            except Exception:
                return ""

        company = await text_of("a.comp-name")
        location = await text_of("span.locWdth")
        experience = await text_of("span.expwdth")
        description = await text_of("span.job-desc")
        salary = await text_of("span.sal-wrap span")
        posted_text = await text_of("span.job-post-day")

        posted_at = self._parse_posted_age(posted_text)
        if posted_at is None:
            return None  # older than 24h (or unreadable) — skip stale listings

        tags = await card.locator("ul.tags-gt li").all_inner_texts()
        skills = normalize_skills([t.strip() for t in tags])

        salary_min, salary_max = self._parse_salary(salary)

        return {
            "source": self.source,
            "source_job_id": str(job_id),
            "job_url": job_url or None,
            "title": title.strip(),
            "company": (company or "").strip(),
            "location": (location or "").strip(),
            "description": (description or "").strip(),
            "requirements": f"Experience: {experience}".strip(),
            "salary_min": salary_min,
            "salary_max": salary_max,
            "job_type": None,
            "posted_at": posted_at,
            "skills_required": skills,
        }

    def _parse_posted_age(self, text: str) -> Optional[datetime]:
        """Keep only listings from the past 3 days. Returns posted datetime or None to skip."""
        t = (text or "").lower().strip()
        if not t:
            return None
        now = _utcnow()
        if any(k in t for k in ("just now", "few", "minute", "hour", "today")):
            return now
        m = re.search(r"(\d+)\s*day", t)
        if m and int(m.group(1)) <= 3:
            return now - timedelta(days=int(m.group(1)))
        return None


async def fetch_naukri_jobs(
    keywords: List[str] | None = None, locations: List[str] | None = None
) -> List[Dict[str, Any]]:
    fetcher = NaukriFetcher()
    return await fetcher.fetch(keywords, locations)
