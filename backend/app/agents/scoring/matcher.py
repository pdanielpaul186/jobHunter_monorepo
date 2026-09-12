"""Name-based skill matching. A skill counts if present — no proficiency levels."""

import time
from typing import Any, Dict, List

from app.utils.skills import match_skills, _idf_weights

_idf_cache: dict = {"at": 0.0, "map": None}
IDF_TTL_SECONDS = 600


async def corpus_idf(force: bool = False) -> dict | None:
    """Corpus IDF weights, cached 10 min. Rare corpus skills weigh more."""
    now = time.time()
    if (
        not force
        and _idf_cache["map"] is not None
        and now - _idf_cache["at"] < IDF_TTL_SECONDS
    ):
        return _idf_cache["map"]
    try:
        from sqlalchemy import select
        from app.database.session import AsyncSessionLocal
        from app.database.models import Job

        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(Job.skills_required))).scalars().all()
        idf = _idf_weights([list(r or []) for r in rows])
        _idf_cache.update(at=now, map=idf)
        return idf
    except Exception:
        return _idf_cache["map"]


async def score_job_for_user(
    user_skills: List[str] | None,
    job_skills: List[str] | None,
    job_description: str = "",
) -> Dict[str, Any]:
    """Score = IDF-weighted % of required skills the user has. No LLM needed."""
    result = match_skills(user_skills, job_skills, idf=await corpus_idf())
    result["reasoning"] = (
        f"{len(result['matched_skills'])}/{len(result['matched_skills']) + len(result['missing_skills'])} "
        "required skills present"
        if (result["matched_skills"] or result["missing_skills"])
        else "No required skills listed"
    )
    return result
