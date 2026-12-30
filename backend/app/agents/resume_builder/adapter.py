from typing import Dict, Any, List, Optional
import json
import re

from app.services.model_client import get_model_client
from app.config import get_settings

settings = get_settings()


class ResumeAdapter:
    """Tailor resume content to match a specific job description."""

    def __init__(self):
        self.model_client = get_model_client()

    async def tailor_resume(
        self,
        user_profile: Dict[str, Any],
        job: Dict[str, Any],
        template: str = "modern",
    ) -> Dict[str, Any]:
        """
        Tailor the user's base resume for a specific job.
        Returns structured resume data ready for template rendering.
        """
        # Build base profile from user data
        base_resume = self._build_base_resume(user_profile)

        # Use LLM to tailor
        tailored = await self.model_client.tailor_resume(user_profile, job, template)

        # Merge with base (LLM might miss some fields)
        merged = self._merge_resumes(base_resume, tailored)

        # Add job-specific highlights
        merged = self._add_job_highlights(merged, job)

        return merged

    def _build_base_resume(self, user_profile: Dict[str, Any]) -> Dict[str, Any]:
        """Build base resume structure from user profile. Title comes from resume or UI — never hardcoded."""
        from app.utils.skills import normalize_skills

        skills = normalize_skills(user_profile.get("skills"))

        return {
            "personal_info": {
                "name": user_profile.get("name", ""),
                "title": user_profile.get("current_title") or "",
                "email": user_profile.get("email", ""),
                "phone": user_profile.get("phone", ""),
                "location": user_profile.get("location", ""),
                "linkedin": user_profile.get("linkedin", ""),
                "github": user_profile.get("github", ""),
                "portfolio": user_profile.get("portfolio", ""),
            },
            "summary": user_profile.get("summary", ""),
            "skills": [{"name": skill} for skill in skills],
            "experience": user_profile.get("experience", []),
            "education": user_profile.get("education", []),
            "projects": user_profile.get("projects", []),
            "certifications": user_profile.get("certifications", []),
        }

    def _merge_resumes(self, base: Dict, tailored: Dict) -> Dict:
        """Merge tailored resume with base, keeping tailored values where present."""
        merged = base.copy()

        for key in [
            "personal_info",
            "summary",
            "skills",
            "experience",
            "education",
            "projects",
            "certifications",
        ]:
            if key in tailored and tailored[key]:
                if isinstance(tailored[key], dict) and isinstance(
                    merged.get(key), dict
                ):
                    merged[key] = {**merged[key], **tailored[key]}
                elif isinstance(tailored[key], list) and tailored[key]:
                    merged[key] = tailored[key]
                else:
                    merged[key] = tailored[key]

        return merged

    def _add_job_highlights(self, resume: Dict, job: Dict[str, Any]) -> Dict:
        """Flag resume skills that match the job's required skills."""
        from app.utils.skills import normalize_skills

        job_skills = {s.lower() for s in normalize_skills(job.get("skills_required"))}
        for skill in resume.get("skills", []):
            name = skill["name"] if isinstance(skill, dict) else skill
            if str(name).lower() in job_skills:
                if isinstance(skill, dict):
                    skill["matched"] = True

        # Reorder experience by relevance
        if resume.get("experience"):
            resume["experience"] = self._reorder_experience(
                resume["experience"], self._job_keywords(job)
            )

        return resume

    @staticmethod
    def _job_keywords(job: Dict[str, Any]) -> set:
        """Token set for experience reordering (skills + JD text)."""
        from app.utils.skills import normalize_skills

        keywords: set = set()
        for skill in normalize_skills(job.get("skills_required")):
            key = skill.lower().strip()
            if key:
                keywords.add(key)
        blob = " ".join(
            str(job.get(f) or "")
            for f in ("title", "company", "description", "requirements")
        ).lower()
        for token in re.findall(r"[a-z0-9+#]{2,}", blob):
            keywords.add(token)
        return keywords

    def _reorder_experience(
        self, experience: List[Dict], job_keywords: set
    ) -> List[Dict]:
        """Reorder experience entries by keyword relevance."""

        def relevance_score(exp):
            text = " ".join(
                [
                    exp.get("role", ""),
                    exp.get("company", ""),
                    " ".join(exp.get("bullets", [])),
                    " ".join(exp.get("technologies", [])),
                ]
            ).lower()
            return sum(1 for kw in job_keywords if kw.lower() in text)

        return sorted(experience, key=relevance_score, reverse=True)


async def tailor_resume(user, job, db) -> Dict[str, Any]:
    """Convenience function for API."""
    adapter = ResumeAdapter()
    user_profile = {
        "name": user.name,
        "email": user.email,
        "current_title": user.preferences.get("current_title") or "",
        "phone": user.preferences.get("phone", ""),
        "location": user.preferences.get("location", ""),
        "linkedin": user.preferences.get("linkedin", ""),
        "github": user.preferences.get("github", ""),
        "portfolio": user.preferences.get("portfolio", ""),
        "summary": user.preferences.get("summary", ""),
        "skills": user.skills,
        "experience": user.preferences.get("experience", []),
        "education": user.preferences.get("education", []),
        "projects": user.preferences.get("projects", []),
        "certifications": user.preferences.get("certifications", []),
    }

    job_dict = {
        "title": job.title,
        "company": job.company,
        "description": job.description,
        "requirements": job.requirements,
        "skills_required": job.skills_required,
        "location": job.location,
    }

    from app.utils.resume_text import merge_profile_skills_into_resume_data

    tailored = await adapter.tailor_resume(user_profile, job_dict)
    return merge_profile_skills_into_resume_data(tailored, user.skills)
