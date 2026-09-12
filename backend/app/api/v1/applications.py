from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from typing import List, Optional
from uuid import UUID
from datetime import datetime

from app.api.deps import get_current_user, assert_not_dismissed
from app.database.session import get_db
from app.database.models import (
    Application,
    Job,
    ApplicationStatus,
    ResumeVersion,
    User,
    DismissedJob,
)
from app.schemas import (
    ApplicationCreate,
    ApplicationUpdate,
    ApplicationResponse,
    KanbanColumn,
)

router = APIRouter(prefix="/applications", tags=["applications"])


VALID_TRANSITIONS = {
    ApplicationStatus.DISCOVERED: [
        ApplicationStatus.APPLIED,
        ApplicationStatus.ARCHIVED,
    ],
    ApplicationStatus.APPLIED: [
        ApplicationStatus.INTERVIEW,
        ApplicationStatus.REJECTED,
        ApplicationStatus.ARCHIVED,
    ],
    ApplicationStatus.INTERVIEW: [
        ApplicationStatus.OFFERED,
        ApplicationStatus.REJECTED,
        ApplicationStatus.ARCHIVED,
    ],
    ApplicationStatus.OFFERED: [ApplicationStatus.ARCHIVED],
    ApplicationStatus.REJECTED: [ApplicationStatus.ARCHIVED],
    ApplicationStatus.ARCHIVED: [],
}


