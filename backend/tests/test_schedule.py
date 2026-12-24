"""Schedule conversion and due-window checks."""
from datetime import datetime, timezone
from types import SimpleNamespace

from app.utils.schedule import local_hhmm_to_utc, schedule_payload, utc_times_for
from app.services.scheduler import _is_user_due


def test_kolkata_morning_converts_to_utc():
    assert local_hhmm_to_utc("08:00", "Asia/Kolkata") == "02:30"
    assert utc_times_for(["09:30", "18:00"], "Asia/Kolkata") == ["04:00", "12:30"]


def test_schedule_payload_keeps_local_and_utc():
    payload = schedule_payload(
        {
            "scrape_enabled": True,
            "scrape_times": ["09:30", "18:15"],
            "scrape_timezone": "Asia/Kolkata",
        }
    )
    assert payload["times"] == ["09:30", "18:15"]
    assert payload["timezone"] == "Asia/Kolkata"
    assert payload["times_utc"] == ["04:00", "12:45"]


def test_user_due_only_inside_window_and_not_twice():
    user = SimpleNamespace(
        preferences={
            "scrape_enabled": True,
            "scrape_times": ["09:30"],
            "scrape_timezone": "Asia/Kolkata",
        },
        last_scrape_trigger_at=None,
    )
    # 09:35 IST = 04:05 UTC
    now = datetime(2026, 12, 24, 4, 5, tzinfo=timezone.utc)
    assert _is_user_due(user, now) is True

    user.last_scrape_trigger_at = datetime(2026, 12, 24, 4, 5)
    assert _is_user_due(user, now) is False

    later = datetime(2026, 12, 24, 5, 0, tzinfo=timezone.utc)  # 10:30 IST
    assert _is_user_due(user, later) is False


def test_user_due_catches_up_after_missed_tick():
    user = SimpleNamespace(
        preferences={
            "scrape_enabled": True,
            "scrape_times": ["09:30"],
            "scrape_timezone": "Asia/Kolkata",
        },
        last_scrape_trigger_at=None,
    )
    # 10:30 IST is outside a 15-minute window, but the 09:30 slot was never run.
    later = datetime(2026, 12, 24, 5, 0, tzinfo=timezone.utc)
    assert _is_user_due(user, later) is True

    before = datetime(2026, 12, 24, 3, 50, tzinfo=timezone.utc)  # 09:20 IST
    assert _is_user_due(user, before) is False
