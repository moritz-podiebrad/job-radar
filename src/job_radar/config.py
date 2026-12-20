"""Application settings loaded from environment variables and .env."""

from pathlib import Path
from typing import Any, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Relative to the working directory: run job-radar from the project root.
SEARCH_CONFIG_PATH = Path("config/search.yaml")
PARAMS_PATH = Path("config/params.yaml")
PROFILE_PATH = Path("profiles/profile.yaml")


class Settings(BaseSettings):
    """Credentials and machine-specific values, read from ``.env``.

    Field names match the variable names case-insensitively, e.g.
    ``ba_api_key`` reads ``BA_API_KEY``. Environment variables take
    precedence over the file.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        # .env also holds values for later milestones, e.g. Adzuna and SMTP.
        extra="ignore",
    )

    # min_length rejects an empty "BA_API_KEY=" line copied from .env.example.
    ba_api_key: str = Field(min_length=1)
    duckdb_path: Path


class SearchConfig(BaseModel):
    """Personal search settings from ``config/search.yaml``."""

    # Hand-written file: reject unknown keys so typos do not go unnoticed.
    model_config = ConfigDict(extra="forbid")

    sources: list[Literal["ba", "adzuna"]] = Field(min_length=1)
    keywords: list[str] = Field(min_length=1)
    # Leave out both to search all of Germany.
    location: str | None = Field(default=None, min_length=1)
    radius_km: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _check_location_and_radius_together(self) -> Self:
        # A radius needs a centre, and a place alone has no defined radius.
        if (self.location is None) != (self.radius_km is None):
            raise ValueError("set location and radius_km together, or neither")
        return self


class BaIngestionParams(BaseModel):
    """Request settings for the BA API."""

    model_config = ConfigDict(extra="forbid")

    page_size: int = Field(gt=0)
    request_delay_seconds: float = Field(ge=0)
    min_lookback_days: int = Field(gt=0)
    initial_lookback_days: int = Field(gt=0)


class IngestionParams(BaseModel):
    """Request settings per data source."""

    model_config = ConfigDict(extra="forbid")

    ba: BaIngestionParams


class Params(BaseModel):
    """Tuning parameters from ``config/params.yaml``."""

    # Sections of later milestones (retrieval, digest) are added when first used.
    model_config = ConfigDict(extra="ignore")

    ingestion: IngestionParams


class Area(BaseModel):
    """A named group of keywords; the digest lists the best ads per area."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    keywords: list[str] = Field(min_length=1)


class ProfileFilters(BaseModel):
    """Hard filters on structured fields; a missing value never excludes an ad."""

    model_config = ConfigDict(extra="forbid")

    exclude_temp_agency: bool = False
    # Country names as the BA spells them, e.g. DEUTSCHLAND; empty keeps all.
    countries: list[str] = Field(default_factory=list)


class Profile(BaseModel):
    """Personal search profile from ``profiles/profile.yaml``."""

    # Hand-written file: reject unknown keys so typos do not go unnoticed.
    model_config = ConfigDict(extra="forbid")

    areas: list[Area] = Field(min_length=1)
    filters: ProfileFilters = Field(default_factory=ProfileFilters)


def load_search_config(path: Path = SEARCH_CONFIG_PATH) -> SearchConfig:
    """Load and validate the personal search settings.

    Args:
        path: YAML file to read.

    Returns:
        The validated search settings.

    Raises:
        FileNotFoundError: If the file is missing; copy
            ``config/search.example.yaml`` to create it.
        pydantic.ValidationError: If a value is invalid or a key is unknown.
    """
    return SearchConfig.model_validate(_read_yaml(path))


def load_params(path: Path = PARAMS_PATH) -> Params:
    """Load and validate the tuning parameters.

    Args:
        path: YAML file to read.

    Returns:
        The validated parameters.

    Raises:
        pydantic.ValidationError: If a value is invalid.
    """
    return Params.model_validate(_read_yaml(path))


def load_profile(path: Path = PROFILE_PATH) -> Profile:
    """Load and validate the personal search profile.

    Args:
        path: YAML file to read.

    Returns:
        The validated profile.

    Raises:
        FileNotFoundError: If the file is missing; copy
            ``profiles/example.yaml`` to create it.
        pydantic.ValidationError: If a value is invalid or a key is unknown.
    """
    return Profile.model_validate(_read_yaml(path))


def _read_yaml(path: Path) -> dict[str, Any]:
    """Parse a YAML file into plain Python data (dicts, lists, strings, numbers)."""
    with path.open(encoding="utf-8") as file:
        return yaml.safe_load(file)
