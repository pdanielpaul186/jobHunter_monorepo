import asyncio
import re
from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta, timezone

from app.agents.fetcher.base_fetcher import BaseFetcher
from app.services.camoufox_pool import camoufox_pool
from app.services.scraper_pool import BlockedError
from app.config import get_settings
from app import constants as C
from app.utils.skills import normalize_skills
from app.utils.naukri_url import absolute_naukri_url
from app.utils.seniority import naukri_search_experience_band, seniority_ok
from app.utils.time import ensure_aware_utc, utcnow_naive as _utcnow
import structlog

settings = get_settings()
logger = structlog.get_logger()

_NAUKRI_API_HEADERS = {"appid": "109", "systemid": "Naukri", "systemcountrycode": "IN"}

_CARD_SELECTORS = (
    "div.srp-jobtuple-wrapper",
    "article.jobTuple",
    "div.cust-job-tuple",
)


class NaukriFetcher(BaseFetcher):
    """Naukri via Camoufox session + jobapi/v3/search (HTML fallback).

    Plain requests and Chromium are blocked by Akamai; Camoufox warms cookies
  then the in-page fetch hits the same JSON API the SPA uses.
    """

    def __init__(self, experience_years: Optional[int] = None):
        super().__init__("naukri")
        self._experience_years = experience_years

    def _slug(self, text: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
        return slug or "jobs"

    def _search_landing_url(self, keyword: str, location: str) -> str:
        if location:
            return (
                f"https://www.naukri.com/{self._slug(keyword)}-jobs-in-"
                f"{self._slug(location)}"
            )
        return f"https://www.naukri.com/{self._slug(keyword)}-jobs"

    def _api_params(
        self, keyword: str, location: str, page_no: int = 1
    ) -> Dict[str, str]:
        seo = f"{self._slug(keyword)}-jobs"
        if location:
            seo = f"{seo}-in-{self._slug(location)}"
        params = {
            "noOfResults": str(C.RESULTS_PER_PAGE_NAUKRI),
            "urlType": "search_by_key_loc" if location else "search_by_keyword",
            "searchType": "adv",
            "keyword": keyword,
            "k": keyword,
            "pageNo": str(page_no),
            "seoKey": seo,
            "src": "jobsearchDesk",
            "latLong": "",
            "days": str(C.NAUKRI_POSTING_DAYS),
            "jobAge": str(C.NAUKRI_POSTING_DAYS),
        }
        if location:
            params["location"] = location
        band = naukri_search_experience_band(
            self._experience_years,
            below=getattr(C, "NAUKRI_EXP_SEARCH_BELOW", 2),
            above=getattr(C, "NAUKRI_EXP_SEARCH_ABOVE", 5),
        )
        if band:
            params["experience"] = f"{band[0]},{band[1]}"
        return params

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

        all_jobs: List[Dict[str, Any]] = []
        seen_ids: set[str] = set()
        self._details_this_run = 0
        self._page_requests = 0
        max_pages = getattr(C, "NAUKRI_MAX_PAGE_REQUESTS_PER_RUN", 12)
        for keyword in keywords[: C.FETCH_KEYWORDS_LIMIT]:
            for location in locations[: C.FETCH_LOCATIONS_LIMIT]:
                if self._page_requests >= max_pages:
                    logger.info(
                        "naukri_run_page_budget_reached",
                        budget=max_pages,
                        jobs=len(all_jobs),
                    )
                    return all_jobs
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
                for j in jobs:
                    if not self._job_passes_filters(j):
                        continue
                    sid = j.get("source_job_id")
                    if sid and sid not in seen_ids:
                        seen_ids.add(sid)
                        all_jobs.append(j)
                await asyncio.sleep(C.FETCH_SLEEP_SECONDS)

        return all_jobs

    async def _fetch_page(self, keyword: str, location: str) -> List[Dict[str, Any]]:
        url = self._search_landing_url(keyword, location)
        captured_api: List[dict] = []

        self._page_requests = getattr(self, "_page_requests", 0) + 1
        async with camoufox_pool.get_page(
            limit_per_hour=settings.SCRAPE_RATE_LIMIT_NAUKRI
        ) as page:

            async def _on_response(response):
                if "jobapi/v3/search" not in response.url:
                    return
                if response.status not in (200, 201):
                    return
                try:
                    captured_api.append(await response.json())
                except Exception:
                    pass

            page.on("response", _on_response)
            try:
                await page.goto(
                    url,
                    wait_until="domcontentloaded",
                    timeout=settings.SCRAPE_TIMEOUT * 1000,
                )
            except Exception as e:
                logger.warning("goto_failed", url=url, error=str(e)[:150])
                return []

            await self._assert_not_blocked(page, self.source)
            await page.wait_for_timeout(2500)
            await page.evaluate("() => window.scrollBy(0, 900)")
            await page.wait_for_timeout(1500)

            parsed_api = self._parse_jobs_from_api_payloads(captured_api)
            if not parsed_api:
                payload = await self._api_fetch_in_page(page, keyword, location)
                if payload:
                    parsed_api = self._parse_jobs_from_api_payloads([payload])

            eligible_api = self._eligible_jobs(parsed_api)
            if eligible_api:
                eligible_api = await self._maybe_enrich_descriptions(page, eligible_api)
                logger.info(
                    "naukri_page_done",
                    keyword=keyword,
                    location=location,
                    jobs=len(eligible_api),
                    mode="api",
                )
                return eligible_api

            jobs = self._eligible_jobs(await self._fetch_html_cards(page, keyword, location))
            jobs = await self._maybe_enrich_descriptions(page, jobs)
            logger.info(
                "naukri_page_done",
                keyword=keyword,
                location=location,
                jobs=len(jobs),
                mode="html",
            )
            return jobs

    async def _api_fetch_in_page(
        self, page, keyword: str, location: str
    ) -> Optional[dict]:
        params = self._api_params(keyword, location)
        try:
            raw = await page.evaluate(
                """async ({ params, headers }) => {
                const q = new URLSearchParams(params);
                const res = await fetch(
                    'https://www.naukri.com/jobapi/v3/search?' + q.toString(),
                    { headers, credentials: 'include' }
                );
                if (!res.ok) return { __status: res.status };
                return await res.json();
            }""",
                {"params": params, "headers": _NAUKRI_API_HEADERS},
            )
        except Exception as e:
            logger.warning("naukri_api_eval_failed", error=str(e)[:120])
            return None
        if not raw or raw.get("__status"):
            logger.warning(
                "naukri_api_http_failed",
                keyword=keyword,
                location=location,
                status=raw.get("__status") if raw else None,
            )
            return None
        return raw

    def _eligible_jobs(self, jobs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return [j for j in jobs if self._job_passes_filters(j)]

    def _parse_jobs_from_api_payloads(self, payloads: List[dict]) -> List[Dict[str, Any]]:
        jobs: List[Dict[str, Any]] = []
        for payload in payloads:
            for detail in payload.get("jobDetails") or []:
                parsed = self._parse_api_job(detail)
                if parsed:
                    jobs.append(parsed)
        return jobs

    def _parse_api_job(self, raw: dict) -> Optional[Dict[str, Any]]:
        job_id = raw.get("jobId") or raw.get("job_id")
        title = (raw.get("title") or "").strip()
        if not job_id or not title:
            return None

        company = (raw.get("companyName") or raw.get("company") or "").strip()
        location = ""
        for ph in raw.get("placeholders") or []:
            if isinstance(ph, dict) and ph.get("type") == "location":
                location = (ph.get("label") or "").strip()
                break
        if not location:
            location = (
                raw.get("jobLocation") or raw.get("location") or raw.get("locations") or ""
            )
            if isinstance(location, list):
                location = ", ".join(str(x) for x in location)
            location = str(location).strip()

        desc = (
            raw.get("jobDescription")
            or raw.get("description")
            or raw.get("shortDescription")
            or ""
        ).strip()

        posted_at = self._posted_at_from_api(raw)
        if posted_at is None:
            return None

        skills = self._skills_from_api(raw)
        job_url = raw.get("jdURL") or raw.get("staticUrl") or raw.get("jobUrl") or ""
        job_url = absolute_naukri_url(job_url) if job_url else None

        exp = raw.get("experienceText") or raw.get("minimumExperience") or ""
        sal = raw.get("salaryDetail") or {}
        salary_label = sal.get("label") if isinstance(sal, dict) else str(sal or "")
        salary_min, salary_max = self._parse_salary(salary_label or "")

        return {
            "source": self.source,
            "source_job_id": str(job_id),
            "job_url": job_url or None,
            "title": title,
            "company": company,
            "location": location,
            "description": desc,
            "requirements": f"Experience: {exp}".strip() if exp else "",
            "salary_min": salary_min,
            "salary_max": salary_max,
            "job_type": None,
            "posted_at": posted_at,
            "skills_required": skills,
        }

    def _skills_from_api(self, raw: dict) -> List[str]:
        out: List[str] = []
        for key in ("tagsAndSkills", "keySkills", "skills", "skillTagArray"):
            block = raw.get(key)
            if not block:
                continue
            if isinstance(block, str):
                out.extend(s.strip() for s in block.split(",") if s.strip())
            elif isinstance(block, list):
                for item in block:
                    if isinstance(item, dict):
                        v = item.get("label") or item.get("name") or item.get("skill")
                        if v:
                            out.append(str(v).strip())
                    elif item:
                        out.append(str(item).strip())
        return normalize_skills(out)

    async def _fetch_html_cards(
        self, page, keyword: str, location: str
    ) -> List[Dict[str, Any]]:
        jobs: List[Dict[str, Any]] = []
        found = False
        for sel in _CARD_SELECTORS:
            try:
                await page.wait_for_selector(sel, timeout=12000)
                cards = await page.locator(sel).all()
                if cards:
                    found = True
                    break
            except Exception:
                continue
        if not found:
            logger.warning("no_job_cards_found", keyword=keyword, location=location)
            return jobs

        await page.evaluate("() => window.scrollBy(0, 1200)")
        await page.wait_for_timeout(1500)

        for card in cards[: C.RESULTS_PER_PAGE_NAUKRI]:
            try:
                job = await self._parse_card(card)
                if job:
                    jobs.append(job)
            except Exception as e:
                logger.warning("parse_card_failed", error=str(e)[:150])
        return jobs

    async def _maybe_enrich_descriptions(
        self, page, jobs: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        detail_budget = max(
            0, C.NAUKRI_DETAIL_CAP - getattr(self, "_details_this_run", 0)
        )
        done = 0
        for job in jobs:
            if done >= detail_budget:
                break
            desc = (job.get("description") or "").strip()
            if len(desc) >= C.JD_MIN_FULL_CHARS:
                continue
            if not job.get("job_url"):
                continue
            done += 1
            try:
                await page.goto(
                    job["job_url"], timeout=settings.SCRAPE_TIMEOUT * 1000
                )
                await page.wait_for_timeout(2000)
                await self._assert_not_blocked(page, self.source)
                full = await self._extract_full_description(page)
                if full and (
                    len(full) >= C.JD_MIN_FULL_CHARS
                    or len(full) > len(desc)
                ):
                    job["description"] = full
            except Exception as e:
                logger.warning(
                    "detail_failed",
                    job_id=job.get("source_job_id"),
                    error=str(e)[:120],
                )
        self._details_this_run = getattr(self, "_details_this_run", 0) + done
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

        title_el = card.locator("a.title, a.jobTupleTitle, h2 a").first
        title = (await title_el.get_attribute("title")) or (await title_el.inner_text())
        href = (await title_el.get_attribute("href")) or ""
        job_url = absolute_naukri_url(href.split("?")[0] if href else "") or ""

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

        company = await text_of("a.comp-name, a.subTitle, .companyInfo")
        location = await text_of("span.locWdth, .locWdth, .locations")
        experience = await text_of("span.expwdth, .expwdth")
        description = await text_of("span.job-desc, .job-desc")
        salary = await text_of("span.sal-wrap span, .salary")
        posted_text = await text_of("span.job-post-day, .job-post-day, .type")

        posted_at = self._parse_posted_from_label(posted_text)
        if posted_at is None:
            return None

        tags = []
        try:
            tags = await card.locator("ul.tags-gt li, .tags li").all_inner_texts()
        except Exception:
            pass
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

    def _posted_at_from_api(self, raw: dict) -> Optional[datetime]:
        label = (raw.get("footerPlaceholderLabel") or raw.get("jobAge") or "") or ""
        posted_at = self._parse_posted_from_label(str(label))
        if posted_at is not None:
            return posted_at
        if label.strip() and self._label_indicates_stale(str(label)):
            return None
        created = self._parse_created_date(raw.get("createdDate"))
        if created is not None:
            if created < _utcnow() - timedelta(days=C.NAUKRI_POSTING_DAYS):
                return None
            return created
        return None

    def _parse_created_date(self, value: Any) -> Optional[datetime]:
        if value is None or value == "":
            return None
        if isinstance(value, (int, float)):
            ts = float(value)
            if ts > 1e12:
                ts /= 1000.0
            try:
                return datetime.fromtimestamp(ts, tz=timezone.utc).replace(
                    tzinfo=None
                )
            except (OSError, ValueError):
                return None
        s = str(value).strip()
        if not s:
            return None
        try:
            if s.endswith("Z"):
                s = s[:-1] + "+00:00"
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            utc = ensure_aware_utc(dt)
            return utc.replace(tzinfo=None) if utc else None
        except ValueError:
            return None

    def _label_indicates_stale(self, text: str) -> bool:
        t = (text or "").lower()
        if "week" in t or "month" in t or "year" in t:
            return True
        m = re.search(r"(\d+)\s*\+?\s*days?", t)
        if m and int(m.group(1)) > C.NAUKRI_POSTING_DAYS:
            return True
        return False

    def _job_passes_filters(self, job: Dict[str, Any]) -> bool:
        posted = job.get("posted_at")
        if posted:
            cutoff = _utcnow() - timedelta(days=C.NAUKRI_POSTING_DAYS)
            if posted < cutoff:
                return False
        if self._experience_years is not None:
            ok, _reason = seniority_ok(
                job.get("title") or "",
                job.get("description") or "",
                job.get("requirements") or "",
                self._experience_years,
            )
            if not ok:
                return False
        return True

    def _parse_posted_from_label(self, text: str) -> Optional[datetime]:
        """Map Naukri age labels to posted_at; None if older than NAUKRI_POSTING_DAYS."""
        t = (text or "").lower().strip()
        if not t:
            return None
        now = _utcnow()
        if any(k in t for k in ("just now", "few", "minute", "hour", "today")):
            return now
        m = re.search(r"(\d+)\s*\+?\s*days?", t)
        if m:
            days = int(m.group(1))
            if days > C.NAUKRI_POSTING_DAYS:
                return None
            return now - timedelta(days=days)
        m = re.search(r"(\d+)\s*\+?\s*week", t)
        if m:
            age_days = int(m.group(1)) * 7
            if age_days > C.NAUKRI_POSTING_DAYS:
                return None
            return now - timedelta(days=age_days)
        if "week" in t or "month" in t or "year" in t:
            return None
        return None


async def fetch_naukri_jobs(
    keywords: List[str] | None = None,
    locations: List[str] | None = None,
    experience_years: int | None = None,
) -> List[Dict[str, Any]]:
    fetcher = NaukriFetcher(experience_years=experience_years)
    return await fetcher.fetch(keywords, locations)