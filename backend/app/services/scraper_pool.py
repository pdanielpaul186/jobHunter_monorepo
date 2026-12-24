import asyncio
import random
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta

from app.utils.time import utcnow

from playwright.async_api import async_playwright, Browser, BrowserContext, Page
from playwright_stealth import stealth_async

from app.config import get_settings
from app import constants as C
import structlog

settings = get_settings()
logger = structlog.get_logger()


@dataclass
class ScraperContext:
    context: BrowserContext
    last_used: datetime
    request_count: int = 0


class CircuitBreaker:
    def __init__(
        self,
        source: str,
        failure_threshold: int = C.CB_FAILURE_THRESHOLD,
        recovery_timeout: int = C.CB_RECOVERY_SECONDS,
    ):
        self.source = source
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.failures = 0
        self.last_failure: Optional[datetime] = None
        self.state = "closed"  # closed, open, half-open
        self.half_open_successes = 0

    def record_success(self):
        self.failures = 0
        self.state = "closed"
        self.half_open_successes = 0

    def record_failure(self):
        self.failures += 1
        self.last_failure = utcnow()
        if self.failures >= self.failure_threshold:
            self.state = "open"
            logger.warning("circuit_breaker_open", source=self.source)

    def can_proceed(self) -> bool:
        if self.state == "closed":
            return True
        if self.state == "open":
            if (
                self.last_failure
                and (utcnow() - self.last_failure).total_seconds()
                > self.recovery_timeout
            ):
                self.state = "half-open"
                self.half_open_successes = 0
                logger.info("circuit_breaker_half_open", source=self.source)
                return True
            return False
        if self.state == "half-open":
            return True
        return False

    def record_half_open_success(self):
        self.half_open_successes += 1
        if self.half_open_successes >= C.CB_HALF_OPEN_SUCCESSES:
            self.state = "closed"
            self.failures = 0
            logger.info("circuit_breaker_closed", source=self.source)


class ScraperPool:
    def __init__(self):
        self.browser: Optional[Browser] = None
        self.contexts: Dict[str, ScraperContext] = {}
        self.circuit_breakers: Dict[str, CircuitBreaker] = {}
        self.request_times: Dict[str, List[float]] = {}
        self._playwright = None

    def _ensure_source(self, source: str) -> None:
        if source not in self.circuit_breakers:
            self.circuit_breakers[source] = CircuitBreaker(source)
        if source not in self.request_times:
            self.request_times[source] = []

    async def start(self):
        for source in ["linkedin", "naukri"]:
            self._ensure_source(source)
        if self.browser:
            return
        self._playwright = await async_playwright().start()
        self.browser = await self._playwright.chromium.launch(
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--disable-dev-shm-usage",
                "--no-sandbox",
                "--disable-setuid-sandbox",
            ],
        )
        logger.info("scraper_pool_started")

    async def stop(self):
        for ctx in self.contexts.values():
            await ctx.context.close()
        if self.browser:
            await self.browser.close()
        if self._playwright:
            await self._playwright.stop()
        logger.info("scraper_pool_stopped")

    def _get_rate_limit(self, source: str) -> int:
        if source == "linkedin":
            return settings.SCRAPE_RATE_LIMIT_LINKEDIN
        if source == "naukri":
            return settings.SCRAPE_RATE_LIMIT_NAUKRI
        return C.DEFAULT_PAGE_SIZE // 2

    async def _wait_for_rate_limit(self, source: str):
        now = time.time()
        limit = self._get_rate_limit(source)
        window = C.RATE_WINDOW_SECONDS
        cutoff = now - window

        # Clean old requests
        self.request_times[source] = [
            t for t in self.request_times[source] if t > cutoff
        ]

        if len(self.request_times[source]) >= limit:
            oldest = self.request_times[source][0]
            wait_time = oldest + window - now + random.uniform(1, 5)
            if wait_time > 0:
                if wait_time > C.RATE_LIMIT_FREEZE_WAIT:
                    raise BlockedError(
                        f"{source} rate limited — ~{wait_time:.0f}s cooldown "
                        "needed; run frozen, retried later"
                    )
                logger.info("rate_limit_wait", source=source, wait_seconds=wait_time)
                await asyncio.sleep(wait_time)

        # Human-like delay
        delay = random.uniform(settings.SCRAPE_DELAY_MIN, settings.SCRAPE_DELAY_MAX)
        await asyncio.sleep(delay)

        self.request_times[source].append(time.time())

    @asynccontextmanager
    async def get_context(self, source: str):
        self._ensure_source(source)
        if self.browser is None:
            await self.start()
        if not self.circuit_breakers[source].can_proceed():
            raise BlockedError(f"{source} circuit breaker open")

        await self._wait_for_rate_limit(source)

        # Get or create context for this source
        if source not in self.contexts:
            context = await self.browser.new_context(
                user_agent=self._random_user_agent(),
                viewport={"width": 1920, "height": 1080},
                locale="en-US",
                timezone_id="America/New_York",
                extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
            )
            await stealth_async(context)
            self.contexts[source] = ScraperContext(
                context=context, last_used=utcnow()
            )

        ctx = self.contexts[source]
        ctx.last_used = utcnow()
        ctx.request_count += 1

        try:
            page = await asyncio.wait_for(ctx.context.new_page(), timeout=30)
        except Exception:
            # Browser/context may have died silently (e.g. memory pressure) —
            # rebuild once and retry instead of hanging forever
            logger.warning("browser_context_rebuild", source=source)
            try:
                await ctx.context.close()
            except Exception:
                pass
            context = await self.browser.new_context(
                user_agent=self._random_user_agent(),
                viewport={"width": 1920, "height": 1080},
                locale="en-US",
                timezone_id="America/New_York",
                extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
            )
            await stealth_async(context)
            self.contexts[source] = ScraperContext(
                context=context, last_used=utcnow()
            )
            page = await asyncio.wait_for(
                self.contexts[source].context.new_page(), timeout=30
            )
        try:
            yield page
        finally:
            await page.close()

    def _random_user_agent(self) -> str:
        agents = [
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.1 Safari/605.1.15",
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        ]
        return random.choice(agents)

    def record_success(self, source: str):
        self._ensure_source(source)
        self.circuit_breakers[source].record_success()

    def record_failure(self, source: str):
        self._ensure_source(source)
        self.circuit_breakers[source].record_failure()

    def is_frozen(self, source: str) -> bool:
        self._ensure_source(source)
        cb = self.circuit_breakers[source]
        if cb.state != "open":
            return False
        if (
            cb.last_failure
            and (utcnow() - cb.last_failure).total_seconds() > cb.recovery_timeout
        ):
            cb.state = "closed"
            cb.failures = 0
            return False
        return True

    def get_freeze_until(self, source: str) -> Optional[datetime]:
        self._ensure_source(source)
        cb = self.circuit_breakers[source]
        if cb.state == "open" and cb.last_failure:
            return cb.last_failure + timedelta(seconds=cb.recovery_timeout)
        return None

    def reset_source(self, source: str) -> None:
        """Admin/force retry: clear in-memory circuit breaker for one source."""
        if source in self.circuit_breakers:
            self.circuit_breakers[source].record_success()
            logger.info("circuit_breaker_reset", source=source)


class BlockedError(Exception):
    pass


scraper_pool = ScraperPool()
