"""Tests for the BA API client."""

import json
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError
from tenacity import wait_none

from job_radar.ingestion import ba

FIXTURES = Path(__file__).parent.parent / "fixtures"
REFERENCE_NUMBER = "10000-1000000001-S"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def make_client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
    """Client that answers every request with ``handler`` instead of the network."""
    return httpx.Client(base_url=ba.BASE_URL, transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def no_retry_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    # Keep the tests fast: retry immediately instead of waiting 2, 4, 8 seconds.
    monkeypatch.setattr(ba._get_json.retry, "wait", wait_none())


def test_create_client_sets_key_and_user_agent() -> None:
    with ba.create_client(api_key="test-key", request_delay_seconds=0) as client:
        assert client.headers["X-API-Key"] == "test-key"
        assert client.headers["User-Agent"] == ba.USER_AGENT


def test_fetch_job_details_uses_base64_reference_number() -> None:
    requested_paths = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_paths.append(request.url.path)
        return httpx.Response(200, json=load_fixture("ba_details.json"))

    with make_client(handler) as client:
        details = ba.fetch_job_details(client, REFERENCE_NUMBER)

    assert requested_paths == [
        "/jobboerse/jobsuche-service/pc/v4/jobdetails/MTAwMDAtMTAwMDAwMDAwMS1T"
    ]
    assert details == load_fixture("ba_details.json")


def test_fetch_job_details_rejects_incomplete_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"referenznummer": REFERENCE_NUMBER})

    with make_client(handler) as client, pytest.raises(ValidationError):
        ba.fetch_job_details(client, REFERENCE_NUMBER)


@pytest.mark.parametrize("status", [403, 429, 503])
def test_transient_status_is_retried(status: int) -> None:
    responses = [
        httpx.Response(status),
        httpx.Response(200, json=load_fixture("ba_details.json")),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return responses.pop(0)

    with make_client(handler) as client:
        details = ba.fetch_job_details(client, REFERENCE_NUMBER)

    assert details["referenznummer"] == REFERENCE_NUMBER
    assert responses == []


def test_connection_error_is_retried() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            raise httpx.ConnectError("connection refused", request=request)
        return httpx.Response(200, json=load_fixture("ba_details.json"))

    with make_client(handler) as client:
        ba.fetch_job_details(client, REFERENCE_NUMBER)

    assert len(calls) == 2


def test_permanent_error_is_not_retried() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(404)

    with make_client(handler) as client, pytest.raises(httpx.HTTPStatusError):
        ba.fetch_job_details(client, REFERENCE_NUMBER)

    assert len(calls) == 1


def test_gives_up_after_max_attempts() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(503)

    with make_client(handler) as client, pytest.raises(httpx.HTTPStatusError):
        ba.fetch_job_details(client, REFERENCE_NUMBER)

    assert len(calls) == ba.RETRY_ATTEMPTS
