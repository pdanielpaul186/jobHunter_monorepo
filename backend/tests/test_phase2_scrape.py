"""Phase 2: auto-primary, Java prune, scrape-plan helpers."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import asyncio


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


def test_prune_drops_java_for_js_profile_without_java_in_resume():
    from app.utils.skills import prune_language_skills

    skills = ["JavaScript", "React", "Java", "Docker"]
    resume = "Senior engineer with 5 years of TypeScript and Node.js."
    out = prune_language_skills(skills, resume)
    assert "Java" not in out
    assert "JavaScript" in out


def test_prune_keeps_java_when_word_in_resume():
    from app.utils.skills import prune_language_skills

    skills = ["JavaScript", "Java"]
    resume = "Built microservices in Java and React frontends."
    out = prune_language_skills(skills, resume)
    assert "Java" in out


def test_prune_keeps_java_when_starred_primary():
    from app.utils.skills import prune_language_skills

    skills = ["TypeScript", "Java"]
    resume = "Full-stack TypeScript developer."
    out = prune_language_skills(skills, resume, primary_skills=["Java"])
    assert "Java" in out


def test_prune_does_not_drop_java_for_java_only_profile():
    from app.utils.skills import prune_language_skills

    skills = ["Java", "Spring Boot"]
    resume = "Backend engineer."
    out = prune_language_skills(skills, resume)
    assert "Java" in out


def test_javascript_resume_does_not_trigger_java_word_boundary():
    from app.utils.skills import prune_language_skills

    skills = ["JavaScript", "Java"]
    resume = "Expert in JavaScript frameworks."
    out = prune_language_skills(skills, resume)
    assert "Java" not in out


def test_infer_auto_primary_fills_three_from_resume_and_skills():
    from app.utils.skills import infer_auto_primary_skills

    skills = ["React", "TypeScript", "PostgreSQL", "Docker", "AWS"]
    resume = (
        "Senior engineer with 6 years TypeScript, React, PostgreSQL, "
        "Docker, and AWS."
    )
    prim = infer_auto_primary_skills(skills, resume)
    assert len(prim) == 3
    assert "TypeScript" in prim
    assert "Java" not in prim


def test_infer_auto_primary_preserves_manual_and_tops_up_to_three():
    from app.utils.skills import infer_auto_primary_skills

    skills = ["Python", "Django", "FastAPI", "PostgreSQL"]
    resume = "Backend dev using Python, Django, FastAPI, and PostgreSQL."
    prim = infer_auto_primary_skills(skills, resume, existing=["Django"])
    assert prim[0] == "Django"
    assert len(prim) >= 3


def test_infer_auto_primary_uses_resume_mention_order():
    from app.utils.skills import infer_auto_primary_skills

    skills = ["Kubernetes", "Go", "Python"]
    resume = "Built APIs in Python; later moved to Go and Kubernetes."
    prim = infer_auto_primary_skills(skills, resume)
    assert prim.index("Python") < prim.index("Kubernetes")


def test_user_preferences_preserves_experience_years_on_merge():
    from app.schemas import UserPreferences

    base = UserPreferences(experience_years=6, locations=["Remote"]).model_dump()
    merged = {**base, "current_title": "Engineer"}
    kept = UserPreferences(**merged)
    assert kept.experience_years == 6
    assert kept.current_title == "Engineer"


def test_user_preferences_primary_opt_out_when_empty_primaries():
    from app.schemas import UserPreferences

    p = UserPreferences(primary_skills=[], primary_skills_opt_out=True)
    assert p.primary_skills_opt_out is True


def test_scrape_fallback_note_with_primaries():
    from app.utils.scrape_plan import scrape_fallback_note

    assert scrape_fallback_note({"primary_skills": ["Python"]}) is None


def test_scrape_fallback_note_without_primaries():
    from app.utils.scrape_plan import scrape_fallback_note

    note = scrape_fallback_note({"roles": ["backend engineer"]})
    assert note and "Primary skills not set" in note
    assert scrape_fallback_note({}) and "default" in scrape_fallback_note({}).lower()


def test_scrape_plan_uses_primary_anchor(monkeypatch):
    from app.utils.scrape_plan import scrape_plan_for_user

    user = _user(
        preferences={
            "primary_skills": ["Python", "Django"],
            "locations": ["Remote"],
            "experience_years": 6,
        }
    )

    async def fake_queries(u):
        assert u is user
        return (["Python Django", "Python AWS"], ["Remote", "Bangalore"])

    monkeypatch.setattr(
        "app.services.scheduler._queries_for_user",
        fake_queries,
    )

    plan = asyncio.run(scrape_plan_for_user(user))
    assert plan.uses_primary_anchor is True
    assert plan.keywords == ["Python Django", "Python AWS"]
    assert plan.experience_years == 6
    assert plan.naukri_experience_min == 4
    assert plan.naukri_experience_max == 11
    assert plan.fallback_note is None