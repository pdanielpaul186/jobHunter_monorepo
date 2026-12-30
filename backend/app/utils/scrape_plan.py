"""Read-only scrape targeting preview (same rules as scheduler._queries_for_user)."""

from __future__ import annotations

from typing import Any

from app.utils.seniority import naukri_search_experience_band


def _dedupe(items: list) -> list:
    seen: set = set()
    out = []
    for x in items or []:
        s = str(x).strip()
        if not s:
            continue
        k = s.lower()
        if k in seen:
            continue
        seen.add(k)
        out.append(s)
    return out


def scrape_fallback_note(prefs: dict[str, Any] | None) -> str | None:
    prefs = prefs or {}
    primaries = _dedupe(prefs.get("primary_skills") or [])
    if primaries:
        return None
    role_words = _dedupe(
        (prefs.get("roles") or [])
        + (prefs.get("keywords") or [])
        + ([prefs["current_title"]] if prefs.get("current_title") else [])
    )
    if role_words:
        return (
            "Primary skills not set — next scrape uses your roles, keywords, "
            "or current title."
        )
    return (
        "Primary skills not set — next scrape uses default job-title keywords. "
        "Upload a resume or star primaries on the Resume page."
    )


async def scrape_plan_for_user(user):
    from app.schemas import ScrapePlanResponse
    from app.services.scheduler import _queries_for_user

    prefs = dict(user.preferences or {})
    primaries = _dedupe(prefs.get("primary_skills") or [])
    keywords, locations = await _queries_for_user(user)
    exp_raw = prefs.get("experience_years")
    exp_years: int | None = None
    if exp_raw is not None:
        try:
            exp_years = int(exp_raw)
        except (TypeError, ValueError):
            exp_years = None
    band = naukri_search_experience_band(exp_years)
    return ScrapePlanResponse(
        keywords=list(keywords or []),
        locations=list(locations or []),
        primary_skills=primaries,
        uses_primary_anchor=bool(primaries),
        experience_years=exp_years,
        naukri_experience_min=band[0] if band else None,
        naukri_experience_max=band[1] if band else None,
        fallback_note=scrape_fallback_note(prefs),
    )