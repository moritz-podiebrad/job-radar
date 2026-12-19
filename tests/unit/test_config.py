"""Tests for loading the application settings."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from job_radar.config import Settings, load_params, load_search_config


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


CONFIG_DIR = Path(__file__).parents[2] / "config"


def test_search_example_is_valid() -> None:
    # The public template must always load, otherwise new users start broken.
    search = load_search_config(CONFIG_DIR / "search.example.yaml")

    assert search.sources == ["ba", "adzuna"]
    assert search.location is None


def test_params_file_is_valid() -> None:
    params = load_params(CONFIG_DIR / "params.yaml")

    assert params.ingestion.ba.page_size == 100


def test_search_config_rejects_unknown_key(tmp_path: Path) -> None:
    # Typo: "radius" instead of "radius_km".
    path = tmp_path / "search.yaml"
    path.write_text(
        "sources: [ba]\nkeywords: [Data Engineer]\nlocation: Beispielstadt\n"
        "radius: 50\n",
        encoding="utf-8",
    )

    with pytest.raises(ValidationError):
        load_search_config(path)


def test_search_config_rejects_unknown_source(tmp_path: Path) -> None:
    path = tmp_path / "search.yaml"
    path.write_text(
        "sources: [stepstone]\nkeywords: [Data Engineer]\nlocation: Beispielstadt\n"
        "radius_km: 50\n",
        encoding="utf-8",
    )

    with pytest.raises(ValidationError):
        load_search_config(path)


def test_search_config_requires_location_and_radius_together(tmp_path: Path) -> None:
    path = tmp_path / "search.yaml"
    path.write_text(
        "sources: [ba]\nkeywords: [Data Engineer]\nlocation: Beispielstadt\n",
        encoding="utf-8",
    )

    with pytest.raises(ValidationError):
        load_search_config(path)
