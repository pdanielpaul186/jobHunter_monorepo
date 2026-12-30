"""Phase 1 completion checks: resume_text SOT, guards, preview/ATS wiring, skill sync."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app import constants as C


def _user(**kwargs):
    defaults = {
        "id": uuid4(),
        "email": "user@example.com",
        "name": "User",
        "skills": [],
        "preferences": {},
        "whatsapp_id": None,
        "is_admin": False,
        "created_at": datetime.now(timezone.utc),
        "resume_text": None,
    }
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def test_phase1_default_template_is_ats():
    from app.config import get_settings

    assert get_settings().DEFAULT_RESUME_TEMPLATE == "ats"


def test_phase1_ats_template_on_disk():
    from app.agents.resume_builder.template_engine import template_engine

    names = template_engine.get_available_templates()
    assert "ats" in names


def test_phase1_api_routes_registered():
    from app.main import app

    paths = "".join(getattr(r, "path", "") or "" for r in app.routes)
    assert "/resume/text" in paths or "resume/text" in paths
    assert "resume/preview" in paths
    assert "resume/preview/ats-report" in paths or "ats-report" in paths


def test_user_profile_response_has_resume_text_upload_only():
    from app.api.v1.users import user_profile_response
    from app.utils.resume_text import sync_profile_skills_in_resume_text

    with_upload = _user(
        resume_text=sync_profile_skills_in_resume_text(
            "Uploaded body content here.", ["Python"]
        )
    )
    skills_only = _user(
        resume_text=sync_profile_skills_in_resume_text("", ["Python"])
    )
    prof_ok = user_profile_response(with_upload)
    prof_no = user_profile_response(skills_only)
    assert prof_ok.has_resume_text is True
    assert prof_no.has_resume_text is False


def test_require_resume_text_rejects_skills_only_footer():
    from app.utils.resume_text import require_resume_text, sync_profile_skills_in_resume_text

    user = _user(resume_text=sync_profile_skills_in_resume_text("", ["Go"]))
    with pytest.raises(HTTPException) as exc:
        require_resume_text(user)
    assert exc.value.status_code == 400


def test_uploaded_resume_body_strips_managed_footer():
    from app.utils.resume_text import (
        sync_profile_skills_in_resume_text,
        uploaded_resume_body,
    )

    full = sync_profile_skills_in_resume_text("Core CV text", ["Rust"])
    assert uploaded_resume_body(full) == "Core CV text"
    assert C.RESUME_PROFILE_SKILLS_HEADER in full


def test_build_source_resume_structured_experience_not_verbatim():
    from app.agents.resume_builder.source_resume import build_source_resume_data

    user = _user(
        skills=["Python"],
        preferences={
            "current_title": "Engineer",
            "experience": [
                {"role": "Dev", "company": "Co", "dates": "2020-2024", "bullets": ["Did X"]}
            ],
        },
        resume_text="Original upload paragraph.",
    )
    data = build_source_resume_data(user)
    assert len(data["experience"]) == 1
    assert not data["verbatim_resume"]


def test_tailor_adapter_merges_profile_skills(monkeypatch):
    """POST /applications/.../resume path uses merge_profile_skills_into_resume_data."""
    import asyncio

    from app.agents.resume_builder import adapter

    async def fake_tailor(self, user_profile, job, template="modern"):
        return {"skills": [{"name": "Python"}], "personal_info": {"name": "A"}}

    monkeypatch.setattr(adapter.ResumeAdapter, "tailor_resume", fake_tailor)
    user = _user(skills=["Python", "AddedLater"], preferences={})
    job = SimpleNamespace(
        title="J",
        company="C",
        description="",
        requirements="",
        skills_required=[],
        location="",
    )
    result = asyncio.run(adapter.tailor_resume(user, job, None))
    names = [s["name"] for s in result["skills"]]
    assert "Python" in names
    assert "AddedLater" in names


def test_add_job_highlights_with_experience_does_not_raise():
    from app.agents.resume_builder.adapter import ResumeAdapter

    adapter = ResumeAdapter()
    resume = {
        "skills": [{"name": "Python"}],
        "experience": [
            {
                "role": "Engineer",
                "company": "Co",
                "bullets": ["Built APIs in Python"],
                "technologies": [],
            }
        ],
    }
    job = {
        "skills_required": ["Python"],
        "title": "Python Engineer",
        "company": "HireCo",
        "description": "FastAPI backend",
        "requirements": "",
    }
    out = adapter._add_job_highlights(resume.copy(), job)
    assert len(out["experience"]) == 1


def test_purge_stale_upload_tasks_removes_old_terminal():
    import time as time_mod
    from uuid import uuid4
    from app.api.v1 import resume as resume_api
    from app.api.v1.resume import UploadTaskStatus
    from app import constants as C

    tid = "pytest-stale-task"
    resume_api._upload_tasks[tid] = UploadTaskStatus(
        task_id=uuid4(),
        status="done",
        started_at=time_mod.time() - C.UPLOAD_TASK_TERMINAL_TTL_SECS - 60,
    )
    resume_api._upload_task_owners[tid] = str(uuid4())
    resume_api._purge_stale_upload_tasks()
    assert tid not in resume_api._upload_tasks
    assert tid not in resume_api._upload_task_owners


def test_legacy_profile_skills_footer_stripped():
    from app.utils.resume_text import strip_profile_skills_block
    from app import constants as C

    legacy = C.RESUME_PROFILE_SKILLS_HEADER_LEGACY
    text = f"Upload body here.\n\n{legacy}\nJavaScript"
    assert strip_profile_skills_block(text) == "Upload body here."


def test_ats_report_serializes():
    from app.agents.resume_builder.ats_score import score_ats_text
    from app.schemas import ResumeAtsReportResponse

    report = score_ats_text(
        "Jane\njane@example.com\n555-111-2222\n\nSkills\nGo, Python\n\nProfessional Experience\nDev at Co\n"
    )
    model = ResumeAtsReportResponse(**report.to_dict())
    assert 0 <= model.score <= 100
    assert model.grade