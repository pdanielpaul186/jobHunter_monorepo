import asyncio
import os
import tempfile
import time
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
    UploadFile,
    File,
    Form,
    Query,
    BackgroundTasks,
)
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Dict, List, Optional
from uuid import UUID, uuid4

from app.api.deps import get_current_user, assert_not_dismissed
from app.database.session import AsyncSessionLocal, get_db
from app.database.models import ResumeVersion, User, Job
from app.schemas import (
    ResumeUploadResponse,
    ResumeVersionCreate,
    ResumeVersionResponse,
    ResumeTextResponse,
    ResumeAtsReportResponse,
)
from app.utils.resume_text import (
    require_resume_text,
    resume_text_preview,
    sync_profile_skills_in_resume_text,
    user_has_resume_text,
)
from app.agents.resume_builder.adapter import tailor_resume
from app import constants as C
from app.agents.resume_builder.formatter import generate_pdf_docx
from app.utils.skills import infer_auto_primary_skills, merge_skills, prune_language_skills
import structlog

logger = structlog.get_logger()
router = APIRouter(prefix="/resume", tags=["resume"])


class UploadTaskStatus(BaseModel):
    task_id: UUID
    status: str  # queued, parsing, extracting, saving, done, failed
    progress: str = ""
    progress_pct: int = 0
    started_at: float = 0.0
    used_fallback: bool = False
    result: Optional[ResumeUploadResponse] = None
    error: Optional[str] = None


# In-memory upload tasks (single worker, local setup)
_upload_tasks: Dict[str, UploadTaskStatus] = {}
_upload_task_owners: Dict[str, str] = {}
_preview_pdf_locks: Dict[str, asyncio.Lock] = {}
_preview_pdf_registry_lock = asyncio.Lock()


def _upload_task_for_user(task_id: str, user: User) -> UploadTaskStatus:
    if _upload_task_owners.get(task_id) != str(user.id):
        raise HTTPException(status_code=404, detail="Upload task not found")
    task = _upload_tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Upload task not found")
    return task


def _purge_stale_upload_tasks() -> None:
    """Drop finished or ancient upload tasks to bound in-memory growth."""
    now = time.time()
    stale: List[str] = []
    for tid, task in _upload_tasks.items():
        started = task.started_at or now
        age = now - started
        if task.status in ("done", "failed") and age > C.UPLOAD_TASK_TERMINAL_TTL_SECS:
            stale.append(tid)
        elif age > C.UPLOAD_TASK_MAX_TTL_SECS:
            stale.append(tid)
    for tid in stale:
        _upload_tasks.pop(tid, None)
        _upload_task_owners.pop(tid, None)


async def _preview_lock(user_id: UUID) -> asyncio.Lock:
    key = str(user_id)
    async with _preview_pdf_registry_lock:
        return _preview_pdf_locks.setdefault(key, asyncio.Lock())


