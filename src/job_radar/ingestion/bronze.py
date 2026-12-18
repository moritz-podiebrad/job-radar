"""Store raw API responses unchanged in the Bronze layer of DuckDB."""

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import duckdb


@dataclass(frozen=True)
class RawBaJob:
    """One version of a BA job ad, as fetched from the API."""

    source_id: str
    changed_at: datetime
    search_payload: dict[str, Any]
    details_payload: dict[str, Any]


def create_raw_ba_jobs_table(connection: duckdb.DuckDBPyConnection) -> None:
    """Create the Bronze table for BA job ads if it does not exist yet.

    Args:
        connection: Open DuckDB connection.
    """
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS raw_ba_jobs (
            source_id VARCHAR NOT NULL,
            changed_at TIMESTAMP NOT NULL,
            ingested_at TIMESTAMPTZ NOT NULL,
            search_payload JSON NOT NULL,
            details_payload JSON NOT NULL,
            -- One row per version: a changed ad gets a new row, old rows stay.
            PRIMARY KEY (source_id, changed_at)
        )
        """
    )


def create_raw_ba_sightings_table(connection: duckdb.DuckDBPyConnection) -> None:
    """Create the Bronze table that logs which ads each run found.

    Args:
        connection: Open DuckDB connection.
    """
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS raw_ba_sightings (
            source_id VARCHAR NOT NULL,
            seen_at TIMESTAMPTZ NOT NULL,
            -- One row per ad and run, also for ads that did not change.
            PRIMARY KEY (source_id, seen_at)
        )
        """
    )


def load_known_versions(
    connection: duckdb.DuckDBPyConnection,
) -> set[tuple[str, datetime]]:
    """Return the job versions already stored.

    Args:
        connection: Open DuckDB connection.

    Returns:
        Pairs of reference number and change time.
    """
    rows = connection.execute(
        "SELECT source_id, changed_at FROM raw_ba_jobs"
    ).fetchall()
    return set(rows)


def load_last_seen_at(connection: duckdb.DuckDBPyConnection) -> datetime | None:
    """Return when the last completed run saw ads.

    Args:
        connection: Open DuckDB connection.

    Returns:
        The latest ``seen_at``, or None if no run has been recorded yet.
    """
    return connection.execute("SELECT max(seen_at) FROM raw_ba_sightings").fetchone()[0]


def insert_raw_ba_jobs(
    connection: duckdb.DuckDBPyConnection,
    jobs: list[RawBaJob],
    ingested_at: datetime,
) -> None:
    """Insert job versions; versions already stored are skipped.

    Args:
        connection: Open DuckDB connection.
        jobs: Job versions to store.
        ingested_at: Time of the current run, shared by all its rows.
    """
    # DuckDB rejects executemany with an empty list, e.g. on days without new ads.
    if not jobs:
        return
    connection.executemany(
        "INSERT OR IGNORE INTO raw_ba_jobs VALUES (?, ?, ?, ?, ?)",
        [
            (
                job.source_id,
                job.changed_at,
                ingested_at,
                json.dumps(job.search_payload, ensure_ascii=False),
                json.dumps(job.details_payload, ensure_ascii=False),
            )
            for job in jobs
        ],
    )


def insert_sightings(
    connection: duckdb.DuckDBPyConnection,
    source_ids: list[str],
    seen_at: datetime,
) -> None:
    """Record that a run found these ads.

    Args:
        connection: Open DuckDB connection.
        source_ids: Reference numbers of all ads the run found.
        seen_at: Time of the current run, shared by all its rows.
    """
    # Same guard as in insert_raw_ba_jobs: executemany rejects an empty list.
    if not source_ids:
        return
    connection.executemany(
        "INSERT OR IGNORE INTO raw_ba_sightings VALUES (?, ?)",
        [(source_id, seen_at) for source_id in source_ids],
    )
