from datetime import datetime, timedelta, timezone

import pytest

from app.clock import FakeClock, SystemClock


def test_system_clock_returns_utc_aware_datetime() -> None:
    now = SystemClock().now()
    assert now.tzinfo is timezone.utc


def test_fake_clock_normalizes_and_advances_time() -> None:
    clock = FakeClock(datetime(2026, 1, 1, 8, tzinfo=timezone(timedelta(hours=8))))

    assert clock.now() == datetime(2026, 1, 1, 0, tzinfo=timezone.utc)
    assert clock.advance(minutes=3) == datetime(2026, 1, 1, 0, 3, tzinfo=timezone.utc)


def test_fake_clock_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        FakeClock(datetime(2026, 1, 1))
