"""Decide how far back an incremental ingestion run has to search."""

import math
from datetime import datetime, timedelta


def compute_lookback_days(
    last_ingested_at: datetime | None,
    now: datetime,
    min_days: int,
    initial_days: int,
) -> int:
    """Return how many days back the next search has to reach.

    The window covers the time since the last stored run plus one day, so no
    ads are missed after the PC was off. It never drops below ``min_days``:
    that overlap catches ads the source lists late, and it is cheap because
    known ads trigger no detail requests.

    Args:
        last_ingested_at: When the last run stored data; None if nothing is
            stored yet.
        now: Current time, timezone-aware.
        min_days: Smallest window, which is also the overlap.
        initial_days: Window of the very first run.

    Returns:
        Number of days for the source's "published since" filter.
    """
    if last_ingested_at is None:
        return initial_days
    # Partial days count as full days; +1 covers the day boundary.
    days_since_last_run = math.ceil((now - last_ingested_at) / timedelta(days=1))
    return max(min_days, days_since_last_run + 1)
