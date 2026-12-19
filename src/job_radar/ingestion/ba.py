"""Fetch job ads from the Bundesagentur für Arbeit API."""

import base64
import time
from dataclasses import dataclass
from typing import Any

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from job_radar.ingestion.schemas import BaJobDetails, BaSearchResponse

BASE_URL = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service"
SEARCH_PATH = "/pc/v6/jobs"
# The details endpoint expects the reference number base64-encoded.
DETAILS_PATH = "/pc/v4/jobdetails/{encoded_reference_number}"
USER_AGENT = "job-radar/0.1 (private, non-commercial)"
TIMEOUT_SECONDS = 30.0
# "angebotsart" 1 means regular employment: no self-employment, training or internships.
OFFER_TYPE_EMPLOYMENT = 1

RETRY_ATTEMPTS = 4
# Waits 2, 4, 8 seconds between attempts.
RETRY_BACKOFF_SECONDS = 2
RETRY_MAX_WAIT_SECONDS = 30
# 403 is included because the BA sporadically rejects valid requests with it
# (see bundesAPI/jobsuche-api issue #60).
RETRYABLE_STATUS_CODES = {httpx.codes.FORBIDDEN, httpx.codes.TOO_MANY_REQUESTS}


class BaResponseError(Exception):
    """The BA API answered in an unexpected format."""


@dataclass(frozen=True)
class BaSearchResult:
    """All job ads of one search, plus the hit count the API reported."""

    jobs: list[dict[str, Any]]
    total: int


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


def search_jobs(
    client: httpx.Client,
    keyword: str,
    location: str | None,
    radius_km: int | None,
    published_since_days: int,
    page_size: int,
) -> BaSearchResult:
    """Fetch all result pages of one BA job search.

    Args:
        client: Client from ``create_client``.
        keyword: Search term, e.g. a job title.
        location: Place the search radius is measured from; None searches all
            of Germany.
        radius_km: Search radius around ``location``; None without a location.
        published_since_days: Only ads published within this many days.
        page_size: Results per request.

    Returns:
        All job ads found, each unchanged as returned by the API, and the hit
        count the API reported. Fewer ads than hits mean the list was cut off.

    Raises:
        BaResponseError: If the API reports hits but sends no job list, which
            points to a renamed field.
        httpx.HTTPError: If a request still fails after all retries.
        pydantic.ValidationError: If fields the pipeline relies on are missing.
    """
    query = {
        "was": keyword,
        "angebotsart": OFFER_TYPE_EMPLOYMENT,
        "veroeffentlichtseit": published_since_days,
        "size": page_size,
    }
    # Without "wo" and "umkreis" the BA searches all of Germany.
    if location is not None:
        query["wo"] = location
        query["umkreis"] = radius_km
    jobs: list[dict[str, Any]] = []
    page = 1
    while True:
        raw = _get_json(client, SEARCH_PATH, params={**query, "page": page})
        response = BaSearchResponse.model_validate(raw)
        if page == 1 and response.total > 0 and not response.jobs:
            raise BaResponseError(
                f"API reports {response.total} hits but sent no 'ergebnisliste'"
            )
        jobs.extend(raw.get("ergebnisliste", []))
        # An empty page also ends the loop, in case the API caps the page depth.
        if not response.jobs or page * page_size >= response.total:
            return BaSearchResult(jobs=jobs, total=response.total)
        page += 1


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
