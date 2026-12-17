"""Smoke test: the job_radar package is installed and importable."""

import job_radar


def test_package_is_importable() -> None:
    assert job_radar.__name__ == "job_radar"
