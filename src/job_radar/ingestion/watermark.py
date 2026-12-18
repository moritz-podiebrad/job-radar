"""Decide how far back an incremental ingestion run has to search."""

import math
from datetime import datetime, timedelta


def compute_lookback_days(
    last_run_at: datetime | None,
    now: datetime,
    min_days: int,
    initial_days: int,
) -> int:
    """Return how many days back the next search has to reach.

    The window covers the time since the last completed run plus one day, so
    no ads are missed after the PC was off. It never drops below ``min_days``,
    so ads that are still online show up in every run; that is cheap because
    known ads trigger no detail requests.

    Args:
        last_run_at: When the last completed run saw ads; None if no run has
            been recorded yet.
        now: Current time, timezone-aware.
        min_days: Smallest window, searched by every run.
        initial_days: Window of the very first run.

    Returns:
        Number of days for the source's "published since" filter.
    """
    if last_run_at is None:
        return initial_days
    # Partial days count as full days; +1 covers the day boundary.
    days_since_last_run = math.ceil((now - last_run_at) / timedelta(days=1))
    return max(min_days, days_since_last_run + 1)
