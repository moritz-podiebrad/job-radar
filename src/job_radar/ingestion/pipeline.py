"""Ingest BA job ads incrementally into the Bronze layer."""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import duckdb
import httpx
from pydantic import ValidationError

from job_radar.config import BaIngestionParams, SearchConfig
from job_radar.ingestion import ba, bronze
from job_radar.ingestion.schemas import BaJobSummary
from job_radar.ingestion.watermark import compute_lookback_days


class BaIngestionError(Exception):
    """Every detail request of a run failed, which points to an API change."""


@dataclass(frozen=True)
class BaIngestionResult:
    """Summary of one ingestion run."""

    lookback_days: int
    jobs_found: int
    new_versions: int
    skipped_reference_numbers: list[str]
    incomplete_keywords: list[str]


def ingest_ba_jobs(
    connection: duckdb.DuckDBPyConnection,
    client: httpx.Client,
    search: SearchConfig,
    params: BaIngestionParams,
    now: datetime,
    logger: logging.Logger,
) -> BaIngestionResult:
    """Fetch new and changed BA job ads and record which ads the run found.

    New and changed versions go to ``raw_ba_jobs``; every ad found, changed or
    not, gets a row in ``raw_ba_sightings``. Ads whose details cannot be
    fetched are skipped and logged, so one broken ad does not stop the run.

    Args:
        connection: Open DuckDB connection.
        client: Client from ``ba.create_client``.
        search: Personal search settings.
        params: Request settings for the BA API.
        now: Current time, timezone-aware; stored as ``ingested_at`` and
            ``seen_at``.
        logger: Receives one warning per skipped ad and per incomplete search.

    Returns:
        Counts for this run, shown as metadata in Dagster.

    Raises:
        BaIngestionError: If every detail request failed.
    """
    bronze.create_raw_ba_jobs_table(connection)
    bronze.create_raw_ba_sightings_table(connection)
    lookback_days = compute_lookback_days(
        bronze.load_last_seen_at(connection),
        now,
        params.min_lookback_days,
        params.initial_lookback_days,
    )
    found, incomplete_keywords = _search_all_keywords(
        client, search, lookback_days, params.page_size, logger
    )
    known = bronze.load_known_versions(connection)
    new = [
        (summary, item)
        for summary, item in found
        if (summary.reference_number, summary.changed_at) not in known
    ]
    jobs, skipped = _fetch_details(client, new, logger)
    if new and not jobs:
        raise BaIngestionError(f"All {len(new)} detail requests failed")
    bronze.insert_raw_ba_jobs(connection, jobs, ingested_at=now)
    # Written last: the watermark reads sightings, so only completed runs count.
    bronze.insert_sightings(
        connection, [summary.reference_number for summary, _ in found], seen_at=now
    )
    return BaIngestionResult(
        lookback_days=lookback_days,
        jobs_found=len(found),
        new_versions=len(jobs),
        skipped_reference_numbers=skipped,
        incomplete_keywords=incomplete_keywords,
    )


def _search_all_keywords(
    client: httpx.Client,
    search: SearchConfig,
    lookback_days: int,
    page_size: int,
    logger: logging.Logger,
) -> tuple[list[tuple[BaJobSummary, dict[str, Any]]], list[str]]:
    """Run one search per keyword; an ad found by several keywords counts once.

    Also returns the keywords whose search delivered fewer ads than the API
    reported: the missing ads would otherwise count as inactive.
    """
    found: dict[str, tuple[BaJobSummary, dict[str, Any]]] = {}
    incomplete = []
    for keyword in search.keywords:
        result = ba.search_jobs(
            client,
            keyword=keyword,
            location=search.location,
            radius_km=search.radius_km,
            published_since_days=lookback_days,
            page_size=page_size,
        )
        if len(result.jobs) < result.total:
            logger.warning(
                "Search for %r returned %d of %d ads",
                keyword,
                len(result.jobs),
                result.total,
            )
            incomplete.append(keyword)
        for item in result.jobs:
            summary = BaJobSummary.model_validate(item)
            found.setdefault(summary.reference_number, (summary, item))
    return list(found.values()), incomplete


def _fetch_details(
    client: httpx.Client,
    new: list[tuple[BaJobSummary, dict[str, Any]]],
    logger: logging.Logger,
) -> tuple[list[bronze.RawBaJob], list[str]]:
    """Fetch details for each new ad; return stored jobs and skipped numbers."""
    jobs = []
    skipped = []
    for summary, item in new:
        try:
            details = ba.fetch_job_details(client, summary.reference_number)
        except (httpx.HTTPError, ValidationError) as error:
            logger.warning("Skipped %s: %s", summary.reference_number, error)
            skipped.append(summary.reference_number)
            continue
        jobs.append(
            bronze.RawBaJob(
                source_id=summary.reference_number,
                changed_at=summary.changed_at,
                search_payload=item,
                details_payload=details,
            )
        )
    return jobs, skipped
