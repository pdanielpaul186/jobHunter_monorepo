"""Heuristic ATS readability score from extracted PDF text."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

from app.utils.pdf_text import extract_pdf_text

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w.-]+\.\w+")
_PHONE_RE = re.compile(r"(\+?\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}")
_SECTION_HINTS = {
    "summary": ("professional summary", "summary", "profile"),
    "skills": ("skills", "technical skills", "core competencies"),
    "experience": (
        "professional experience",
        "work experience",
        "experience",
        "employment",
    ),
    "education": ("education", "academic"),
}
# Rough emoji / symbol icons that add noise for parsers
_EMOJI_RE = re.compile(
    "[\U0001f300-\U0001faff\U00002600-\U000027bf\U0000fe00-\U0000fe0f]"
)


@dataclass
class AtsReport:
    score: int
    grade: str
    char_count: int
    extractable: bool
    sections_found: List[str] = field(default_factory=list)
    issues: List[str] = field(default_factory=list)
    tips: List[str] = field(default_factory=list)

    def to_dict(self):
        return {
            "score": self.score,
            "grade": self.grade,
            "char_count": self.char_count,
            "extractable": self.extractable,
            "sections_found": self.sections_found,
            "issues": self.issues,
            "tips": self.tips,
        }


def _grade(score: int) -> str:
    if score >= 90:
        return "Excellent"
    if score >= 75:
        return "Good"
    if score >= 55:
        return "Fair"
    return "Needs work"


def score_ats_text(text: str) -> AtsReport:
    raw = text or ""
    stripped = raw.strip()
    char_count = len(stripped)
    issues: List[str] = []
    tips: List[str] = []
    score = 100

    extractable = char_count >= 200
    if char_count < 100:
        score -= 45
        issues.append("Almost no text could be extracted — ATS parsers will fail.")
    elif char_count < 200:
        score -= 25
        issues.append("Low extracted text volume — risk of poor ATS parsing.")
    elif char_count < 400:
        score -= 10
        tips.append("More detail in experience bullets improves ATS keyword matching.")

    low = stripped.lower()
    sections_found = []
    for key, hints in _SECTION_HINTS.items():
        if any(h in low for h in hints):
            sections_found.append(key)

    if "skills" not in sections_found:
        score -= 12
        issues.append('Missing a clear "Skills" section heading.')
    if "experience" not in sections_found:
        score -= 12
        issues.append('Missing a clear "Experience" section heading.')
    if "summary" not in sections_found:
        score -= 5
        tips.append("A Professional Summary helps ATS and recruiters scan intent quickly.")

    if not _EMAIL_RE.search(stripped):
        score -= 15
        issues.append("No email address found in extracted text.")
    if not _PHONE_RE.search(stripped):
        score -= 5
        tips.append("Adding a phone number improves recruiter contact parsing.")

    if _EMOJI_RE.search(stripped):
        score -= 8
        issues.append("Emojis or icon characters detected — prefer plain text for ATS.")

    if stripped.count("\t") > 8:
        score -= 5
        issues.append("Many tab characters — multi-column layouts can confuse ATS.")

    if "▸" in stripped:
        score -= 5
        issues.append(
            "Decorative bullet character (▸) detected — prefer standard lists for ATS."
        )
    bullet_count = stripped.count("•")
    if bullet_count > 40:
        score -= 3
        tips.append(
            "Very high bullet count in extracted text — keep a single-column layout."
        )

    score = max(0, min(100, score))
    if score >= 75 and not tips:
        tips.append("Use the same headings when tailoring per job to keep ATS structure stable.")

    return AtsReport(
        score=score,
        grade=_grade(score),
        char_count=char_count,
        extractable=extractable,
        sections_found=sections_found,
        issues=issues,
        tips=tips,
    )


def score_ats_pdf(filepath: str | Path) -> AtsReport:
    return score_ats_text(extract_pdf_text(filepath))