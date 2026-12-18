"""Tests for the BA API response schemas."""

import json
from datetime import datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from job_radar.ingestion.schemas import BaJobDetails, BaSearchResponse

FIXTURES = Path(__file__).parent.parent / "fixtures"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_search_response_parses_fixture() -> None:
    response = BaSearchResponse.model_validate(load_fixture("ba_search.json"))

    assert response.total == 2
    assert [job.reference_number for job in response.jobs] == [
        "10000-1000000001-S",
        "10000-1000000002-S",
    ]


def test_search_response_without_results_has_no_jobs() -> None:
    # Real API answer for zero hits and for pages past the end.
    response = BaSearchResponse.model_validate(
        {"maxErgebnisse": 0, "page": 1, "size": 5}
    )

    assert response.jobs == []


def test_job_without_reference_number_is_rejected() -> None:
    data = load_fixture("ba_search.json")
    del data["ergebnisliste"][0]["referenznummer"]

    with pytest.raises(ValidationError):
        BaSearchResponse.model_validate(data)


def test_details_parse_fixture() -> None:
    details = BaJobDetails.model_validate(load_fixture("ba_details.json"))

    assert details.reference_number == "10000-1000000001-S"
    assert details.changed_at == datetime(2026, 12, 15, 11, 20, 9, 944000)
    assert "Datenpipelines" in details.description
