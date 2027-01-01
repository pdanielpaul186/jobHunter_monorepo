from typing import Dict, Any, List, Optional, TypedDict
from datetime import datetime
from uuid import UUID

from langgraph.graph import StateGraph, END

from app.database.models import Job, JobScore, User, Application, ApplicationStatus
from app.agents.scoring.skill_extractor import extract_job_skills, fast_job_skills
from app.agents.scoring.matcher import score_job_for_user
from app.agents.scoring.threshold import threshold_manager


async def get_or_create_discovered(db, user_id: UUID, job_id: UUID) -> None:
    """Above-threshold jobs appear in the Discovered kanban column."""
    from sqlalchemy import select

    existing = await db.execute(
        select(Application).where(
            Application.user_id == user_id, Application.job_id == job_id
        )
    )
    if existing.scalar_one_or_none() is None:
        db.add(
            Application(
                user_id=user_id,
                job_id=job_id,
                status=ApplicationStatus.DISCOVERED,
                auto_discovered=True,
            )
        )


from app.services.model_client import get_embedding
from app.database.session import AsyncSessionLocal, get_db_context
from app import constants as C
from app.utils.retry import with_overload_retry
import structlog

logger = structlog.get_logger()


class PipelineState(TypedDict, total=False):
    job_id: str
    source: str
    user_ids: List[str]
    current_user_idx: int
    job_skills: List[str]
    job_embedding: List[float]
    results: List[Dict[str, Any]]
    errors: List[str]


@with_overload_retry(operation="extract_skills")
async def _extract_with_retry(description: str, requirements: str) -> List[str]:
    return await extract_job_skills(description, requirements)


async def extract_skills_node(state: PipelineState) -> PipelineState:
    from sqlalchemy import select

    state = dict(state)
    state.setdefault("errors", [])
    state.setdefault("results", [])

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Job).where(Job.id == UUID(state["job_id"])))
        job = result.scalar_one_or_none()
        if not job:
            state["errors"].append(f"Job {state['job_id']} not found")
            return state
        desc, reqs = job.description or "", job.requirements or ""
        tag_source = f"{job.title or ''} {job.company or ''} {desc} {reqs}"

    from app.utils.skills import merge_skills

    # Always union stored tags (e.g. thin Naukri card tags like ["git"]) with
    # keyword tagging over title + description — neither source alone is complete
    skills = merge_skills(job.skills_required, fast_job_skills(tag_source, ""))
    logger.info("skills_merged", job_id=state["job_id"], skill_count=len(skills))
    state["job_skills"] = skills
    try:
        state["job_embedding"] = await get_embedding(" ".join(skills) or "job")
    except Exception as e:
        logger.warning("embedding_failed", error=str(e))
        state["job_embedding"] = None

    async with AsyncSessionLocal() as db:
        from sqlalchemy import select

        result = await db.execute(select(Job).where(Job.id == UUID(state["job_id"])))
        job = result.scalar_one_or_none()
        if job:
            job.skills_required = skills
            if state["job_embedding"]:
                job.embedding = state["job_embedding"]
            await db.commit()

    logger.info("skills_extracted", job_id=state["job_id"], skill_count=len(skills))
    return state


