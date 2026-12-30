"""Phase 1 — resume_text helpers and tailor guard."""

import pytest
from fastapi import HTTPException
from types import SimpleNamespace

from app.utils.resume_text import (
    RESUME_TEXT_REQUIRED_DETAIL,
    merge_profile_skills_into_resume_data,
    profile_skills_block,
    require_resume_text,
    resume_text_preview,
    strip_profile_skills_block,
    sync_profile_skills_in_resume_text,
    uploaded_resume_body,
    user_has_resume_text,
)
from app import constants as C


def test_user_has_resume_text_strict():
    empty = SimpleNamespace(resume_text=None)
    blank = SimpleNamespace(resume_text="   \n")
    ok = SimpleNamespace(resume_text="Senior engineer with 5 years experience.")
    skills_only = SimpleNamespace(
        resume_text=sync_profile_skills_in_resume_text("", ["JavaScript"])
    )
    assert user_has_resume_text(empty) is False
    assert user_has_resume_text(blank) is False
    assert user_has_resume_text(ok) is True
    assert user_has_resume_text(skills_only) is False


def test_require_resume_text_raises():
    user = SimpleNamespace(resume_text="")
    with pytest.raises(HTTPException) as exc:
        require_resume_text(user)
    assert exc.value.status_code == 400
    assert RESUME_TEXT_REQUIRED_DETAIL in exc.value.detail


def test_require_resume_text_accepts_upload_body():
    user = SimpleNamespace(resume_text="Parsed resume from upload.")
    require_resume_text(user)


def test_strip_profile_skills_block_idempotent():
    base = "Hello world"
    footered = sync_profile_skills_in_resume_text(base, ["SQL"])
    assert strip_profile_skills_block(footered) == base
    assert uploaded_resume_body(footered) == base


def test_resume_text_preview_truncation():
    long = "a" * (C.RESUME_PREVIEW_CHARS + 50)
    body, count, truncated = resume_text_preview(long, full=False)
    assert len(body) == C.RESUME_PREVIEW_CHARS
    assert count == len(long)
    assert truncated is True

    full_body, full_count, full_trunc = resume_text_preview(long, full=True)
    assert full_body == long
    assert full_count == len(long)
    assert full_trunc is False


def test_sync_profile_skills_appends_and_updates_block():
    base = "Jane Doe\nExperience\n- Built APIs"
    synced = sync_profile_skills_in_resume_text(base, ["JavaScript", "React"])
    assert C.RESUME_PROFILE_SKILLS_HEADER in synced
    assert profile_skills_block(synced) == ["JavaScript", "React"]
    updated = sync_profile_skills_in_resume_text(synced, ["JavaScript", "Rust"])
    assert profile_skills_block(updated) == ["JavaScript", "Rust"]
    assert "Built APIs" in updated
    cleared = sync_profile_skills_in_resume_text(updated, [])
    assert C.RESUME_PROFILE_SKILLS_HEADER not in cleared
    assert "Built APIs" in cleared


def test_build_source_resume_data_verbatim_when_no_experience():
    from types import SimpleNamespace
    from app.agents.resume_builder.source_resume import build_source_resume_data
    from app.utils.resume_text import sync_profile_skills_in_resume_text

    user = SimpleNamespace(
        name="Ada",
        email="ada@test.com",
        skills=["Go"],
        preferences={"current_title": "Engineer"},
        resume_text=sync_profile_skills_in_resume_text("Line one\nLine two", ["Go"]),
    )
    data = build_source_resume_data(user)
    assert data["verbatim_resume"] == "Line one\nLine two"
    assert data["skills"][0]["name"] == "Go"


def test_merge_profile_skills_into_resume_data():
    data = {"skills": [{"name": "Python"}]}
    out = merge_profile_skills_into_resume_data(data, ["Python", "Kubernetes"])
    names = [s["name"] for s in out["skills"]]
    assert names == ["Python", "Kubernetes"]