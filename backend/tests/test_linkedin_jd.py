"""LinkedIn JD validation and guest fetcher parsing."""
from pathlib import Path

from app.agents.fetcher.linkedin_guest import LinkedInGuestFetcher
from app.utils.linkedin_jd import (
    is_linkedin_auth_wall,
    sanitize_linkedin_description,
    linkedin_description_usable,
)
from app import constants as C

FIXTURES = Path(__file__).parent / "fixtures"


def test_auth_wall_detects_signup_chrome():
    html = (FIXTURES / "linkedin_auth_wall.html").read_text()
    assert is_linkedin_auth_wall(html)
    assert sanitize_linkedin_description(html) == ""


def test_valid_guest_markup_not_auth_wall():
    html = (FIXTURES / "linkedin_job_guest.html").read_text()
    assert not is_linkedin_auth_wall(html)
    assert linkedin_description_usable(html, min_chars=100)


def test_parse_description_rejects_auth_wall_body():
    fetcher = LinkedInGuestFetcher()
    html = (FIXTURES / "linkedin_auth_wall.html").read_text()
    assert fetcher._parse_description(html, allow_body=True) == ""


def test_parse_description_extracts_guest_markup():
    fetcher = LinkedInGuestFetcher()
    html = (FIXTURES / "linkedin_job_guest.html").read_text()
    text = fetcher._parse_description(html, allow_body=False)
    assert "Senior Software Engineer" in text
    assert len(text) >= 100
    assert len(text) <= C.JOB_DESC_MAX_CHARS


def test_description_acceptable_requires_min_full_chars():
    fetcher = LinkedInGuestFetcher()
    short = "x" * (C.JD_MIN_FULL_CHARS - 1)
    assert not fetcher._description_acceptable(short)
    assert fetcher._description_acceptable("x" * C.JD_MIN_FULL_CHARS)