@router.get("", response_model=List[ApplicationResponse])
async def list_applications(
    status: Optional[ApplicationStatus] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    dismissed = select(DismissedJob.job_id).where(
        DismissedJob.user_id == current_user.id
    )
    query = select(Application).where(
        Application.user_id == current_user.id, ~Application.job_id.in_(dismissed)
    )
    if status:
        query = query.where(Application.status == status)
    query = query.order_by(Application.updated_at.desc())

    result = await db.execute(query)
    apps = result.scalars().all()

    # Load job for each
    response = []
    for app in apps:
        job_result = await db.execute(select(Job).where(Job.id == app.job_id))
        job = job_result.scalar_one_or_none()
        app_resp = ApplicationResponse.model_validate(app)
        if job:
            from app.schemas import JobResponse

            app_resp.job = JobResponse.model_validate(job)
        response.append(app_resp)

    return response


@router.get("/kanban", response_model=List[KanbanColumn])
async def get_kanban(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.database.models import JobScore

    dismissed = select(DismissedJob.job_id).where(
        DismissedJob.user_id == current_user.id
    )
    result = await db.execute(
        select(Application, Job)
        .join(Job, Job.id == Application.job_id)
        .where(Application.user_id == current_user.id)
        .where(~Application.job_id.in_(dismissed))
        .order_by(Application.updated_at.desc())
    )
    rows = result.all()

    scores_result = await db.execute(
        select(JobScore).where(JobScore.user_id == current_user.id)
    )
    scores = {s.job_id: s for s in scores_result.scalars().all()}

    columns = {status: [] for status in ApplicationStatus}
    for app, job in rows:
        app_resp = ApplicationResponse.model_validate(app)
        from app.schemas import JobResponse

        app_resp.job = JobResponse.model_validate(job)
        sc = scores.get(app.job_id)
        if sc:
            app_resp.score = sc.score
            app_resp.matched_skills = list(sc.matched_skills or [])
            app_resp.missing_skills = list(sc.missing_skills or [])
        columns[app.status].append(app_resp)

    kanban = []
    for status in ApplicationStatus:
        apps = columns[status]
        kanban.append(
            KanbanColumn(
                status=status,
                title=status.value.title(),
                applications=apps,
                count=len(apps),
            )
        )

    return kanban


@router.post(
    "", response_model=ApplicationResponse, status_code=status.HTTP_201_CREATED
)
async def create_application(
    data: ApplicationCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # Check job exists
    job_result = await db.execute(select(Job).where(Job.id == data.job_id))
    job = job_result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    # Check not already applied
    existing = await db.execute(
        select(Application).where(
            Application.user_id == current_user.id, Application.job_id == data.job_id
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Already applied to this job")

    app = Application(
        user_id=current_user.id,
        job_id=data.job_id,
        status=ApplicationStatus.DISCOVERED,
        cover_letter=data.cover_letter,
    )
    db.add(app)
    await db.commit()
    await db.refresh(app)

    app_resp = ApplicationResponse.model_validate(app)
    from app.schemas import JobResponse

    app_resp.job = JobResponse.model_validate(job)
    return app_resp


@router.get("/{app_id}", response_model=ApplicationResponse)
async def get_application(
    app_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Application).where(
            Application.id == app_id, Application.user_id == current_user.id
        )
    )
    app = result.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    await assert_not_dismissed(db, current_user.id, app.job_id)

    job_result = await db.execute(select(Job).where(Job.id == app.job_id))
    job = job_result.scalar_one_or_none()

    app_resp = ApplicationResponse.model_validate(app)
    if job:
        from app.schemas import JobResponse

        app_resp.job = JobResponse.model_validate(job)
    return app_resp


@router.patch("/{app_id}", response_model=ApplicationResponse)
async def update_application(
    app_id: UUID,
    data: ApplicationUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Application).where(
            Application.id == app_id, Application.user_id == current_user.id
        )
    )
    app = result.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    await assert_not_dismissed(db, current_user.id, app.job_id)

    # Validate transition
    if data.status != app.status:
        allowed = VALID_TRANSITIONS.get(app.status, [])
        if data.status not in allowed:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid transition from {app.status.value} to {data.status.value}",
            )

        app.status = data.status
        now = datetime.utcnow()
        if data.status == ApplicationStatus.APPLIED:
            app.applied_at = now
        elif data.status == ApplicationStatus.INTERVIEW:
            app.interview_scheduled_at = data.interview_scheduled_at or now
        elif data.status == ApplicationStatus.OFFERED:
            app.offer_received_at = now
        elif data.status == ApplicationStatus.REJECTED:
            app.rejected_at = now

    if data.notes is not None:
        app.notes = data.notes

    if data.duplicate_warning is not None:
        app.duplicate_warning = data.duplicate_warning

    await db.commit()
    await db.refresh(app)

    job_result = await db.execute(select(Job).where(Job.id == app.job_id))
    job = job_result.scalar_one_or_none()

    app_resp = ApplicationResponse.model_validate(app)
    if job:
        from app.schemas import JobResponse

        app_resp.job = JobResponse.model_validate(job)
    return app_resp


@router.post("/{app_id}/resume", response_model=ApplicationResponse)
async def generate_tailored_resume(
    app_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Application).where(
            Application.id == app_id, Application.user_id == current_user.id
        )
    )
    app = result.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    await assert_not_dismissed(db, current_user.id, app.job_id)

    job_result = await db.execute(select(Job).where(Job.id == app.job_id))
    job = job_result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    # Trigger resume generation (async task in real impl)
    from app.agents.resume_builder.adapter import tailor_resume
    from app.agents.resume_builder.formatter import generate_pdf_docx

    tailored_content = await tailor_resume(current_user, job, db)
    pdf_path, docx_path = await generate_pdf_docx(tailored_content, "modern")

    resume_version = ResumeVersion(
        user_id=current_user.id,
        content=tailored_content,
        template_name="modern",
        pdf_url=pdf_path,
        docx_url=docx_path,
        generated_for_job_id=job.id,
    )
    db.add(resume_version)
    await db.flush()

    app.resume_version_id = resume_version.id
    if app.status == ApplicationStatus.DISCOVERED:
        app.status = ApplicationStatus.APPLIED
        app.applied_at = datetime.utcnow()

    await db.commit()
    await db.refresh(app)

    app_resp = ApplicationResponse.model_validate(app)
    from app.schemas import JobResponse

    app_resp.job = JobResponse.model_validate(job)
    return app_resp


@router.delete("/{app_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_application(
    app_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Application).where(
            Application.id == app_id, Application.user_id == current_user.id
        )
    )
    app = result.scalar_one_or_none()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    await assert_not_dismissed(db, current_user.id, app.job_id)

    await db.delete(app)
    await db.commit()
