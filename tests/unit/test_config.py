"""Tests for loading the application settings."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from job_radar.config import Settings


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    # Real environment variables would override the test .env files.
    monkeypatch.delenv("BA_API_KEY", raising=False)
    monkeypatch.delenv("DUCKDB_PATH", raising=False)


def write_env_file(directory: Path, content: str) -> Path:
    env_file = directory / ".env"
    env_file.write_text(content, encoding="utf-8")
    return env_file


def test_settings_read_env_file(tmp_path: Path) -> None:
    env_file = write_env_file(
        tmp_path,
        "BA_API_KEY=test-key\nDUCKDB_PATH=data/test.duckdb\nSMTP_HOST=\n",
    )

    settings = Settings(_env_file=env_file)

    assert settings.ba_api_key == "test-key"
    assert settings.duckdb_path == Path("data/test.duckdb")


def test_settings_reject_empty_api_key(tmp_path: Path) -> None:
    env_file = write_env_file(tmp_path, "BA_API_KEY=\nDUCKDB_PATH=data/test.duckdb\n")

    with pytest.raises(ValidationError):
        Settings(_env_file=env_file)


def test_settings_require_duckdb_path(tmp_path: Path) -> None:
    env_file = write_env_file(tmp_path, "BA_API_KEY=test-key\n")

    with pytest.raises(ValidationError):
        Settings(_env_file=env_file)
