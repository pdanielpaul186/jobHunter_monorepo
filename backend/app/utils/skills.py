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


def prune_language_skills(
    skills: Iterable[Any] | None,
    resume_text: str | None,
    *,
    primary_skills: Iterable[Any] | None = None,
) -> List[str]:
    """Drop stray Java tags when the profile/resume is clearly JS/TS and Java
    does not appear in the resume body (LLM often hallucinates Java)."""
    import re

    from app import constants as C

    normed = normalize_skills(skills)
    stack = _expand_langs(_stack_langs(normed))
    js_profile = bool(stack & {"javascript", "typescript", "node js"})
    if not js_profile:
        return normed
    body = (resume_text or "").lower()
    if re.search(r"\bjava\b", body, flags=re.I):
        return normed
    prim_java = "java" in {canonical_skill(p) for p in (primary_skills or [])}
    if prim_java:
        return normed
    return [s for s in normed if canonical_skill(s) != "java"]


def _skill_mentioned_in_text(skill: str, resume_text: str) -> bool:
    """Whether a skill appears in resume prose (word-boundary safe for short tokens)."""
    import re

    if not resume_text:
        return False
    key = canonical_skill(skill)
    if not key:
        return False
    parts = key.split()
    if len(parts) == 1:
        return bool(
            re.search(rf"(?<!\w){re.escape(parts[0])}(?!\w)", resume_text, flags=re.I)
        )
    pat = (
        r"(?<!\w)"
        + r"[\s._/-]*".join(re.escape(p) for p in parts)
        + r"(?!\w)"
    )
    return bool(re.search(pat, resume_text, flags=re.I))


def _first_mention_pos(skill: str, resume_text: str) -> int:
    import re

    key = canonical_skill(skill)
    if not key or not resume_text:
        return 10**9
    parts = key.split()
    if len(parts) == 1:
        m = re.search(rf"(?<!\w){re.escape(parts[0])}(?!\w)", resume_text, flags=re.I)
        return m.start() if m else 10**9
    pat = (
        r"(?<!\w)"
        + r"[\s._/-]*".join(re.escape(p) for p in parts)
        + r"(?!\w)"
    )
    m = re.search(pat, resume_text, flags=re.I)
    return m.start() if m else 10**9


def _rank_primary_scrape_candidates(
    skills: Iterable[Any] | None,
    resume_text: str | None,
) -> List[str]:
    """Order skills for scrape primaries: stack langs, resume-mentioned tech, then rest."""
    from app import constants as C

    body = resume_text or ""
    hard = [s for s in normalize_skills(skills) if not _is_soft(canonical_skill(s))]
    if not hard:
        return []

    ordered: List[str] = []
    seen: set = set()

    def add(skill: str) -> None:
        k = canonical_skill(skill)
        if not k or k in seen:
            return
        seen.add(k)
        ordered.append(skill)

    # 1) Primary-stack languages (best scrape anchors)
    for s in hard:
        if not _stack_langs([s]):
            continue
        k = canonical_skill(s)
        if k in _STACK_NON_PRIMARY:
            continue
        add(s)

    # 2) Hard skills explicitly present in resume text (earlier in doc wins)
    mentioned = sorted(
        [
            (s, _first_mention_pos(s, body))
            for s in hard
            if canonical_skill(s) not in seen
            and canonical_skill(s) not in _STACK_NON_PRIMARY
            and _skill_mentioned_in_text(s, body)
        ],
        key=lambda pair: pair[1],
    )
    for s, _ in mentioned:
        add(s)

    # 3) Remaining hard skills (frameworks, cloud, etc.)
    for s in hard:
        k = canonical_skill(s)
        if k in seen or k in _STACK_NON_PRIMARY:
            continue
        add(s)

    # 4) Filler only if the list is thin (sql/html/css)
    for s in hard:
        add(s)

    return ordered


def infer_auto_primary_skills(
    skills: Iterable[Any] | None,
    resume_text: str | None = None,
    *,
    existing: Iterable[Any] | None = None,
    min_count: int | None = None,
    cap: int | None = None,
) -> List[str]:
    """Pick preferred (primary) scrape skills from merged profile + resume text.

    Preserves any skills the user already starred; fills up to at least ``min_count``
  (default 3) without exceeding ``cap``."""
    from app import constants as C

    min_n = min_count if min_count is not None else C.AUTO_PRIMARY_SKILLS_MIN
    limit = cap if cap is not None else C.AUTO_PRIMARY_SKILLS_CAP
    preserved = normalize_skills(existing or [])
    if len(preserved) > limit:
        return preserved

    out = list(preserved)
    seen = {canonical_skill(p) for p in out}
    target = min(max(min_n, len(out)), limit)

    for candidate in _rank_primary_scrape_candidates(skills, resume_text):
        if len(out) >= target:
            break
        k = canonical_skill(candidate)
        if k in seen:
            continue
        seen.add(k)
        out.append(candidate)

    return out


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


