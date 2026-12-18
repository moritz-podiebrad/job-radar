"""Tests for the incremental search window."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from job_radar.ingestion.watermark import compute_lookback_days

NOW = datetime(2026, 12, 18, 6, 0, tzinfo=UTC)
MIN_DAYS = 7
INITIAL_DAYS = 30


def lookback(last_ingested_at: datetime | None) -> int:
    return compute_lookback_days(last_ingested_at, NOW, MIN_DAYS, INITIAL_DAYS)


def test_first_run_uses_initial_window() -> None:
    assert lookback(None) == INITIAL_DAYS


@pytest.mark.parametrize(
    ("gap", "expected"),
    [
        (timedelta(days=1), MIN_DAYS),  # daily run: minimum window
        (timedelta(days=3), MIN_DAYS),  # weekend off: still the minimum
        (timedelta(days=14), 15),  # two weeks off: gap plus one day
        (timedelta(days=14, hours=12), 16),  # partial day counts as full day
    ],
)
def test_window_covers_gap_since_last_run(gap: timedelta, expected: int) -> None:
    assert lookback(NOW - gap) == expected


def test_time_zones_of_stored_and_current_time_may_differ() -> None:
    # DuckDB returns TIMESTAMPTZ values in local time, "now" is in UTC.
    last_run = (NOW - timedelta(days=14)).astimezone(ZoneInfo("Europe/Berlin"))

    assert lookback(last_run) == 15
