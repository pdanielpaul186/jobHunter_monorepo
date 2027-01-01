import asyncio
import json
import re
from typing import List, Dict, Any, Optional
from urllib.parse import urlencode, quote
from datetime import datetime

from app.agents.fetcher.base_fetcher import BaseFetcher
from app.services.scraper_pool import scraper_pool, BlockedError
from app.config import get_settings
from app import constants as C
from app.utils.linkedin_jd import (
    is_linkedin_auth_wall,
    linkedin_description_usable,
    sanitize_linkedin_description,
)
from bs4 import BeautifulSoup
import structlog

settings = get_settings()
logger = structlog.get_logger()


class LinkedInGuestFetcher(BaseFetcher):
    # Avoid bare `.description` — matches auth interstitials and page chrome.
    _DESC_SELECTORS = (
        ".description__text",
        ".show-more-less-html__markup",
        "div.jobs-description__content",
        "section.jobs-description",
    )

    def __init__(self):
        super().__init__("linkedin")
        self.base_url = C.LINKEDIN_GUEST_URL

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
            "India",
            "Remote",
            "Bangalore",
            "Mumbai",
            "Delhi",
            "Hyderabad",
            "Pune",
            "Chennai",
        ]

        all_jobs = []
        self._details_this_run = 0
        for keyword in keywords[: C.FETCH_KEYWORDS_LIMIT]:  # Limit to avoid rate limits
            for location in locations[: C.FETCH_LOCATIONS_LIMIT]:
                jobs = await self._fetch_page(keyword, location, 0)
                all_jobs.extend(jobs)
                await asyncio.sleep(C.FETCH_SLEEP_SECONDS)

        return all_jobs

    async def _fetch_page(
        self, keyword: str, location: str, start: int
    ) -> List[Dict[str, Any]]:
        params = {
            "keywords": keyword,
            "location": location,
            "start": start,
            "distance": C.LINKEDIN_DISTANCE,
            "f_TPR": C.LINKEDIN_TPR,  # Past week
            "sortBy": C.LINKEDIN_SORT,
        }

        url = f"{self.base_url}?{urlencode(params)}"
        jobs = []

        async with scraper_pool.get_context(self.source) as page:
            if not await self._safe_goto(page, url):
                return jobs
            await self._assert_not_blocked(page, self.source)

            # Wait for job cards to load
            try:
                await page.wait_for_selector(
                    C.JOB_CARD_SELECTOR, timeout=C.JOB_CARD_WAIT_MS
                )
            except Exception:
                logger.warning("no_job_cards_found", keyword=keyword, location=location)
                return jobs

            # Get page content
            content = await page.content()
            soup = BeautifulSoup(content, "html.parser")

            job_cards = soup.select(C.JOB_CARD_SELECTOR)
            for card in job_cards:
                try:
                    job = self._parse_card(card)
                    if job:
                        jobs.append(job)
                except Exception as e:
                    logger.warning("parse_card_failed", error=str(e))

            # Phase 2: full description per job (enables real skill tagging).
            # Capped per run so the hourly rate limiter never parks us for an
            # hour; rotation covers remaining jobs on later runs.
            detail_budget = max(
                0, C.LINKEDIN_DETAIL_CAP - getattr(self, "_details_this_run", 0)
            )
            for i, job in enumerate(jobs):
                if i >= detail_budget:
                    break
                try:
                    async with scraper_pool.get_context(self.source) as detail_page:
                        job["description"] = await self._resolve_description(
                            detail_page,
                            job["source_job_id"],
                            job.get("job_url"),
                        )
                except Exception as e:
                    logger.warning(
                        "detail_failed", job_id=job["source_job_id"], error=str(e)[:120]
                    )
                    job["description"] = job.get("description") or ""
                if (i + 1) % 10 == 0:
                    logger.info("linkedin_details_progress", done=i + 1)
            self._details_this_run = getattr(self, "_details_this_run", 0) + min(
                len(jobs), detail_budget
            )

        return jobs

    async def _resolve_description(
        self, page, job_id: str, job_url: str | None
    ) -> str:
        guest = await self._fetch_description(page, job_id)
        if self._description_acceptable(guest):
            return guest
        if is_linkedin_auth_wall(guest):
            logger.info("linkedin_jd_auth_wall", job_id=job_id, stage="guest_api")
        alt = await self._fetch_listing_description(page, job_url)
        if self._description_acceptable(alt):
            if not self._description_acceptable(guest):
                logger.info(
                    "linkedin_jd_listing_fallback",
                    job_id=job_id,
                    guest_len=len(guest or ""),
                    alt_len=len(alt),
                )
            return alt
        if is_linkedin_auth_wall(alt):
            logger.info("linkedin_jd_auth_wall", job_id=job_id, stage="listing")
        logger.info("linkedin_jd_empty_after_fallback", job_id=job_id)
        return ""

    def _description_acceptable(self, text: str | None) -> bool:
        return linkedin_description_usable(text, min_chars=C.JD_MIN_FULL_CHARS)

    async def _fetch_description(self, page, job_id: str) -> str:
        url = f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}"
        if not await self._safe_goto(page, url, wait_until="domcontentloaded"):
            return ""
        await self._assert_not_blocked(page, self.source)
        await self._wait_description(page, 8000)
        return self._parse_description(await page.content(), allow_body=False)

    async def _fetch_listing_description(self, page, job_url: str) -> str:
        """Fallback: open the actual listing and read the JD from the page."""
        if not job_url:
            return ""
        if job_url.startswith("/"):
            job_url = f"https://www.linkedin.com{job_url}"
        if not await self._safe_goto(page, job_url, wait_until="domcontentloaded"):
            return ""
        await self._assert_not_blocked(page, self.source)
        await self._wait_description(page, 10000)
        return self._parse_description(await page.content(), allow_body=False)

    async def _wait_description(self, page, timeout: int) -> None:
        try:
            await page.wait_for_selector(
                ", ".join(self._DESC_SELECTORS), timeout=timeout
            )
        except Exception:
            pass

    def _job_posting_descriptions_from_ld(self, node: Any) -> List[str]:
        found: List[str] = []
        if isinstance(node, list):
            for child in node:
                found.extend(self._job_posting_descriptions_from_ld(child))
            return found
        if not isinstance(node, dict):
            return found
        typ = node.get("@type") or ""
        if typ == "JobPosting" or (isinstance(typ, list) and "JobPosting" in typ):
            desc = node.get("description") or ""
            if isinstance(desc, str) and desc.strip():
                found.append(desc)
        graph = node.get("@graph")
        if graph is not None:
            found.extend(self._job_posting_descriptions_from_ld(graph))
        return found

    def _description_from_json_ld(self, soup: BeautifulSoup) -> str:
        min_len = C.JD_MIN_FULL_CHARS
        for tag in soup.select('script[type="application/ld+json"]'):
            raw = tag.string or tag.get_text()
            if not raw:
                continue
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                continue
            for desc in self._job_posting_descriptions_from_ld(payload):
                text = sanitize_linkedin_description(desc)
                if len(text) >= min_len:
                    return text[: C.JOB_DESC_MAX_CHARS]
        return ""

    def _parse_description(self, content: str, allow_body: bool) -> str:
        soup = BeautifulSoup(content, "html.parser")
        from_ld = self._description_from_json_ld(soup)
        if from_ld:
            return from_ld
        for sel in self._DESC_SELECTORS:
            desc = soup.select_one(sel)
            if desc:
                text = desc.get_text(separator="\n", strip=True)
                text = sanitize_linkedin_description(text)
                if len(text) >= C.JD_MIN_FULL_CHARS:
                    return text[: C.JOB_DESC_MAX_CHARS]
        desc = soup.select_one(".description__text") or soup.select_one(
            ".show-more-less-html__markup"
        )
        text = desc.get_text(separator="\n", strip=True) if desc else ""
        text = sanitize_linkedin_description(text)
        if len(text) < C.JD_MIN_FULL_CHARS:
            if not allow_body:
                return ""
            body_text = sanitize_linkedin_description(
                soup.get_text(separator="\n", strip=True)
            )
            if len(body_text) > 500 and not is_linkedin_auth_wall(body_text):
                return body_text[: C.JOB_DESC_MAX_CHARS]
        return text[: C.JOB_DESC_MAX_CHARS] if text else ""

    def _parse_card(self, card) -> Optional[Dict[str, Any]]:
        try:
            link_elem = card.select_one("a.base-card__full-link")
            if not link_elem:
                return None

            job_url = link_elem.get("href", "")
            source_job_id = self._extract_job_id(job_url)
            if not source_job_id:
                return None

            title_elem = card.select_one(".base-search-card__title")
            company_elem = card.select_one(".base-search-card__subtitle")
            location_elem = card.select_one(".job-search-card__location")
            time_elem = card.select_one("time")

            title = title_elem.get_text(strip=True) if title_elem else ""
            company = company_elem.get_text(strip=True) if company_elem else ""
            location = location_elem.get_text(strip=True) if location_elem else ""
            posted_text = (
                time_elem.get("datetime") or time_elem.get_text(strip=True)
                if time_elem
                else ""
            )

            return {
                "source": self.source,
                "source_job_id": source_job_id,
                "job_url": job_url.split("?")[0],
                "title": title,
                "company": company,
                "location": location,
                "description": "",
                "requirements": "",
                "salary_min": None,
                "salary_max": None,
                "job_type": None,
                "posted_at": self._parse_date(posted_text),
                "skills_required": [],
            }
        except Exception:
            return None

    def _extract_job_id(self, url: str) -> Optional[str]:
        """Extract numeric LinkedIn job ID. /jobs/view/<id>/ and /jobs/search/...#<id> forms."""
        import re

        if not url:
            return None
        m = re.search(r"/jobs/view/(\d+)", url)
        if m:
            return m.group(1)
        nums = re.findall(r"(\d{6,})", url.split("?")[0])
        return nums[-1] if nums else None


async def fetch_linkedin_jobs(
    keywords: List[str] | None = None, locations: List[str] | None = None
) -> List[Dict[str, Any]]:
    fetcher = LinkedInGuestFetcher()
    return await fetcher.fetch(keywords, locations)