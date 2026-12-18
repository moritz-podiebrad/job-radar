"""Dagster entry point: assets, schedules and resources."""

from datetime import UTC, datetime

import dagster as dg
from dagster_duckdb import DuckDBResource

from job_radar.config import Settings, load_params, load_search_config
from job_radar.ingestion import ba
from job_radar.ingestion.pipeline import ingest_ba_jobs
from job_radar.resources import duckdb_resource


@dg.asset(group_name="bronze", kinds={"python", "duckdb"})
def raw_ba_jobs(
    context: dg.AssetExecutionContext, duckdb: DuckDBResource
) -> dg.MaterializeResult:
    """BA job ads with details, stored unchanged; one row per ad version.

    Also logs every ad a run found in ``raw_ba_sightings``.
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
    return dg.MaterializeResult(
        metadata={
            "lookback_days": result.lookback_days,
            "jobs_found": result.jobs_found,
            "new_versions": result.new_versions,
            "skipped": len(result.skipped_reference_numbers),
            "skipped_reference_numbers": ", ".join(result.skipped_reference_numbers),
        }
    )


defs = dg.Definitions(
    assets=[raw_ba_jobs],
    resources={"duckdb": duckdb_resource},
    # DuckDB allows one writing process: run all steps of a run in one process.
    executor=dg.in_process_executor,
)