# Utility skills present in nearly every JD/resume — useful tags, useless as
# primary-stack signals (a Java job and a Node job both list SQL).
_STACK_NON_PRIMARY = {"sql", "html", "css"}
# Prose-poisoned short words: "\bgo\b"/\br\b fire on ordinary English in titles,
# so they only count as stack signals via explicit tags (skills/requirements
# sections tag them carefully), never via title scanning.
_TITLE_EXCLUDED_LANGS = {"go", "r"}
# Interchangeable languages: TypeScript devs work JavaScript routinely (and
# Node/JS overlap). Treat a hit on any member as a hit on the whole family so
# a TS-frontend user isn't vetoed off a JS role (or a JS user off Node).
_LANG_FAMILIES = {
    "javascript": ("javascript", "node js"),
    "node js": ("javascript", "node js"),
    "typescript": ("javascript", "node js", "typescript"),
}


def _expand_langs(langs: set) -> set:
    expanded = set(langs)
    for lang in langs:
        for member in _LANG_FAMILIES.get(lang, ()):
            expanded.add(member)
    return expanded


def _stack_langs(skills: Iterable[Any] | None) -> set:
    """Canonical primary-stack languages present in a tag/skill list.

    Token-subset match so "C#/.NET" (canonical "c# net") still counts as
    "c#", while "javascript" never counts as "java".
    """
    from app import constants as C

    langs = {canonical_skill(x) for x in C.LANGUAGES} - _STACK_NON_PRIMARY
    lang_tokens = {lang: _tokens(lang) for lang in langs}
    out = set()
    for s in skills or []:
        k = canonical_skill(s)
        if not k:
            continue
        if k in langs:
            out.add(k)
            continue
        kt = _tokens(k)
        for lang, lt in lang_tokens.items():
            if lt and lt <= kt:
                out.add(lang)
    return out


def _title_langs(title: str) -> set:
    """Primary-stack languages a job title pins down.

    Matches whole words with punctuation-flexible separators, so "Node.js",
    "node js" and "nodejs" all count, while "java" never matches "javascript".
    Framework phrases (Spring Boot → java, Golang → go, …) map to their language.
    """
    import re

    from app import constants as C

    low = (title or "").lower()
    if not low:
        return set()
    patterns: dict = {}
    for tok in C.LANGUAGES:
        key = canonical_skill(tok)
        if key in _TITLE_EXCLUDED_LANGS or key in _STACK_NON_PRIMARY:
            continue
        patterns.setdefault(key, key)
    for phrase, lang in getattr(C, "FRAMEWORK_LANGS", {}).items():
        patterns.setdefault(phrase, lang)
    hits = set()
    for phrase, lang in patterns.items():
        parts = phrase.split()
        if not parts:
            continue
        pat = (
            r"(?<!\w)"
            + r"[\s._/-]*".join(re.escape(p) for p in parts)
            + r"(?!\w)"
        )
        if re.search(pat, low):
            hits.add(lang)
    return hits


def stack_conflict(
    job_title: str | None,
    job_skills: Iterable[Any] | None,
    user_skills: Iterable[Any] | None,
) -> bool:
    """True when the job's primary stack shares no language with the user.

    Guards discovery: a "Java Developer" listing must never reach Discovered
    for a Node/JS profile just because its JD also mentions JavaScript, or
    because generic tags (git, docker, …) inflate the IDF score. Titles win
    over tags when they name a stack ("Java Developer" conflicts even if the
    description also lists JavaScript); tags decide for generic titles.
    """
    user_langs = _expand_langs(_stack_langs(user_skills))
    if not user_langs:
        return False  # empty/undetectable profile — never veto blind
    effective = _expand_langs(_title_langs(job_title)) or _expand_langs(
        _stack_langs(job_skills)
    )
    if not effective:
        return False
    return not (effective & user_langs)


_LOCATION_TOKENS = {
    "bangalore": ("bangalore", "bengaluru"),
    "bengaluru": ("bangalore", "bengaluru"),
    "gurgaon": ("gurgaon", "gurugram"),
    "gurugram": ("gurgaon", "gurugram"),
    "delhi": ("delhi", "new delhi", "ncr"),
    "mumbai": ("mumbai", "bombay"),
    "chennai": ("chennai", "madras"),
}


def _pref_matches_job_location(pref: str, job_lower: str) -> bool:
    if pref in job_lower:
        return True
    for token in _LOCATION_TOKENS.get(pref, (pref,)):
        if token in job_lower:
            return True
    return False


def location_ok(job_location: str | None, user_locations: Iterable[Any] | None) -> bool:
    """Job passes the user's location filter. Remote counts only if wanted."""
    prefs = [str(x).strip().lower() for x in (user_locations or []) if str(x).strip()]
    if not prefs:
        return True
    jl = (job_location or "").lower()
    if not jl.strip():
        return False
    if "remote" in jl:
        return "remote" in prefs
    return any(_pref_matches_job_location(p, jl) for p in prefs if p != "remote")
