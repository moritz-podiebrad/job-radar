"""Tests for the Dagster definitions."""

import dagster as dg

from job_radar.definitions import defs


def test_definitions_load() -> None:
    # Catches wiring mistakes (missing resource, bad asset signature) without a run.
    dg.Definitions.validate_loadable(defs)


def test_raw_ba_jobs_asset_is_defined() -> None:
    asset_keys = defs.resolve_asset_graph().get_all_asset_keys()

    assert dg.AssetKey("raw_ba_jobs") in asset_keys
