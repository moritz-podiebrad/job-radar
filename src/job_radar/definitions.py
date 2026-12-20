"""Dagster entry point: assets, schedules and resources."""

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import dagster as dg
from dagster_dbt import DbtCliResource, dbt_assets
from dagster_duckdb import DuckDBResource

from job_radar.config import Settings, load_params, load_profile, load_search_config
from job_radar.ingestion import ba
from job_radar.ingestion.pipeline import ingest_ba_jobs
from job_radar.resources import dbt_project, dbt_resource, duckdb_resource
from job_radar.retrieval import bm25


@dg.multi_asset(
    specs=[
        dg.AssetSpec(
            "raw_ba_jobs",
            description="BA job ads, stored unchanged; one row per ad version.",
            group_name="bronze",
            kinds={"python", "duckdb"},
        ),
        dg.AssetSpec(
            "raw_ba_sightings",
            description="One row per ad and run that found it; drives is_active.",
            group_name="bronze",
            kinds={"python", "duckdb"},
        ),
    ]
)
def raw_ba(
    context: dg.AssetExecutionContext, duckdb: DuckDBResource
) -> Iterator[dg.MaterializeResult]:
    """Fetch new and changed BA job ads and log which ads the run found.

    One run writes both tables, so they form one multi-asset.
    """
    settings = Settings()
    params = load_params().ingestion.ba
    search = load_search_config()
    # DuckDB creates the database file, but not a missing data/ folder.
    settings.duckdb_path.parent.mkdir(parents=True, exist_ok=True)
    with (
        ba.create_client(settings.ba_api_key, params.request_delay_seconds) as client,
        duckdb.get_connection() as connection,
    ):
        result = ingest_ba_jobs(
            connection,
            client,
            search,
            params,
            now=datetime.now(UTC),
            logger=context.log,
        )
    yield dg.MaterializeResult(
        asset_key="raw_ba_jobs",
        metadata={
            "lookback_days": result.lookback_days,
            "new_versions": result.new_versions,
            "skipped": len(result.skipped_reference_numbers),
            "skipped_reference_numbers": ", ".join(result.skipped_reference_numbers),
        },
    )
    yield dg.MaterializeResult(
        asset_key="raw_ba_sightings",
        metadata={
            "jobs_found": result.jobs_found,
            # Ads missing from these searches count as inactive until next run.
            "incomplete_keywords": ", ".join(result.incomplete_keywords),
        },
    )


@dbt_assets(manifest=dbt_project.manifest_path, project=dbt_project)
def dbt_models(context: dg.AssetExecutionContext, dbt: DbtCliResource) -> Iterator[Any]:
    """Silver and Gold models built by dbt; dbt tests run as asset checks."""
    yield from dbt.cli(["build"], context=context).stream()


@dg.asset(deps=["mart_job_corpus"], group_name="gold", kinds={"python", "duckdb"})
def job_matches(duckdb: DuckDBResource) -> dg.MaterializeResult:
    """Active job ads ranked per profile area with BM25; one row per area and ad."""
    profile = load_profile()
    with duckdb.get_connection() as connection:
        counts = bm25.rank_profile(connection, profile)
    return dg.MaterializeResult(metadata={"matches_per_area": counts})


defs = dg.Definitions(
    assets=[raw_ba, dbt_models, job_matches],
    resources={"duckdb": duckdb_resource, "dbt": dbt_resource},
    # DuckDB allows one writing process: run the steps of a run one after another.
    executor=dg.in_process_executor,
)
