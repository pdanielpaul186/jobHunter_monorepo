"""Seniority guard: filter roles that are too senior/management for the user.

Used at scoring time so AVP / VP / Manager / Director-style postings (and roles
demanding more years than the resume supports) never land in Discovered/Review.
"""
import re

# Titles that are clearly management/executive — a senior IC should not chase them.
# "Lead / Principal / Staff" are senior-IC stepping stones and are deliberately
# NOT vetoed here; they are handled by the years gate instead.
TITLE_OVERREACH = (
    "assistant vice president",
    "vice president",
    "avp",
    "director",
    "head of",
    "department head",
    "engineering manager",
    "senior manager",
    "general manager",
    "group manager",
    "delivery manager",
    "delivery lead",
    "program manager",
    "project manager",
    "dgm",
    "agm",
    "gm",
    "team lead",
)

_YEARS_RANGE_RE = re.compile(
    r"(\d{1,2})\s*[-–]\s*(\d{1,2})\s*\+?\s*years?", re.IGNORECASE
)
_YEARS_MIN_RE = re.compile(r"(\d{1,2})\s*\+?\s*years?\b", re.IGNORECASE)
_YEARS_OF_EXPERIENCE_RE = re.compile(
    r"(?<![-–\d])(\d{1,2})\s*\+?\s*years?(?:\s+of)?\s+experience\b",
    re.IGNORECASE,
)
_YEARS_RANGE_OF_EXPERIENCE_RE = re.compile(
    r"(\d{1,2})\s*[-–]\s*(\d{1,2})\s*\+?\s*years?(?:\s+of)?\s+experience\b",
    re.IGNORECASE,
)
_EXP_CONTEXT_CHARS = 60


def extract_required_years(description: str, requirements: str = "") -> int | None:
    """Extract the minimum years-of-experience the JD asks for.

    Prefers the lower bound of a "X-Y years" band (conservative — avoids false
    vetoes). Returns None when the JD states no explicit requirement.
    """
    text = f"{description or ''}\n{requirements or ''}"
    for lo, _hi in _YEARS_RANGE_RE.findall(text):
        return int(lo)
    matches = [int(m) for m in _YEARS_MIN_RE.findall(text) if 1 <= int(m) <= 30]
    if not matches:
        return None
    # Year claims inside a band expressed as "5+ years" — take the smallest claim
    # that still reads as a requirement ("2 years" in a job body is often incidental,
    # so only trust claims of 3+).
    reqs = [m for m in matches if m >= 3]
    return min(reqs) if reqs else None


def estimate_experience_years(resume_text: str) -> int | None:
    """Best-effort years of experience from the resume text.

    Prefers explicit "N years of experience" / "N–M years of experience" claims,
    then year ranges only when "experience" appears in the local window (not a
    random early band elsewhere in the doc). Falls back to the largest other
    year claim in the text.
    """
    text = resume_text or ""
    if not text.strip():
        return None

    explicit: list[int] = []
    for m in _YEARS_OF_EXPERIENCE_RE.finditer(text):
        n = int(m.group(1))
        if 1 <= n <= 40:
            explicit.append(n)
    for m in _YEARS_RANGE_OF_EXPERIENCE_RE.finditer(text):
        lo = int(m.group(1))
        if 1 <= lo <= 40:
            explicit.append(lo)
    if explicit:
        return max(explicit)

    contextual: list[int] = []
    for m in _YEARS_RANGE_RE.finditer(text):
        window = text[m.start() : m.end() + _EXP_CONTEXT_CHARS].lower()
        if "experience" not in window:
            continue
        lo = int(m.group(1))
        if 1 <= lo <= 40:
            contextual.append(lo)
    if contextual:
        return max(contextual)

    claims = [int(m) for m in _YEARS_MIN_RE.findall(text) if 1 <= int(m) <= 40]
    if claims:
        return max(claims)
    return None


def naukri_search_experience_band(
    user_years: int | None,
    *,
    below: int = 2,
    above: int = 5,
) -> tuple[int, int] | None:
    """Naukri jobapi expects experience=min,max (years). None = omit filter."""
    if user_years is None or user_years < 1:
        return None
    lo = max(0, int(user_years) - below)
    hi = min(30, int(user_years) + above)
    return lo, hi


def seniority_ok(
    title: str,
    description: str = "",
    requirements: str = "",
    user_years: int | None = None,
) -> tuple[bool, str | None]:
    """Return (ok, reason). ok=False blocks roles that are too big for the user."""
    title = title or ""
    tl = f" {title.lower()} "
    for token in TITLE_OVERREACH:
        if f" {token} " in tl or tl.startswith(f"{token} ") or tl.endswith(f" {token}"):
            return False, f"role is a {token} posting — too senior/management"
    if user_years:
        req_min = extract_required_years(description, requirements)
        if req_min and req_min > user_years + 1:
            return (
                False,
                f"needs {req_min}+ years, resume shows {user_years} — too big a leap",
            )
    return True, None