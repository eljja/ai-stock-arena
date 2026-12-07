from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

from app.services.shared_news import (
    PROVIDER_SPECS,
    QUOTA_EXCEEDED_MARKER,
    _is_in_provider_window,
    _is_provider_due,
)


def test_marketaux_schedule_stays_within_25_daily_cap():
    spec = PROVIDER_SPECS["marketaux"]
    assert spec["cadence_minutes"] == 30
    assert spec["weekdays_only"] is True

    # Simulate a full Monday (2026-12-07) at 30-minute ticks
    start = datetime(2026, 12, 7, 0, 0, tzinfo=UTC)
    allowed_slots = [
        start + timedelta(minutes=30 * i)
        for i in range(48)
        if _is_in_provider_window("marketaux", start + timedelta(minutes=30 * i))
    ]
    # 11:00 UTC (20:00 KST) through 21:30 UTC (06:30 KST) = 22 slots/day
    assert len(allowed_slots) == 22
    assert len(allowed_slots) < 25
    assert allowed_slots[0].hour == 11 and allowed_slots[0].minute == 0
    assert allowed_slots[-1].hour == 21 and allowed_slots[-1].minute == 30

    # Weekend (Saturday 2026-12-05) should have 0 slots
    sat = datetime(2026, 12, 5, 14, 0, tzinfo=UTC)
    assert _is_in_provider_window("marketaux", sat) is False


def test_naver_and_saveticker_remain_24x7():
    sat_night = datetime(2026, 12, 5, 3, 0, tzinfo=UTC)
    assert _is_in_provider_window("naver", sat_night) is True
    assert _is_in_provider_window("saveticker", sat_night) is True


def test_quota_exceeded_backs_off_until_next_utc_day():
    mock_session = MagicMock()
    event = MagicMock()
    event.created_at = datetime(2026, 12, 7, 13, 0, tzinfo=UTC)
    event.message = f"No marketaux shared news returned (marketaux_error:{QUOTA_EXCEEDED_MARKER}:HTTP402)."
    mock_session.scalar.return_value = event

    # 2 hours later on same UTC day (15:00 UTC) -> still backed off
    same_day = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)
    assert _is_provider_due(mock_session, "marketaux", cadence_minutes=30, now_utc=same_day) is False

    # Next UTC day during US window (2026-12-08 11:00 UTC) -> due again
    next_day = datetime(2026, 12, 8, 11, 0, tzinfo=UTC)
    assert _is_provider_due(mock_session, "marketaux", cadence_minutes=30, now_utc=next_day) is True
