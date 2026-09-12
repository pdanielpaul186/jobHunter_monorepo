"""Content-based job deduplication.

Same posting scraped twice — across runs or across platforms with different
IDs — shares a fingerprint built from normalized title + company. The human
decides re-applies; the system never silently duplicates or re-suggests.
"""

import re
from typing import Any


def normalize_text(text: Any) -> str:
    t = str(text or "").lower().strip()
    t = re.sub(r"\([^)]*\)", " ", t)
    t = re.sub(r"[^\w\s+#]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


_NOISE_TOKENS = {
    "remote",
    "hybrid",
    "onsite",
    "full-time",
    "fulltime",
    "part-time",
    "contract",
    "urgent",
    "hiring",
    "immediate",
    "joiner",
}

_SENIORITY = {
    "sr": "senior",
    "sr.": "senior",
    "senior": "senior",
    "jr": "junior",
    "jr.": "junior",
    "junior": "junior",
    "lead": "lead",
    "principal": "principal",
    "staff": "staff",
    "i": "1",
    "ii": "2",
    "iii": "3",
    "iv": "4",
}


def job_fingerprint(title: Any, company: Any) -> str:
    """Coarse key: normalized title tokens + company. Narrows candidates only —
    the job description decides (see jd_duplicate). Seniority variants unify
    (Sr. == Senior) but levels stay distinct. Location/contract noise dropped.
    """
    tokens = []
    for t in normalize_text(title).split():
        if t in _NOISE_TOKENS:
            continue
        tokens.append(_SENIORITY.get(t, t))
    return f"{' '.join(tokens)}||{normalize_text(company)}"


_DESC_STOPWORDS = {
    "and",
    "the",
    "for",
    "with",
    "you",
    "your",
    "our",
    "will",
    "are",
    "have",
    "has",
    "this",
    "that",
    "from",
    "into",
    "role",
    "team",
    "work",
    "join",
    "looking",
    "seeking",
    "candidate",
    "experience",
    "years",
    "year",
    "new",
    "day",
    "we",
    "us",
    " job",
    "jobs",
    "apply",
    "about",
    "who",
    "what",
}


def desc_token_set(text: Any) -> set:
    """Significant tokens of a job description for similarity comparison."""
    return {
        t
        for t in normalize_text(text).split()
        if len(t) > 2 and t not in _DESC_STOPWORDS
    }


def jd_duplicate(a: Any, b: Any, threshold: float = 0.8) -> bool:
    """Same posting? Jaccard similarity on description token sets.

    Different teams hiring the same role write different JDs → kept separate.
    Empty/missing descriptions can't be compared → NOT duplicates (insert).
    """
    sa, sb = desc_token_set(a), desc_token_set(b)
    if not sa or not sb:
        return False
    return len(sa & sb) / len(sa | sb) >= threshold
