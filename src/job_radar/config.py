"""Application settings loaded from environment variables and .env."""

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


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