@router.post("/upload", status_code=status.HTTP_202_ACCEPTED)
async def upload_resume(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    """Upload resume, parse immediately, extract skills in background. Poll status endpoint."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided")

    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in [".pdf", ".docx", ".doc"]:
        raise HTTPException(status_code=400, detail="Only PDF and DOCX files supported")

    # Save temp file (read fully now, process later)
    with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
        tmp.write(await file.read())
        tmp_path = tmp.name

    # Parse text now (fast) so corrupt files fail immediately
    try:
        parsed_text = (
            await _parse_pdf(tmp_path) if ext == ".pdf" else await _parse_docx(tmp_path)
        )
    except Exception as e:
        os.unlink(tmp_path)
        raise HTTPException(status_code=400, detail=f"Could not read file: {e}")

    _purge_stale_upload_tasks()
    task_id = uuid4()
    _upload_tasks[str(task_id)] = UploadTaskStatus(
        task_id=task_id,
        status="queued",
        progress="Queued for skill extraction",
        progress_pct=5,
        started_at=time.time(),
    )
    _upload_task_owners[str(task_id)] = str(current_user.id)
    background_tasks.add_task(
        _process_upload, str(task_id), str(current_user.id), parsed_text, tmp_path
    )
    return {"task_id": str(task_id), "status": "queued"}


@router.get("/upload-status/{task_id}")
async def upload_status(
    task_id: UUID,
    current_user: User = Depends(get_current_user),
):
    return _upload_task_for_user(str(task_id), current_user)


@router.get("/upload-progress/{task_id}")
async def upload_progress(
    task_id: UUID,
    token: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    """SSE stream of extraction progress (EventSource can't send headers, so ?token=)."""
    from fastapi.responses import StreamingResponse
    from app.api.deps import get_user_from_access_token
    import json as _json

    user = await get_user_from_access_token(token, db) if token else None
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")
    _upload_task_for_user(str(task_id), user)

    async def gen():
        while True:
            task = _upload_tasks.get(str(task_id))
            if task is None:
                yield f"data: {_json.dumps({'pct': 0, 'stage': 'unknown', 'status': 'missing'})}\n\n"
                break
            elapsed = int(time.time() - task.started_at) if task.started_at else 0
            yield f"data: {_json.dumps({'pct': task.progress_pct, 'stage': task.progress, 'status': task.status, 'error': task.error, 'elapsed': elapsed, 'fallback': task.used_fallback})}\n\n"
            if task.status in ("done", "failed"):
                break
            await asyncio.sleep(1)

    return StreamingResponse(gen(), media_type="text/event-stream")


async def _process_upload(task_id: str, user_id: str, parsed_text: str, tmp_path: str):
    task = _upload_tasks[task_id]
    try:
        from app.agents.scoring.skill_extractor import (
            extract_resume_all,
            fallback_resume_result,
        )

        task.status = "extracting"
        task.progress = "Extracting skills + role with local model (single pass)"
        task.progress_pct = 30
        # Single LLM call with timeout guard — fallback to keyword/heuristic so we never stick
        try:
            data = await asyncio.wait_for(
                extract_resume_all(parsed_text), timeout=C.RESUME_LLM_TIMEOUT_SECONDS
            )
        except (asyncio.TimeoutError, Exception) as e:
            logger.warning("llm_extract_fallback", task_id=task_id, error=str(e)[:200])
            task.used_fallback = True
            task.progress = "Model too slow — used fast keyword fallback"
            task.progress_pct = 60
            data = fallback_resume_result(parsed_text)

        task.progress = "Structuring skills + experience"
        task.progress_pct = 70
        extracted_skills = data.get("skills", [])
        current_title = data.get("current_title")
        experience = data.get("experience", [])

        suggestions = _generate_suggestions(extracted_skills, parsed_text)
        if not current_title:
            suggestions.append(
                "No job title found in resume — set your current title below"
            )

        task.status = "saving"
        task.progress = "Merging skills into your profile"
        task.progress_pct = 85
        async with AsyncSessionLocal() as db:
            result = await db.execute(select(User).where(User.id == UUID(user_id)))
            user = result.scalar_one()
            prefs = dict(user.preferences or {})
            merged = merge_skills(user.skills, extracted_skills)
            merged = prune_language_skills(
                merged,
                parsed_text,
                primary_skills=prefs.get("primary_skills"),
            )
            added = [
                s
                for s in merged
                if s.lower() not in {str(x).lower() for x in (user.skills or [])}
            ]
            user.skills = merged
            user.resume_text = sync_profile_skills_in_resume_text(parsed_text, merged)
            if current_title:
                prefs["current_title"] = current_title
            if not prefs.get("primary_skills_opt_out"):
                primaries = prefs.get("primary_skills") or []
                if not primaries:
                    auto = infer_auto_primary_skills(merged, parsed_text, existing=[])
                    if auto:
                        prefs["primary_skills"] = auto
                        prefs["primary_skills_opt_out"] = False
                elif len(primaries) < C.AUTO_PRIMARY_SKILLS_MIN:
                    auto = infer_auto_primary_skills(
                        merged, parsed_text, existing=primaries
                    )
                    if len(auto) > len(primaries):
                        prefs["primary_skills"] = auto
            if experience:
                prefs["experience"] = experience
            from app.utils.seniority import estimate_experience_years

            est_years = estimate_experience_years(parsed_text)
            if est_years:
                prefs["experience_years"] = est_years
            user.preferences = prefs
            await db.commit()

        task.status = "done"
        task.progress = f"Success — {len(added)} new skills added ({len(merged)} total)"
        task.progress_pct = 100
        task.result = ResumeUploadResponse(
            parsed_text=parsed_text[:2000],
            extracted_skills=extracted_skills,
            current_title=current_title,
            experience=experience,
            suggestions=suggestions,
        )
    except Exception as e:
        logger.error("upload_process_failed", task_id=task_id, error=str(e))
        task.status = "failed"
        task.error = str(e)[:500]
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        _purge_stale_upload_tasks()


async def _parse_pdf(filepath: str) -> str:
    """Parse PDF. Tries PyMuPDF, falls back to pdfplumber (pure Python)."""
    try:
        import fitz

        doc = fitz.open(filepath)
        text = ""
        for page in doc:
            text += page.get_text()
        doc.close()
        if text.strip():
            return text
    except (ImportError, OSError):
        pass

    import pdfplumber

    text = ""
    with pdfplumber.open(filepath) as pdf:
        for page in pdf.pages:
            text += (page.extract_text() or "") + "\n"
    if not text.strip():
        raise ValueError(
            "Could not extract text from PDF — is it scanned? Try DOCX instead."
        )
    return text


async def _parse_docx(filepath: str) -> str:
    """Parse DOCX using python-docx."""
    from docx import Document

    doc = Document(filepath)
    text = "\n".join([p.text for p in doc.paragraphs])
    return text


def _generate_suggestions(skills: list, text: str) -> List[str]:
    suggestions = []
    if len(skills) < C.MIN_SKILLS_SUGGESTION_COUNT:
        suggestions.append("Consider adding more technical skills to your profile")
    if "project" not in text.lower():
        suggestions.append("Add project experience to showcase practical skills")
    if "education" not in text.lower() and "degree" not in text.lower():
        suggestions.append("Include education background")
    return suggestions


def _preview_pdf_path(user: User):
    from app.agents.resume_builder.formatter import OUTPUT_DIR

    return OUTPUT_DIR / f"preview_{user.id}.pdf"


async def _ensure_preview_pdf(current_user: User, *, refresh: bool = False):
    from app.agents.resume_builder.source_resume import build_source_resume_data
    from app.agents.resume_builder.formatter import generate_pdf
    from app.config import get_settings

    path = _preview_pdf_path(current_user)
    lock = await _preview_lock(current_user.id)
    async with lock:
        if not refresh and path.is_file():
            return path
        settings = get_settings()
        data = build_source_resume_data(current_user)
        await generate_pdf(data, settings.DEFAULT_RESUME_TEMPLATE, filename=path.name)
        if not path.is_file():
            raise HTTPException(status_code=500, detail="Could not generate preview PDF")
        return path


@router.get("/preview")
async def preview_master_resume(
    current_user: User = Depends(get_current_user),
    refresh: bool = Query(
        False,
        description="Regenerate PDF (default: reuse cached preview file if present)",
    ),
):
    """ATS-oriented PDF preview (selectable text, single-column layout)."""
    require_resume_text(current_user)
    path = await _ensure_preview_pdf(current_user, refresh=refresh)
    return FileResponse(
        path,
        media_type="application/pdf",
        filename="jobhunter-resume-preview.pdf",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/preview/ats-report", response_model=ResumeAtsReportResponse)
async def preview_ats_report(
    current_user: User = Depends(get_current_user),
):
    """Heuristic ATS score from text extracted from the generated preview PDF."""
    require_resume_text(current_user)
    from app.agents.resume_builder.ats_score import score_ats_pdf

    path = _preview_pdf_path(current_user)
    if not path.is_file():
        path = await _ensure_preview_pdf(current_user, refresh=True)
    report = score_ats_pdf(path)
    return ResumeAtsReportResponse(**report.to_dict())


@router.get("/text", response_model=ResumeTextResponse)
async def get_resume_text(
    current_user: User = Depends(get_current_user),
    full: bool = Query(False, description="Return full resume_text when true"),
):
    """Preview or full canonical resume text stored from upload (no file on disk)."""
    from app.utils.resume_text import uploaded_resume_body

    if not user_has_resume_text(current_user):
        return ResumeTextResponse(has_resume_text=False)
    upload_body = uploaded_resume_body(current_user.resume_text).strip()
    stored = (current_user.resume_text or "").strip()
    preview, count, truncated = resume_text_preview(upload_body, full=False)
    if full:
        return ResumeTextResponse(
            has_resume_text=True,
            preview=preview,
            text=stored,
            char_count=len(stored),
            truncated=truncated,
        )
    return ResumeTextResponse(
        has_resume_text=True,
        preview=preview,
        char_count=count,
        truncated=truncated,
    )


@router.post("/generate", response_model=ResumeVersionResponse)
async def generate_resume(
    data: ResumeVersionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Generate tailored resume for a job."""
    require_resume_text(current_user)
    # Get job
    job_result = await db.execute(select(Job).where(Job.id == data.job_id))
    job = job_result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    await assert_not_dismissed(db, current_user.id, job.id)

    # Tailor resume
    tailored_content = await tailor_resume(current_user, job, db)

    # Generate PDF and DOCX
    pdf_url, docx_url = await generate_pdf_docx(tailored_content, data.template_name)

    # Save version
    resume_version = ResumeVersion(
        user_id=current_user.id,
        content=tailored_content,
        template_name=data.template_name,
        pdf_url=pdf_url,
        docx_url=docx_url,
        generated_for_job_id=job.id,
    )
    db.add(resume_version)
    await db.commit()
    await db.refresh(resume_version)

    return ResumeVersionResponse.model_validate(resume_version)


@router.get("/versions", response_model=List[ResumeVersionResponse])
async def list_resume_versions(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(ResumeVersion)
        .where(ResumeVersion.user_id == current_user.id)
        .order_by(ResumeVersion.created_at.desc())
    )
    versions = result.scalars().all()
    return [ResumeVersionResponse.model_validate(v) for v in versions]


@router.get("/versions/{version_id}", response_model=ResumeVersionResponse)
async def get_resume_version(
    version_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(ResumeVersion).where(
            ResumeVersion.id == version_id, ResumeVersion.user_id == current_user.id
        )
    )
    version = result.scalar_one_or_none()
    if not version:
        raise HTTPException(status_code=404, detail="Resume version not found")
    return ResumeVersionResponse.model_validate(version)


@router.get("/templates")
async def list_templates():
    """List available resume templates."""
    from app.agents.resume_builder.template_engine import template_engine

    return {"templates": template_engine.get_available_templates()}