async def score_for_user_node(state: PipelineState) -> PipelineState:
    from sqlalchemy import select

    state = dict(state)
    idx = state.get("current_user_idx", 0)
    user_ids = state.get("user_ids", [])
    if idx >= len(user_ids):
        return state

    user_id = user_ids[idx]
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).where(User.id == UUID(user_id)))
        user = result.scalar_one_or_none()
        if not user:
            state.setdefault("errors", []).append(f"User {user_id} not found")
            state["current_user_idx"] = idx + 1
            return state
        user_skills = list(user.skills or [])
        job_skills = list(state.get("job_skills") or [])

    try:
        score_result = await score_job_for_user(user_skills, job_skills, "")
    except Exception as e:
        logger.error("scoring_failed", error=str(e))
        state.setdefault("errors", []).append(str(e))
        state["current_user_idx"] = idx + 1
        return state

    async with AsyncSessionLocal() as db:
        from sqlalchemy import select

        result = await db.execute(select(User).where(User.id == UUID(user_id)))
        user = result.scalar_one_or_none()
        job_result = await db.execute(
            select(Job).where(Job.id == UUID(state["job_id"]))
        )
        job = job_result.scalar_one_or_none()
        from app.utils.skills import location_ok, stack_conflict
        from app.utils.seniority import seniority_ok

        threshold = (
            threshold_manager.get_user_threshold(user)
            if user
            else C.DEFAULT_SCORE_THRESHOLD
        )
        stack_mismatch = stack_conflict(
            job.title if job else "",
            job_skills,
            user_skills,
        )
        seniority_pass, seniority_reason = seniority_ok(
            job.title if job else "",
            job.description if job else "",
            job.requirements if job else "",
            (user.preferences or {}).get("experience_years") if user else None,
        )
        threshold_met = (
            score_result["score"] >= C.MIN_DISCOVERY_SCORE
            and (
                score_result["score"] >= threshold
                or score_result.get("language_pass", False)
            )
        ) and location_ok(
            job.location if job else "",
            (user.preferences or {}).get("locations") if user else [],
        ) and not stack_mismatch and seniority_pass
        if stack_mismatch:
            logger.info(
                "stack_conflict_blocked",
                job_id=state["job_id"],
                user_id=user_id,
                title=(job.title if job else "")[:80],
            )
        if not seniority_pass:
            logger.info(
                "seniority_blocked",
                job_id=state["job_id"],
                user_id=user_id,
                title=(job.title if job else "")[:80],
                reason=seniority_reason,
            )
        db.add(
            JobScore(
                user_id=UUID(user_id),
                job_id=UUID(state["job_id"]),
                score=score_result["score"],
                matched_skills=score_result.get("matched_skills", []),
                missing_skills=score_result.get("missing_skills", []),
                languages_matched=score_result.get("languages_matched", []),
                language_pass=score_result.get("language_pass", False),
                threshold_met=threshold_met,
            )
        )
        await db.flush()
        # Above threshold → appears in the Discovered kanban column
        if threshold_met:
            await get_or_create_discovered(db, UUID(user_id), UUID(state["job_id"]))
        await db.commit()
        state.setdefault("results", []).append(
            {
                "user_id": user_id,
                "score": score_result["score"],
                "threshold_met": threshold_met,
                "threshold": threshold,
            }
        )

    state["current_user_idx"] = idx + 1
    return state


async def notify_user_node(state: PipelineState) -> PipelineState:
    state = dict(state)
    for result in state.get("results") or []:
        if result.get("threshold_met"):
            logger.info(
                "notification_queued",
                user_id=result["user_id"],
                job_id=state.get("job_id"),
            )
    return state


def should_continue_scoring(state: PipelineState) -> str:
    if state.get("current_user_idx", 0) < len(state.get("user_ids", [])):
        return "score_user"
    return "notify"


def build_graph():
    workflow = StateGraph(PipelineState)
    workflow.add_node("extract_skills", extract_skills_node)
    workflow.add_node("score_user", score_for_user_node)
    workflow.add_node("notify", notify_user_node)
    workflow.set_entry_point("extract_skills")
    workflow.add_edge("extract_skills", "score_user")
    workflow.add_conditional_edges(
        "score_user",
        should_continue_scoring,
        {"score_user": "score_user", "notify": "notify"},
    )
    workflow.add_edge("notify", END)
    return workflow.compile()


async def run_scoring_pipeline(
    source: Optional[str] = None,
    *,
    job_ids: Optional[List[str]] = None,
    rescoring: bool = False,
) -> Dict[str, Any]:
    from sqlalchemy import select

    async with get_db_context() as db:
        users_result = await db.execute(select(User).where(User.is_active == True))
        users = users_result.scalars().all()
        user_ids = [str(u.id) for u in users]
        if not user_ids:
            return {"error": "No active users"}
        if job_ids:
            ids = [UUID(j) for j in job_ids]
            jobs_result = await db.execute(select(Job).where(Job.id.in_(ids)))
            jobs = jobs_result.scalars().all()
            if rescoring and jobs:
                job_pk = [j.id for j in jobs]
                old_scores = await db.execute(
                    select(JobScore).where(JobScore.job_id.in_(job_pk))
                )
                for row in old_scores.scalars().all():
                    await db.delete(row)
                await db.commit()
        else:
            query = select(Job).where(~Job.job_scores.any())
            if source:
                query = query.where(Job.source == source)
            jobs_result = await db.execute(
                query.order_by(Job.fetched_at.desc()).limit(C.SCORING_BATCH_LIMIT)
            )
            jobs = jobs_result.scalars().all()
        job_ids = [(str(j.id), j.source) for j in jobs]

    if not job_ids:
        return {"message": "No new jobs to score"}

    app = build_graph()
    results = []
    for job_id, job_source in job_ids:
        initial: PipelineState = {
            "job_id": job_id,
            "source": job_source,
            "user_ids": user_ids,
            "current_user_idx": 0,
            "results": [],
            "errors": [],
        }
        try:
            final_state = await app.ainvoke(initial)
            results.append(
                {
                    "job_id": job_id,
                    "scored_users": len(final_state.get("results", [])),
                    "errors": final_state.get("errors", []),
                }
            )
        except Exception as e:
            logger.error("pipeline_job_failed", job_id=job_id, error=str(e))
            results.append({"job_id": job_id, "scored_users": 0, "errors": [str(e)]})
    return {"processed": len(job_ids), "results": results}
