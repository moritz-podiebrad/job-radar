"""Fetch job ads from the Bundesagentur für Arbeit API."""

import base64
import time
from typing import Any

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from job_radar.ingestion.schemas import BaJobDetails

BASE_URL = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service"
# The details endpoint expects the reference number base64-encoded.
DETAILS_PATH = "/pc/v4/jobdetails/{encoded_reference_number}"
USER_AGENT = "job-radar/0.1 (private, non-commercial)"
TIMEOUT_SECONDS = 30.0

RETRY_ATTEMPTS = 4
# Waits 2, 4, 8 seconds between attempts.
RETRY_BACKOFF_SECONDS = 2
RETRY_MAX_WAIT_SECONDS = 30
# 403 is included because the BA sporadically rejects valid requests with it
# (see bundesAPI/jobsuche-api issue #60).
RETRYABLE_STATUS_CODES = {httpx.codes.FORBIDDEN, httpx.codes.TOO_MANY_REQUESTS}


def create_client(api_key: str, request_delay_seconds: float) -> httpx.Client:
    """Create an HTTP client preconfigured for the BA job search API.

    Args:
        api_key: Value for the ``X-API-Key`` header.
        request_delay_seconds: Pause before every request, to keep the load
            on the BA low.

    Returns:
        Client with base URL, headers, timeout and request delay set. Use it
        in a ``with`` block so the connection is closed afterwards.
    """

    def wait_before_request(request: httpx.Request) -> None:
        time.sleep(request_delay_seconds)

    return httpx.Client(
        base_url=BASE_URL,
        headers={"X-API-Key": api_key, "User-Agent": USER_AGENT},
        timeout=TIMEOUT_SECONDS,
        event_hooks={"request": [wait_before_request]},
    )


def fetch_job_details(client: httpx.Client, reference_number: str) -> dict[str, Any]:
    """Fetch one full job ad, including its description.

    Args:
        client: Client from ``create_client``.
        reference_number: BA reference number from the search results.

    Returns:
        The API response, unchanged.

    Raises:
        httpx.HTTPError: If the request still fails after all retries.
        pydantic.ValidationError: If fields the pipeline relies on are missing.
    """
    encoded = base64.b64encode(reference_number.encode()).decode()
    raw = _get_json(client, DETAILS_PATH.format(encoded_reference_number=encoded))
    BaJobDetails.model_validate(raw)
    return raw


def _is_transient(error: BaseException) -> bool:
    """Tell whether a failed request is worth retrying."""
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        return status in RETRYABLE_STATUS_CODES or httpx.codes.is_server_error(status)
    return isinstance(error, httpx.TransportError)


@retry(
    retry=retry_if_exception(_is_transient),
    stop=stop_after_attempt(RETRY_ATTEMPTS),
    wait=wait_exponential(multiplier=RETRY_BACKOFF_SECONDS, max=RETRY_MAX_WAIT_SECONDS),
    reraise=True,
)
def _get_json(
    client: httpx.Client, path: str, params: dict[str, str | int] | None = None
) -> dict[str, Any]:
    """Send a GET request and return the decoded JSON body, with retries."""
    response = client.get(path, params=params)
    response.raise_for_status()
    return response.json()
