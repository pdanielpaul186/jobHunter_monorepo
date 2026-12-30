"""Seniority / experience estimation helpers."""

from app.utils.seniority import estimate_experience_years


def test_estimate_prefers_years_of_experience_over_early_education_band():
    resume = """
    Education: 2-3 years coursework in algorithms.
    Professional summary: 8 years of experience building distributed systems.
    """
    assert estimate_experience_years(resume) == 8


def test_estimate_uses_local_experience_context_for_ranges():
    resume = "Career: 5–7 years of experience in backend engineering."
    assert estimate_experience_years(resume) == 5


def test_estimate_ignores_range_without_experience_nearby():
    resume = "Volunteer: 1-2 years mentoring. Summary: 6+ years of experience."
    assert estimate_experience_years(resume) == 6