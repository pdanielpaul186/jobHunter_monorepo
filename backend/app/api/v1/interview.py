from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List, Optional
from uuid import UUID

from app.api.deps import get_current_user, assert_not_dismissed
from app.database.session import get_db
from app.database.models import InterviewPrep, Job, User
from app.schemas import InterviewPrepResponse, LearningResource, StudyPlanWeek
from app.agents.interview_prep.analyzer import analyze_skill_gaps, generate_prep_plan

router = APIRouter(prefix="/interview-prep", tags=["interview-prep"])


@router.get("/{job_id}", response_model=InterviewPrepResponse)
async def get_interview_prep(
    job_id: UUID,
    regenerate: bool = Query(False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # Check if prep exists
    result = await db.execute(
        select(InterviewPrep).where(
            InterviewPrep.user_id == current_user.id, InterviewPrep.job_id == job_id
        )
    )
    prep = result.scalar_one_or_none()

    # Get job
    job_result = await db.execute(select(Job).where(Job.id == job_id))
    job = job_result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    await assert_not_dismissed(db, current_user.id, job.id)

    # Get job score for matched skills
    from app.database.models import JobScore

    score_result = await db.execute(
        select(JobScore).where(
            JobScore.user_id == current_user.id, JobScore.job_id == job_id
        )
    )
    score = score_result.scalar_one_or_none()

    if not prep or regenerate:
        # Generate new prep
        user_skills = list(current_user.skills or [])
        job_skills = list(job.skills_required or [])
        matched_skills = (
            list(score.matched_skills) if score and score.matched_skills else []
        )

        gap_skills = await analyze_skill_gaps(user_skills, job_skills, matched_skills)
        prep_data = await generate_prep_plan(
            matched_skills,
            gap_skills,
            {
                "title": job.title,
                "company": job.company,
                "description": job.description,
                "requirements": job.requirements,
            },
        )

        if prep:
            prep.matched_skills = prep_data["matched_skills"]
            prep.gap_skills = prep_data["gap_skills"]
            prep.learning_resources = prep_data["learning_resources"]
            prep.study_plan = prep_data["study_plan"]
        else:
            prep = InterviewPrep(user_id=current_user.id, job_id=job_id, **prep_data)
            db.add(prep)

        await db.commit()
        await db.refresh(prep)

    return InterviewPrepResponse.model_validate(prep)


@router.post("/{job_id}/regenerate", response_model=InterviewPrepResponse)
async def regenerate_interview_prep(
    job_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await get_interview_prep(
        job_id, regenerate=True, current_user=current_user, db=db
    )


@router.get("/{job_id}/resources", response_model=List[LearningResource])
async def get_learning_resources(
    job_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await assert_not_dismissed(db, current_user.id, job_id)
    prep_result = await db.execute(
        select(InterviewPrep).where(
            InterviewPrep.user_id == current_user.id, InterviewPrep.job_id == job_id
        )
    )
    prep = prep_result.scalar_one_or_none()
    if not prep:
        raise HTTPException(
            status_code=404, detail="Interview prep not found. Generate it first."
        )

    return prep.learning_resources


@router.get("/{job_id}/plan", response_model=List[StudyPlanWeek])
async def get_study_plan(
    job_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await assert_not_dismissed(db, current_user.id, job_id)
    prep_result = await db.execute(
        select(InterviewPrep).where(
            InterviewPrep.user_id == current_user.id, InterviewPrep.job_id == job_id
        )
    )
    prep = prep_result.scalar_one_or_none()
    if not prep:
        raise HTTPException(
            status_code=404, detail="Interview prep not found. Generate it first."
        )

    return prep.study_plan
