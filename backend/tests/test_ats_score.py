"""ATS heuristic scoring tests (text layer — no PDF required)."""

from app.agents.resume_builder.ats_score import score_ats_text


def _sample_resume_text():
    return """
John Doe
Software Engineer
john.doe@example.com | 555-123-4567 | Austin, TX

Professional Summary
Backend engineer with 5 years building APIs and data pipelines.

Skills
Python, PostgreSQL, FastAPI, AWS, Docker

Professional Experience
Senior Engineer — Acme Corp
2020 — Present
- Built REST services handling 10k req/s
- Led migration to PostgreSQL

Education
B.S. Computer Science — State University (2018)
"""


def test_ats_score_strong_resume():
    report = score_ats_text(_sample_resume_text())
    assert report.score >= 75
    assert report.extractable is True
    assert "skills" in report.sections_found
    assert "experience" in report.sections_found
    assert not report.issues or report.score >= 75


def test_ats_score_empty_text():
    report = score_ats_text("")
    assert report.score < 50
    assert report.extractable is False
    assert any("extract" in i.lower() or "text" in i.lower() for i in report.issues)


def test_ats_score_penalizes_decorative_triangle_bullet():
    base = _sample_resume_text()
    report = score_ats_text(base.replace("- Built", "▸ Built"))
    plain = score_ats_text(base)
    assert report.score < plain.score
    assert any("▸" in i for i in report.issues)


def test_ats_score_missing_email_penalized():
    report = score_ats_text(
        "Skills\nPython\n\nProfessional Experience\nDid things as engineer."
    )
    assert any("email" in i.lower() for i in report.issues)


def test_ats_report_to_dict_keys():
    report = score_ats_text(_sample_resume_text())
    d = report.to_dict()
    assert set(d.keys()) >= {
        "score",
        "grade",
        "char_count",
        "extractable",
        "sections_found",
        "issues",
        "tips",
    }