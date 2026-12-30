"""Build structured resume JSON from profile + uploaded text (no LLM)."""

from __future__ import annotations

from typing import Any, Dict, List

from app.database.models import User
from app.utils.resume_text import uploaded_resume_body
from app.utils.skills import normalize_skills


def build_source_resume_data(user: User) -> Dict[str, Any]:
    """Render master resume PDF from DB fields + parse text (not the original upload file)."""
    prefs = user.preferences or {}
    skills = normalize_skills(user.skills)
    upload_body = uploaded_resume_body(user.resume_text).strip()
    experience: List[Dict[str, Any]] = list(prefs.get("experience") or [])

    data: Dict[str, Any] = {
        "personal_info": {
            "name": user.name or "",
            "title": prefs.get("current_title") or "",
            "email": user.email or "",
            "phone": prefs.get("phone") or "",
            "location": prefs.get("location") or "",
            "linkedin": prefs.get("linkedin") or "",
            "github": prefs.get("github") or "",
            "portfolio": prefs.get("portfolio") or "",
        },
        "summary": (prefs.get("summary") or "").strip(),
        "skills": [{"name": s} for s in skills],
        "experience": experience,
        "education": list(prefs.get("education") or []),
        "projects": list(prefs.get("projects") or []),
        "certifications": list(prefs.get("certifications") or []),
        "verbatim_resume": "",
    }

    if experience:
        if not data["summary"] and upload_body:
            data["summary"] = upload_body[:1500]
    elif upload_body:
        data["verbatim_resume"] = upload_body

    return data