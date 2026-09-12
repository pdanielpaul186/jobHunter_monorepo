"""Free-form skill extraction. Skills are plain name tags — matching is presence-based."""

import json
from typing import Any, Dict, List

from langchain_core.messages import HumanMessage, SystemMessage

from app import constants as C
from app.services.model_client import get_model_client
from app.utils.skills import normalize_skills


async def extract_job_skills(description: str, requirements: str) -> List[str]:
    """Extract required skill names from a job description. Returns tag list."""
    text = f"{description}\n\nRequirements:\n{requirements}"
    client = get_model_client()
    prompt = f"""Extract all technical skills, tools, frameworks, and domain knowledge required for this job.
Return ONLY a JSON array of skill name strings. No explanations, no objects.

Job Text:
{text[: C.JOB_TEXT_CHARS]}

Example: ["Python", "FastAPI", "PostgreSQL", "AWS"]"""

    try:
        response = await client.extract_llm.ainvoke(
            [
                SystemMessage(
                    content="You extract skill names from job descriptions. Output JSON arrays only."
                ),
                HumanMessage(content=prompt),
            ]
        )
        data = json.loads(response.content)
        skills = data if isinstance(data, list) else data.get("skills", [])
        names = [s if isinstance(s, str) else s.get("skill", "") for s in skills]
        if normalize_skills(names):
            return normalize_skills(names)
    except Exception:
        pass
    return _fallback_extract(text)


async def extract_resume_skills(resume_text: str) -> List[str]:
    """Extract skill names from a resume. Returns tag list."""
    client = get_model_client()
    prompt = f"""Extract all skills from this resume.
Return ONLY a JSON array of skill name strings. No explanations, no objects.

Resume:
{resume_text[: C.RESUME_TEXT_CHARS]}

Example: ["Python", "SQL", "Tableau"]"""

    try:
        response = await client.extract_llm.ainvoke(
            [
                SystemMessage(
                    content="You extract skill names from resumes. Output JSON arrays only."
                ),
                HumanMessage(content=prompt),
            ]
        )
        data = json.loads(response.content)
        skills = data if isinstance(data, list) else data.get("skills", [])
        names = [s if isinstance(s, str) else s.get("skill", "") for s in skills]
        if normalize_skills(names):
            return normalize_skills(names)
    except Exception:
        pass
    return _fallback_extract(resume_text)


async def extract_resume_profile(resume_text: str) -> Dict[str, Any]:
    """Extract current title (latest role) + experience from resume. No hardcoded defaults."""
    data = await extract_resume_all(resume_text)
    return {
        "current_title": data.get("current_title"),
        "experience": data.get("experience", []),
    }


async def extract_resume_all(resume_text: str) -> Dict[str, Any]:
    """Single LLM call: skill tags + latest title + experience. Halves worst-case CPU time."""
    client = get_model_client()
    prompt = f"""Extract from this resume:
1. All skill names as a JSON array of strings.
2. The CURRENT/LATEST job title (most recent position, top of experience section).
3. Work experience, most-recent first.

Resume:
{resume_text[: C.RESUME_TEXT_CHARS]}

Return ONLY this JSON, no explanations:
{{
  "skills": ["Python", "SQL"],
  "current_title": "exact latest job title as written, or null if not found",
  "experience": [
    {{"role": "...", "company": "...", "dates": "...", "location": "...", "bullets": ["..."], "technologies": ["..."]}}
  ]
}}
Never invent a job title — return null if no experience section exists."""

    response = await client.extract_llm.ainvoke(
        [
            SystemMessage(
                content="You extract resume data as compact JSON only. No explanations, no markdown."
            ),
            HumanMessage(content=prompt),
        ]
    )
    data = json.loads(response.content)
    raw_skills = data.get("skills", [])
    names = [s if isinstance(s, str) else s.get("skill", "") for s in raw_skills]
    return {
        "skills": normalize_skills(names),
        "current_title": data.get("current_title"),
        "experience": data.get("experience", []),
    }


def heuristic_title(resume_text: str) -> str | None:
    """Fast latest-role guess without LLM: first role-like line under Experience heading."""
    import re

    lines = [ln.strip() for ln in resume_text.splitlines() if ln.strip()]
    start = 0
    for i, ln in enumerate(lines):
        if re.fullmatch(
            r"(work\s+)?experience|employment(\s+history)?|professional\s+experience",
            ln,
            re.IGNORECASE,
        ):
            start = i + 1
            break
    for ln in lines[start : start + 12]:
        if len(ln) > 80:
            continue
        m = re.match(r"^(.{2,50}?)\s+(?:at|@|\||—|–|-)\s+(.{2,50})(\s+\(|$)", ln)
        if m and not re.search(
            r"\d{4}|present|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec",
            m.group(1),
            re.IGNORECASE,
        ):
            return m.group(1).strip()
    return None


