"""Skills-as-tags helpers. Matching is name presence, not proficiency levels."""

from typing import Any, Iterable, List


ALIASES = {
    "amazon web services": "aws",
    "k8s": "kubernetes",
    "js": "javascript",
    "ts": "typescript",
    "postgres": "postgresql",
    "ml": "machine learning",
    "dl": "deep learning",
    "nodejs": "node js",
    "golang": "go",
}


def _tokens(key: str) -> set:
    return set(key.split()) if key else set()


def normalize_skill(name: Any) -> str:
    if not isinstance(name, str):
        return ""
    return " ".join(name.strip().split())


def canonical_skill(name: str) -> str:
    """Match key: lowercase, no parentheticals, punctuation→spaces, aliases resolved.
    Spaces are KEPT so whole-token comparison works (sql != mysql)."""
    import re

    key = name.lower().strip()
    key = re.sub(r"\([^)]*\)", "", key).strip()
    key = re.sub(r"[.\-_/]", " ", key)
    key = re.sub(r"\s+", " ", key).strip()
    return ALIASES.get(key, key)


def normalize_skills(skills: Iterable[Any] | None) -> List[str]:
    """Strip, drop empties, dedupe by canonical form (keep first-seen display)."""
    out: List[str] = []
    seen = set()
    for s in skills or []:
        name = normalize_skill(s)
        if not name:
            continue
        key = canonical_skill(name)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(name)
    return out


def merge_skills(*lists: Iterable[Any] | None) -> List[str]:
    merged: List[str] = []
    for lst in lists:
        merged.extend(normalize_skills(lst))
    return normalize_skills(merged)


def _skill_hit(user_key: str, user_tokens: set, job_key: str) -> bool:
    if not user_key or not job_key:
        return False
    if user_key == job_key:
        return True
    job_tokens = _tokens(job_key)
    # Whole-word containment either way: "AWS DevOps" matches skill "AWS",
    # but "sql" never matches "mysql" (different tokens)
    return bool(user_tokens & job_tokens)


def _idf_weights(all_required: list) -> dict:
    """IDF-ish weights keyed by canonical skill: rare skills count more."""
    import math

    df: dict = {}
    for tags in all_required:
        for t in {canonical_skill(s) for s in (tags or [])}:
            if t:
                df[t] = df.get(t, 0) + 1
    n = max(1, len(all_required))
    return {t: math.log((n + 1) / (c + 1)) + 1.0 for t, c in df.items()}


def _is_soft(canonical_key: str) -> bool:
    from app import constants as C

    return canonical_key in C.SOFT_SKILLS


def match_skills(
    user_skills: Iterable[Any] | None,
    job_skills: Iterable[Any] | None,
    idf: dict | None = None,
) -> dict:
    """Hard-skill overlap only — soft skills (communication, leadership, …)
    never enter the percentage as required or matched.

    A shared programming language auto-passes (language_pass) regardless of
    the number: same work in your language deserves human review. Score
    itself stays honest IDF-weighted coverage over hard skills.
    """
    from app import constants as C

    user = normalize_skills(user_skills)
    required = normalize_skills(job_skills)
    hard_required = [r for r in required if not _is_soft(canonical_skill(r))]
    user_keys = [(s, canonical_skill(s)) for s in user]
    matched, missing = [], []
    for req in hard_required:
        job_key = canonical_skill(req)
        hit = any(_skill_hit(uk, _tokens(uk), job_key) for _, uk in user_keys)
        (matched if hit else missing).append(req)
    if not hard_required:
        score = 0.0
    elif idf:
        num = sum(idf.get(canonical_skill(s), 1.0) for s in matched)
        den = sum(idf.get(canonical_skill(s), 1.0) for s in hard_required) or 1.0
        score = round(num / den * 100, 2)
    else:
        score = round(len(matched) / len(hard_required) * 100, 2)

    user_langs = {uk for _, uk in user_keys if uk in C.LANGUAGES}
    job_lang_hits = sorted(
        {req for req in hard_required if canonical_skill(req) in user_langs},
        key=str.lower,
    )
    return {
        "score": score,
        "matched_skills": matched,
        "missing_skills": missing,
        "languages_matched": job_lang_hits,
        "language_pass": bool(job_lang_hits),
    }


def location_ok(job_location: str | None, user_locations: Iterable[Any] | None) -> bool:
    """Job passes the user's location filter. Remote counts only if wanted."""
    prefs = [str(x).strip().lower() for x in (user_locations or []) if str(x).strip()]
    if not prefs:
        return True
    jl = (job_location or "").lower()
    if "remote" in jl:
        return "remote" in prefs
    return any(p in jl for p in prefs if p != "remote")
