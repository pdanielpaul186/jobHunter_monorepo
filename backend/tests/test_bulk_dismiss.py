import pytest
from pydantic import ValidationError
from uuid import uuid4

from app.schemas import BulkDismissRequest, BulkDismissResponse


def test_bulk_dismiss_request_max_ids():
    ids = [uuid4() for _ in range(100)]
    BulkDismissRequest(job_ids=ids)
    with pytest.raises(ValidationError):
        BulkDismissRequest(job_ids=ids + [uuid4()])


def test_bulk_dismiss_request_requires_ids():
    with pytest.raises(ValidationError):
        BulkDismissRequest(job_ids=[])


def test_bulk_dismiss_response_tracks_outcome_lists():
    a, b, d = uuid4(), uuid4(), uuid4()
    payload = BulkDismissResponse(
        dismissed=1,
        dismissed_ids=[a],
        skipped_engaged=[b],
        skipped_missing_count=2,
        skipped_already=[d],
    )
    assert payload.dismissed == 1
    assert payload.dismissed_ids == [a]
    assert payload.skipped_missing_count == 2
    assert payload.skipped_already == [d]


def classify_bulk_outcomes(rows):
    """Mirror bulk_dismiss_jobs bucketing + needs_commit (session_dirty) logic."""
    dismissed_ids = []
    skipped_engaged = []
    skipped_missing_count = 0
    skipped_already = []
    needs_commit = False
    for job_id, outcome, session_dirty in rows:
        if session_dirty:
            needs_commit = True
        if outcome == "dismissed":
            dismissed_ids.append(job_id)
        elif outcome == "engaged":
            skipped_engaged.append(job_id)
        elif outcome == "not_found":
            skipped_missing_count += 1
        elif outcome == "already_dismissed":
            skipped_already.append(job_id)
    return {
        "dismissed": len(dismissed_ids),
        "dismissed_ids": dismissed_ids,
        "skipped_engaged": skipped_engaged,
        "skipped_missing_count": skipped_missing_count,
        "skipped_already": skipped_already,
        "should_commit": needs_commit,
    }


def test_classify_bulk_outcomes_commit_when_session_dirty():
    jid = uuid4()
    none_new = classify_bulk_outcomes(
        [(jid, "already_dismissed", False), (uuid4(), "engaged", False)]
    )
    assert none_new["dismissed"] == 0
    assert none_new["should_commit"] is False
    assert none_new["skipped_already"] == [jid]

    cleanup_only = classify_bulk_outcomes([(jid, "already_dismissed", True)])
    assert cleanup_only["dismissed"] == 0
    assert cleanup_only["should_commit"] is True

    with_new = classify_bulk_outcomes([(jid, "dismissed", True)])
    assert with_new["should_commit"] is True