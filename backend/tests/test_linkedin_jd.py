"""LinkedIn JD validation and guest fetcher parsing."""
from pathlib import Path

from app.agents.fetcher.linkedin_guest import LinkedInGuestFetcher
from app.utils.linkedin_jd import (
    is_linkedin_auth_wall,
    sanitize_linkedin_description,
    linkedin_description_usable,
    linkedin_enrichment_description,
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


def test_parse_description_json_ld_graph():
    fetcher = LinkedInGuestFetcher()
    html = (FIXTURES / "linkedin_job_jsonld_graph.html").read_text()
    text = fetcher._parse_description(html, allow_body=False)
    assert "Spark" in text


def test_parse_description_json_ld():
    fetcher = LinkedInGuestFetcher()
    html = (FIXTURES / "linkedin_job_jsonld.html").read_text()
    text = fetcher._parse_description(html, allow_body=False)
    assert "Backend Engineer" not in text  # title not in description field
    assert "Build APIs" in text
    assert len(text) >= C.JD_MIN_FULL_CHARS


def test_parse_description_extracts_guest_markup():
    fetcher = LinkedInGuestFetcher()
    html = (FIXTURES / "linkedin_job_guest.html").read_text()
    text = fetcher._parse_description(html, allow_body=False)
    assert "Senior Software Engineer" in text
    assert len(text) >= C.JD_MIN_FULL_CHARS
    assert len(text) <= C.JOB_DESC_MAX_CHARS


def test_description_acceptable_requires_min_full_chars():
    fetcher = LinkedInGuestFetcher()
    short = "x" * (C.JD_MIN_FULL_CHARS - 1)
    assert not fetcher._description_acceptable(short)
    assert fetcher._description_acceptable("x" * C.JD_MIN_FULL_CHARS)


def test_enrichment_replaces_corrupt_with_shorter_valid_jd():
    wall = (FIXTURES / "linkedin_auth_wall.html").read_text()
    good = (FIXTURES / "linkedin_job_guest.html").read_text()
    assert linkedin_enrichment_description(
        wall, good, min_full_chars=C.JD_MIN_FULL_CHARS
    ) == sanitize_linkedin_description(good)


def test_enrichment_clears_corrupt_when_fresh_empty():
    wall = (FIXTURES / "linkedin_auth_wall.html").read_text()
    assert linkedin_enrichment_description(wall, "", min_full_chars=C.JD_MIN_FULL_CHARS) == ""


def test_enrichment_clears_auth_wall_when_fresh_too_short():
    wall = (FIXTURES / "linkedin_auth_wall.html").read_text()
    partial = "A" * 150
    assert linkedin_enrichment_description(
        wall, partial, min_full_chars=C.JD_MIN_FULL_CHARS
    ) == ""


def test_enrichment_length_gate_requires_full_jd():
    stored = "snippet " * 10
    short_fresh = "y" * 250
    assert (
        linkedin_enrichment_description(
            stored, short_fresh, min_full_chars=C.JD_MIN_FULL_CHARS
        )
        is None
    )


def test_parse_junk_never_acceptable_as_full_description():
    fetcher = LinkedInGuestFetcher()
    wall_html = (FIXTURES / "linkedin_auth_wall.html").read_text()
    assert fetcher._parse_description(wall_html, allow_body=False) == ""
    assert not fetcher._description_acceptable(
        fetcher._parse_description(wall_html, allow_body=True)
    )