"""Timezone-safe UTC helpers.

All timestamps are stored as UTC and serialized with an explicit +00:00
offset so browsers render them in the viewer's own system/local time.
Naive datetimes coming back from Postgres (TIMESTAMP WITHOUT TIME ZONE)
are assumed to already be UTC wall-time.
"""

from datetime import datetime, timezone


def utcnow() -> datetime:
    """Timezone-aware current UTC time (replaces deprecated datetime.utcnow())."""
    return datetime.now(timezone.utc)


def ensure_aware_utc(dt: datetime | None) -> datetime | None:
    """Attach UTC to naive datetimes; convert aware ones to UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def utcnow_naive() -> datetime:
    """Naive current UTC wall-time for TIMESTAMP WITHOUT TIME ZONE columns.

    Keeps DB write behavior identical (Postgres would otherwise convert
    aware datetimes using the session TimeZone). The +00:00 offset is
    attached on the API read path (schemas) so browsers render
    system-local time.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)
