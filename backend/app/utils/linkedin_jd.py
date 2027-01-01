"""Detect invalid LinkedIn job descriptions (auth walls, sign-up chrome)."""
from __future__ import annotations

import re

# Strong: any one match → treat as login/sign-up page, not a JD.
_AUTH_STRONG = (
    "sign up | linkedin",
    "agree & join linkedin",
    "continue to join or sign in",
    "by clicking agree & join, you agree to the linkedin",
)

# Weak: login chrome — auth wall if several appear together.
_AUTH_WEAK = (
    "forgot password?",
    "security verification",
    "email or phone",
    "password (6+ characters)",
    "already on linkedin?",
    "new to linkedin?",
    "join now",
    "guest controls",
    "community guidelines",
)


def is_linkedin_auth_wall(text: str | None) -> bool:
    if not text or not str(text).strip():
        return False
    low = re.sub(r"\s+", " ", str(text).lower())
    for phrase in _AUTH_STRONG:
        if phrase in low:
            return True
    weak_hits = sum(1 for phrase in _AUTH_WEAK if phrase in low)
    if weak_hits >= 3:
        return True
    # Footer language picker + legal links (typical full-page auth shell).
    if "user agreement" in low and "cookie policy" in low and "privacy policy" in low:
        if weak_hits >= 1 or "sign in" in low:
            return True
    return False


def sanitize_linkedin_description(text: str | None) -> str:
    """Return JD text or empty string if content is auth-wall junk."""
    if not text:
        return ""
    cleaned = str(text).strip()
    if is_linkedin_auth_wall(cleaned):
        return ""
    return cleaned


def linkedin_description_usable(text: str | None, *, min_chars: int = 100) -> bool:
    cleaned = sanitize_linkedin_description(text)
    return len(cleaned) >= min_chars


def linkedin_stored_description_corrupt(stored: str | None) -> bool:
    """True when DB text is auth chrome or other obvious non-JD garbage."""
    s = (stored or "").strip()
    if not s:
        return False
    if is_linkedin_auth_wall(s):
        return True
    low = re.sub(r"\s+", " ", s.lower())
    if len(s) > 400 and "sign up" in low and "linkedin" in low:
        return True
    return False


def linkedin_enrichment_description(
    stored: str | None, fresh: str | None, *, min_full_chars: int
) -> str | None:
    """Return new description when an existing LinkedIn row should upgrade; else None."""
    stored_s = (stored or "").strip()
    fresh_s = sanitize_linkedin_description(fresh)
    if linkedin_stored_description_corrupt(stored_s):
        if linkedin_description_usable(fresh_s, min_chars=min_full_chars):
            return fresh_s
        if stored_s:
            return ""
        return None
    if (
        len(fresh_s) > len(stored_s) + 200
        and linkedin_description_usable(fresh_s, min_chars=min_full_chars)
    ):
        return fresh_s
    return None