"""Tests for storing raw job ads in DuckDB."""

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pytest

from job_radar.ingestion.bronze import (
    RawBaJob,
    create_raw_ba_jobs_table,
    insert_raw_ba_jobs,
    load_known_versions,
    load_last_ingested_at,
)

FIXTURES = Path(__file__).parent.parent / "fixtures"
REFERENCE_NUMBER = "10000-1000000001-S"
CHANGED_AT = datetime(2026, 12, 15, 11, 20, 9, 944000)
INGESTED_AT = datetime(2026, 12, 18, 6, 0, tzinfo=UTC)


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def make_job(changed_at: datetime = CHANGED_AT) -> RawBaJob:
    return RawBaJob(
        source_id=REFERENCE_NUMBER,
        changed_at=changed_at,
        search_payload=load_fixture("ba_search.json")["ergebnisliste"][0],
        details_payload=load_fixture("ba_details.json"),
    )


@pytest.fixture
def connection() -> Iterator[duckdb.DuckDBPyConnection]:
    # In-memory database: fast, isolated, gone after the test.
    connection = duckdb.connect()
    create_raw_ba_jobs_table(connection)
    yield connection
    connection.close()


def count_rows(connection: duckdb.DuckDBPyConnection) -> int:
    return connection.execute("SELECT count(*) FROM raw_ba_jobs").fetchone()[0]


def test_create_table_twice_is_harmless(connection: duckdb.DuckDBPyConnection) -> None:
    create_raw_ba_jobs_table(connection)

    assert count_rows(connection) == 0


def test_insert_stores_payloads_unchanged(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    job = make_job()

    insert_raw_ba_jobs(connection, [job], INGESTED_AT)

    row = connection.execute(
        "SELECT search_payload, details_payload, ingested_at FROM raw_ba_jobs"
    ).fetchone()
    assert json.loads(row[0]) == job.search_payload
    assert json.loads(row[1]) == job.details_payload
    assert row[2] == INGESTED_AT


def test_inserting_same_version_twice_keeps_one_row(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    insert_raw_ba_jobs(connection, [make_job()], INGESTED_AT)
    insert_raw_ba_jobs(connection, [make_job()], INGESTED_AT)

    assert count_rows(connection) == 1


def test_changed_version_adds_row(connection: duckdb.DuckDBPyConnection) -> None:
    insert_raw_ba_jobs(connection, [make_job()], INGESTED_AT)
    insert_raw_ba_jobs(connection, [make_job(datetime(2026, 12, 17))], INGESTED_AT)

    assert count_rows(connection) == 2


def test_known_versions_match_inserted_rows(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    insert_raw_ba_jobs(connection, [make_job()], INGESTED_AT)

    assert load_known_versions(connection) == {(REFERENCE_NUMBER, CHANGED_AT)}


def test_insert_without_jobs_does_nothing(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    insert_raw_ba_jobs(connection, [], INGESTED_AT)

    assert count_rows(connection) == 0


def test_last_ingested_at_is_none_without_rows(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    assert load_last_ingested_at(connection) is None


def test_last_ingested_at_returns_latest_run(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    later_run = datetime(2026, 12, 19, 6, 0, tzinfo=UTC)
    insert_raw_ba_jobs(connection, [make_job()], INGESTED_AT)
    insert_raw_ba_jobs(connection, [make_job(datetime(2026, 12, 18))], later_run)

    assert load_last_ingested_at(connection) == later_run
