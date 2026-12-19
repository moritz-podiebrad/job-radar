"""Tests for the incremental BA ingestion run."""

import base64
import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
import httpx
import pytest
from tenacity import wait_none

from job_radar.config import BaIngestionParams, SearchConfig
from job_radar.ingestion import ba
from job_radar.ingestion.pipeline import (
    BaIngestionError,
    BaIngestionResult,
    ingest_ba_jobs,
)

FIXTURES = Path(__file__).parent.parent / "fixtures"
NOW = datetime(2026, 12, 18, 6, 0, tzinfo=UTC)
LOGGER = logging.getLogger("test_pipeline")
PARAMS = BaIngestionParams(
    page_size=100,
    request_delay_seconds=0,
    min_lookback_days=7,
    initial_lookback_days=30,
)
SEARCH = SearchConfig(
    sources=["ba"],
    keywords=["Data Engineer", "Data Scientist"],
    location="Beispielstadt",
    radius_km=50,
)
# "A-1" is found by both keywords: it must be fetched and stored only once.
HITS_PER_KEYWORD = {"Data Engineer": ["A-1", "A-2"], "Data Scientist": ["A-1"]}


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakeBaApi:
    """Answers search and details requests like the BA API, without network."""

    def __init__(
        self, failing: frozenset[str] = frozenset(), hidden_hits: int = 0
    ) -> None:
        self.failing = failing
        self.detail_requests: list[str] = []
        # Hits the API reports but never sends, as if it cut the list short.
        self.hidden_hits = hidden_hits

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(ba.SEARCH_PATH):
            return httpx.Response(200, json=self.search_page(request.url.params["was"]))
        reference_number = base64.b64decode(request.url.path.split("/")[-1]).decode()
        self.detail_requests.append(reference_number)
        if reference_number in self.failing:
            return httpx.Response(404)
        details = load_fixture("ba_details.json")
        return httpx.Response(200, json={**details, "referenznummer": reference_number})

    def search_page(self, keyword: str) -> dict:
        template = load_fixture("ba_search.json")["ergebnisliste"][0]
        numbers = HITS_PER_KEYWORD[keyword]
        return {
            "maxErgebnisse": len(numbers) + self.hidden_hits,
            "page": 1,
            "size": PARAMS.page_size,
            "ergebnisliste": [{**template, "referenznummer": n} for n in numbers],
        }


@pytest.fixture(autouse=True)
def no_retry_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ba._get_json.retry, "wait", wait_none())


@pytest.fixture
def connection() -> Iterator[duckdb.DuckDBPyConnection]:
    connection = duckdb.connect()
    yield connection
    connection.close()


def run(
    connection: duckdb.DuckDBPyConnection, api: FakeBaApi, now: datetime = NOW
) -> BaIngestionResult:
    transport = httpx.MockTransport(api.handle)
    with httpx.Client(base_url=ba.BASE_URL, transport=transport) as client:
        return ingest_ba_jobs(connection, client, SEARCH, PARAMS, now, LOGGER)


def stored_reference_numbers(connection: duckdb.DuckDBPyConnection) -> list[str]:
    rows = connection.execute(
        "SELECT source_id FROM raw_ba_jobs ORDER BY source_id"
    ).fetchall()
    return [row[0] for row in rows]


def sightings(connection: duckdb.DuckDBPyConnection) -> list[tuple[str, datetime]]:
    return connection.execute(
        "SELECT source_id, seen_at FROM raw_ba_sightings ORDER BY seen_at, source_id"
    ).fetchall()


def test_first_run_stores_each_found_job_once(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    api = FakeBaApi()

    result = run(connection, api)

    assert result.lookback_days == PARAMS.initial_lookback_days
    assert result.jobs_found == 2
    assert result.new_versions == 2
    assert result.incomplete_keywords == []
    assert sorted(api.detail_requests) == ["A-1", "A-2"]
    assert stored_reference_numbers(connection) == ["A-1", "A-2"]


def test_next_run_skips_known_versions(connection: duckdb.DuckDBPyConnection) -> None:
    run(connection, FakeBaApi())
    api = FakeBaApi()

    result = run(connection, api, now=NOW + timedelta(days=1))

    assert result.lookback_days == PARAMS.min_lookback_days
    assert result.new_versions == 0
    assert api.detail_requests == []
    assert stored_reference_numbers(connection) == ["A-1", "A-2"]


def test_every_run_records_all_found_jobs(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    next_day = NOW + timedelta(days=1)
    run(connection, FakeBaApi())
    run(connection, FakeBaApi(), now=next_day)

    # Unchanged jobs are seen again, although the second run stores no version.
    assert sightings(connection) == [
        ("A-1", NOW),
        ("A-2", NOW),
        ("A-1", next_day),
        ("A-2", next_day),
    ]


def test_window_counts_from_last_run_without_new_jobs(
    connection: duckdb.DuckDBPyConnection,
) -> None:
    run(connection, FakeBaApi())
    run(connection, FakeBaApi(), now=NOW + timedelta(days=10))

    result = run(connection, FakeBaApi(), now=NOW + timedelta(days=20))

    # 10 days since the second run, plus one day; not 20 since the first run.
    assert result.lookback_days == 11


def test_failed_details_are_skipped_and_logged(
    connection: duckdb.DuckDBPyConnection, caplog: pytest.LogCaptureFixture
) -> None:
    api = FakeBaApi(failing=frozenset({"A-2"}))

    with caplog.at_level(logging.WARNING):
        result = run(connection, api)

    assert result.new_versions == 1
    assert result.skipped_reference_numbers == ["A-2"]
    assert "Skipped A-2" in caplog.text
    assert stored_reference_numbers(connection) == ["A-1"]


def test_incomplete_search_is_logged_and_reported(
    connection: duckdb.DuckDBPyConnection, caplog: pytest.LogCaptureFixture
) -> None:
    api = FakeBaApi(hidden_hits=1)

    with caplog.at_level(logging.WARNING):
        result = run(connection, api)

    assert result.incomplete_keywords == ["Data Engineer", "Data Scientist"]
    assert "'Data Engineer' returned 2 of 3 ads" in caplog.text
    # Only a warning: the run still stores and records what it found.
    assert stored_reference_numbers(connection) == ["A-1", "A-2"]


def test_run_fails_if_all_details_fail(connection: duckdb.DuckDBPyConnection) -> None:
    api = FakeBaApi(failing=frozenset({"A-1", "A-2"}))

    with pytest.raises(BaIngestionError):
        run(connection, api)

    assert stored_reference_numbers(connection) == []
    # A failed run leaves no sightings, so the next window still covers it.
    assert sightings(connection) == []
