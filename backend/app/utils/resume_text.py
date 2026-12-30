"""Canonical resume text on User.resume_text — no persisted upload files."""

from __future__ import annotations

from typing import Any, Dict, List

from fastapi import HTTPException, status

from app.database.models import User
from app import constants as C
from app.utils.skills import merge_skills, normalize_skills

RESUME_TEXT_REQUIRED_DETAIL = (
    "Upload your resume on the Resume page before generating a tailored resume."
)


def uploaded_resume_body(resume_text: str | None) -> str:
    """Parsed upload content only — excludes the managed profile-skills footer."""
    return strip_profile_skills_block(resume_text)


def user_has_resume_text(user: User | None) -> bool:
    """True when the user has uploaded resume content (skills-only footer does not count)."""
    if not user:
        return False
    return bool(uploaded_resume_body(user.resume_text).strip())


def require_resume_text(user: User) -> None:
    if not user_has_resume_text(user):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=RESUME_TEXT_REQUIRED_DETAIL,
        )


def resume_text_preview(
    text: str | None, *, full: bool = False
) -> tuple[str, int, bool]:
    """Return (body, char_count, truncated). Preview uses RESUME_PREVIEW_CHARS."""
    raw = (text or "").strip()
    count = len(raw)
    if not raw:
        return "", 0, False
    if full:
        return raw, count, False
    limit = C.RESUME_PREVIEW_CHARS
    if count <= limit:
        return raw, count, False
    return raw[:limit], count, True


def _profile_skills_markers() -> tuple[str, ...]:
    legacy = getattr(C, "RESUME_PROFILE_SKILLS_HEADER_LEGACY", "")
    return tuple(m for m in (C.RESUME_PROFILE_SKILLS_HEADER, legacy) if m)


def strip_profile_skills_block(text: str | None) -> str:
    """Remove the managed profile-skills footer from resume text."""
    raw = text or ""
    indices = [raw.find(m) for m in _profile_skills_markers() if raw.find(m) >= 0]
    if not indices:
        return raw.rstrip()
    return raw[: min(indices)].rstrip()


def sync_profile_skills_in_resume_text(
    resume_text: str | None, skills: List[Any] | None
) -> str:
    """Keep resume_text aligned with users.skills (adds/updates/removes profile block)."""
    base = strip_profile_skills_block(resume_text)
    names = normalize_skills(skills)
    if not names:
        return base
    block = f"{C.RESUME_PROFILE_SKILLS_HEADER}\n{', '.join(names)}"
    if base:
        return f"{base}\n\n{block}"
    return block


def merge_profile_skills_into_resume_data(
    resume_data: Dict[str, Any], skills: List[Any] | None
) -> Dict[str, Any]:
    """Ensure tailored PDF/DOCX lists every profile skill (including manual adds)."""
    profile = normalize_skills(skills)
    if not profile:
        return resume_data
    out = dict(resume_data)
    existing_raw = out.get("skills") or []
    existing_names: List[str] = []
    for item in existing_raw:
        if isinstance(item, dict):
            existing_names.append(str(item.get("name") or item.get("skill") or ""))
        else:
            existing_names.append(str(item))
    merged = merge_skills(existing_names, profile)
    out["skills"] = [{"name": s} for s in merged]
    return out


def profile_skills_block(text: str | None) -> List[str]:
    """Parse skills from the managed footer (for tests / inspection)."""
    raw = text or ""
    marker = next((m for m in _profile_skills_markers() if m in raw), None)
    if not marker:
        return []
    after = raw.split(marker, 1)[1].strip()
    line = after.split("\n")[0].strip()
    if not line:
        return []
    return normalize_skills([s.strip() for s in line.split(",") if s.strip()])