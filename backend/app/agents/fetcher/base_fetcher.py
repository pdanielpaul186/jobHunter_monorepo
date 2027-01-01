import asyncio
import json
import re
from typing import List, Dict, Any, Optional
from datetime import datetime
from bs4 import BeautifulSoup

from app.services.scraper_pool import scraper_pool, BlockedError
from app.config import get_settings
import structlog

settings = get_settings()
logger = structlog.get_logger()


class BaseFetcher:
    def __init__(self, source: str):
        self.source = source

    async def fetch(
        self, keywords: List[str], locations: List[str]
    ) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def _parse_salary(self, text: str) -> tuple[Optional[int], Optional[int]]:
        if not text:
            return None, None
        # Extract numbers from salary text
        numbers = re.findall(r"[\d,]+", text.replace(",", ""))
        if len(numbers) >= 2:
            return int(numbers[0]), int(numbers[1])
        elif len(numbers) == 1:
            return int(numbers[0]), int(numbers[0])
        return None, None

    def _parse_date(self, text: str) -> Optional[datetime]:
        if not text:
            return None
        # Try various date formats
        for fmt in ["%Y-%m-%d", "%d %b %Y", "%b %d, %Y", "%d/%m/%Y"]:
            try:
                return datetime.strptime(text.strip(), fmt)
            except ValueError:
                continue
        return None

    async def _safe_goto(self, page, url: str, wait_until: str = "networkidle") -> bool:
        try:
            await page.goto(
                url, wait_until=wait_until, timeout=settings.SCRAPE_TIMEOUT * 1000
            )
            return True
        except Exception as e:
            logger.warning("goto_failed", url=url, error=str(e))
            return False

    async def _assert_not_blocked(self, page, source: str) -> None:
        """Detect bot-wall pages early so the source freezes with a clear message."""
        try:
            title = await page.title()
            title_low = (title or "").lower()
            if "access denied" in title_low:
                raise BlockedError(
                    f"{source} denied access (bot protection) — frozen, will retry later"
                )
            body = await page.evaluate(
                "() => document.body ? document.body.innerText.slice(0, 500) : ''"
            )
            body_low = body.lower()
            if (
                "access denied" in body_low
                and "permission to access" in body_low
            ):
                raise BlockedError(
                    f"{source} denied access (bot protection) — frozen, will retry later"
                )
            if source == "linkedin" and (
                "sign up | linkedin" in title_low
                or "agree & join linkedin" in body_low
            ):
                # Listing/detail returned login chrome — not a global block.
                return
        except BlockedError:
            raise
        except Exception:
            pass
