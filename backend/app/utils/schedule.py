"""Per-user scrape schedule helpers: local times + timezone, persisted UTC."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TIMES = ["08:00", "20:00"]
DEFAULT_TIMEZONE = "Asia/Kolkata"


def normalize_hhmm(value: str) -> str | None:
    try:
        h, m = str(value).strip().split(":")
        hour, minute = int(h), int(m)
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return f"{hour:02d}:{minute:02d}"
    except Exception:
        return None
    return None


def clean_times(values: Iterable[str] | None) -> list[str]:
    cleaned: list[str] = []
    for raw in values or []:
        hhmm = normalize_hhmm(raw)
        if hhmm and hhmm not in cleaned:
            cleaned.append(hhmm)
    return cleaned


def resolve_timezone(name: str | None) -> str:
    tz_name = (name or "").strip() or DEFAULT_TIMEZONE
    try:
        ZoneInfo(tz_name)
        return tz_name
    except (ZoneInfoNotFoundError, Exception):
        return DEFAULT_TIMEZONE


def local_hhmm_to_utc(hhmm: str, tz_name: str, on_date: datetime | None = None) -> str:
    """Convert a local wall-clock HH:MM in tz_name to UTC HH:MM for that calendar day."""
    tz = ZoneInfo(resolve_timezone(tz_name))
    normalized = normalize_hhmm(hhmm) or "08:00"
    hour, minute = map(int, normalized.split(":"))
    base = on_date.astimezone(tz) if on_date and on_date.tzinfo else datetime.now(tz)
    local_dt = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return local_dt.astimezone(timezone.utc).strftime("%H:%M")


def utc_times_for(local_times: Iterable[str], tz_name: str) -> list[str]:
    return [local_hhmm_to_utc(t, tz_name) for t in clean_times(local_times)]


def schedule_payload(prefs: dict | None) -> dict:
    prefs = prefs or {}
    times = clean_times(prefs.get("scrape_times")) or list(DEFAULT_TIMES)
    tz_name = resolve_timezone(prefs.get("scrape_timezone"))
    stored_utc = clean_times(prefs.get("scrape_times_utc"))
    utc_times = stored_utc if len(stored_utc) == len(times) else utc_times_for(times, tz_name)
    return {
        "enabled": bool(prefs.get("scrape_enabled", True)),
        "times": times,
        "timezone": tz_name,
        "times_utc": utc_times,
    }