def fallback_resume_result(resume_text: str) -> Dict[str, Any]:
    """Timeout guard fallback: keyword tags + heuristic title, no LLM."""
    return {
        "skills": _fallback_extract(resume_text),
        "current_title": heuristic_title(resume_text),
        "experience": [],
    }


SKILL_KEYWORDS = [
    "python",
    "java",
    "javascript",
    "typescript",
    "go",
    "rust",
    "c++",
    "c#",
    "ruby",
    "lua",
    "php",
    "laravel",
    "react",
    "vue",
    "angular",
    "svelte",
    "html",
    "css",
    "next.js",
    "django",
    "flask",
    "fastapi",
    "spring",
    "maven",
    "gradle",
    "node.js",
    "nodejs",
    "express",
    "postgresql",
    "mysql",
    "oracle",
    "mssql",
    "sql server",
    "mongodb",
    "redis",
    "influxdb",
    "dynamodb",
    "cloudfront",
    "s3",
    "lambda",
    "sqs",
    "sns",
    "elasticsearch",
    "aws",
    "gcp",
    "azure",
    "docker",
    "kubernetes",
    "terraform",
    "ansible",
    "nginx",
    "tomcat",
    "apache",
    "ci/cd",
    "git",
    "linux",
    "sql",
    "nosql",
    "graphql",
    "api",
    "rest",
    "grpc",
    "microservices",
    "machine learning",
    "ai",
    "sre",
    "reliability",
    "storage",
    "backup",
    "deep learning",
    "nlp",
    "computer vision",
    "data science",
    "pandas",
    "numpy",
    "scikit-learn",
    "tensorflow",
    "pytorch",
    "communication",
    "leadership",
    "teamwork",
    "problem solving",
    "project management",
    "agile",
    "testing",
    "test",
    "qa",
    "selenium",
    "cypress",
    "playwright",
    "monitoring",
    "prometheus",
    "grafana",
    "jira",
    "confluence",
    "networking",
    "salesforce",
    "scrum",
    "fintech",
    "healthcare",
    "e-commerce",
    "saas",
    "cybersecurity",
    "blockchain",
    "devops",
    "data engineering",
    "mlops",
    "backend",
    "frontend",
    "kafka",
    "rabbitmq",
    "jenkins",
    "github",
    "gitlab",
    "oauth",
    "redux",
    "airflow",
    "spark",
    "snowflake",
    "dbt",
    "swagger",
    "bash",
    "tableau",
    "excel",
]


# Skills whose bare word also occurs in plain English ("ready to go", "C-suite",
# "R&D", "its", "html", "interest"). These only count inside skills-like sections
# or alongside an unambiguous alias.
AMBIGUOUS_SKILLS = {"go", "c", "r"}

# Unambiguous aliases that prove an ambiguous skill ("golang" => "go")
SKILL_ALIASES = {
    "golang": "go",
    "gopher": "go",
}

SKILLS_SECTION_HINTS = {
    "skill",
    "requirement",
    "must have",
    "nice to have",
    "tech stack",
    "technolog",
    "qualification",
    "what you",
    "you bring",
    "experience",
    "proficiency",
    "expertise",
}


def _word_hit(text_lower: str, skill: str) -> bool:
    """Whole-word match via lookarounds (safe for symbols: c++, node.js, ci/cd)."""
    import re

    return (
        re.search(r"(?<!\w)" + re.escape(skill.lower()) + r"(?!\w)", text_lower)
        is not None
    )


def _skills_section_text(text: str) -> str:
    """Rough body of skills/requirements-like sections, for ambiguous skills."""
    lines = text.splitlines()
    keep, active = [], False
    for ln in lines:
        low = ln.strip().lower()
        if not low:
            active = False
            continue
        if len(low) < 60 and any(h in low for h in SKILLS_SECTION_HINTS):
            active = True
            continue
        if active:
            keep.append(ln)
    return "\n".join(keep).lower()


def _fallback_extract(text: str) -> List[str]:
    """Keyword tagger with word boundaries + ambiguity rules.

    Fixes the classic 'go'-in-prose false positive: short common words only
    count inside skills-like sections (or via an unambiguous alias).
    """
    text_lower = (text or "").lower()
    section_text = _skills_section_text(text or "")
    found = []
    for skill in SKILL_KEYWORDS:
        slow = skill.lower()
        if slow in AMBIGUOUS_SKILLS:
            if _word_hit(section_text, slow):
                found.append(skill)
                continue
            alias_hit = any(
                alias
                for alias, target in SKILL_ALIASES.items()
                if target == slow and _word_hit(text_lower, alias)
            )
            if alias_hit:
                found.append(skill)
        elif _word_hit(text_lower, slow):
            found.append(skill)
    return normalize_skills(found)


def fast_job_skills(description: str, requirements: str) -> List[str]:
    """Instant keyword tagger for job descriptions. No LLM — keeps the
    per-job pipeline fast on CPU. Matches the name-presence scoring model."""
    return _fallback_extract(f"{description or ''}\n{requirements or ''}")
