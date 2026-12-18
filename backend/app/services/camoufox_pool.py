"""Camoufox stealth browser pool (patched Firefox) for bot-walled sites.

Chromium/Playwright is fingerprinted by Akamai; Camoufox passes with a fresh
profile per launch. One shared browser, one page per fetch.
"""

import asyncio
import random
import time
from contextlib import asynccontextmanager
from typing import AsyncIterator, Dict, List, Optional

import structlog
from camoufox.async_api import AsyncCamoufox

from app.config import get_settings
from app import constants as C
from app.services.scraper_pool import BlockedError

settings = get_settings()
logger = structlog.get_logger()


class CamoufoxPool:
    def __init__(self):
        self._browser: Optional[AsyncCamoufox] = None
        self._lock = asyncio.Lock()
        self.request_times: List[float] = []

    async def start(self):
        if not settings.SCRAPE_NAUKRI_ENABLED:
            logger.info("camoufox_pool_skipped_naukri_disabled")
            return
        async with self._lock:
            if self._browser is None:
                try:
                    launcher = AsyncCamoufox(
                        headless=True,
                        os="windows",
                        humanize=True,
                        locale="en-IN",
                        block_webrtc=True,
                        i_know_what_im_doing=True,
                    )
                    self._browser = await launcher.__aenter__()
                    self._launcher = launcher
                    logger.info("camoufox_pool_started")
                except Exception as e:
                    if (
                        "not installed" in str(e).lower()
                        and "camoufox fetch" in str(e).lower()
                    ):
                        logger.warning(
                            "camoufox_not_installed_skipping",
                            hint="Cloud image without Firefox — Naukri disabled (SCRAPE_NAUKRI_ENABLED=False).",
                        )
                        return
                    raise

    async def stop(self):
        async with self._lock:
            launcher = getattr(self, "_launcher", None)
            if launcher is not None:
                try:
                    await launcher.__aexit__(None, None, None)
                except Exception:
                    pass
                self._launcher = None
            self._browser = None
            logger.info("camoufox_pool_stopped")

    async def _wait_rate_limit(self, limit_per_hour: int):
        now = time.time()
        cutoff = now - 3600
        self.request_times = [t for t in self.request_times if t > cutoff]
        if len(self.request_times) >= limit_per_hour:
            wait = self.request_times[0] + 3600 - now + random.uniform(1, 5)
            if wait > 0:
                if wait > C.RATE_LIMIT_FREEZE_WAIT:
                    raise BlockedError(
                        f"naukri rate limited — ~{wait:.0f}s cooldown needed; "
                        "frozen, retried later"
                    )
                logger.info("camoufox_rate_wait", wait_seconds=round(wait, 1))
                await asyncio.sleep(wait)
        await asyncio.sleep(
            random.uniform(settings.SCRAPE_DELAY_MIN, settings.SCRAPE_DELAY_MAX)
        )
        self.request_times.append(time.time())

    @asynccontextmanager
    async def get_page(self, limit_per_hour: int = 20) -> AsyncIterator:
        if self._browser is None:
            await self.start()
        if self._browser is None:
            raise BlockedError(
                "Naukri browser (Camoufox) is not available — "
                "run `camoufox fetch` in the backend image or set SCRAPE_NAUKRI_ENABLED=False"
            )
        await self._wait_rate_limit(limit_per_hour)
        page = await self._browser.new_page()
        try:
            yield page
        finally:
            try:
                await page.close()
            except Exception:
                pass


camoufox_pool = CamoufoxPool()
