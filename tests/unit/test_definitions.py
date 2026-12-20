"""Tests for the Dagster definitions."""

import dagster as dg

from job_radar.definitions import defs


def test_definitions_load() -> None:
    # Catches wiring mistakes (missing resource, bad asset signature) without a run.
    dg.Definitions.validate_loadable(defs)


def test_raw_ba_jobs_asset_is_defined() -> None:
    asset_keys = defs.resolve_asset_graph().get_all_asset_keys()

    assert dg.AssetKey("raw_ba_jobs") in asset_keys


def test_dbt_sources_depend_on_the_ingestion_assets() -> None:
    # Without the asset_key mapping in sources.yml, dbt would point to unknown assets.
    graph = defs.resolve_asset_graph()

    assert graph.get(dg.AssetKey("stg_ba_jobs")).parent_keys == {
        dg.AssetKey("raw_ba_jobs")
    }
    assert graph.get(dg.AssetKey("stg_ba_sightings")).parent_keys == {
        dg.AssetKey("raw_ba_sightings")
    }


def test_job_matches_follow_the_corpus() -> None:
    graph = defs.resolve_asset_graph()

    assert graph.get(dg.AssetKey("job_matches")).parent_keys == {
        dg.AssetKey("mart_job_corpus")
    }
