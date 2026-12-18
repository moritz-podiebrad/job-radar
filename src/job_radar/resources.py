"""Shared resources: DuckDB connection, API clients and SMTP."""

import dagster as dg
from dagster_duckdb import DuckDBResource

# EnvVar is read when a run starts, not at import: `dagster dev` loads .env first.
duckdb_resource = DuckDBResource(database=dg.EnvVar("DUCKDB_PATH"))
