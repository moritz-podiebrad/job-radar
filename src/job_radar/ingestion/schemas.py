"""Pydantic models describing the expected API responses.

Only fields the Python code relies on are declared. Raw responses are stored
unchanged in Bronze, so all other fields pass through without validation here.
"""

from datetime import datetime

from pydantic import BaseModel, Field


class BaJobSummary(BaseModel):
    """One job ad in a BA search response."""

    reference_number: str = Field(alias="referenznummer", min_length=1)
    changed_at: datetime = Field(alias="aenderungsdatum")


class BaSearchResponse(BaseModel):
    """One page of BA search results."""

    total: int = Field(alias="maxErgebnisse", ge=0)
    # The API omits this key when a page has no results.
    jobs: list[BaJobSummary] = Field(alias="ergebnisliste", default_factory=list)


class BaJobDetails(BaseModel):
    """Full BA job ad from the details endpoint."""

    reference_number: str = Field(alias="referenznummer", min_length=1)
    changed_at: datetime = Field(alias="aenderungsdatum")
    description: str = Field(alias="stellenangebotsBeschreibung")
