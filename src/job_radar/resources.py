"""Shared resources: DuckDB connection, dbt, API clients and SMTP."""

from pathlib import Path

import dagster as dg
from dagster_dbt import DbtCliResource, DbtProject
from dagster_duckdb import DuckDBResource

# Absolute, because dagster-dbt changes into the project folder before starting
# dbt there; a relative path would then point to dbt/dbt.
DBT_PROJECT_DIR = Path("dbt").resolve()

# EnvVar is read when a run starts, not at import: `dagster dev` loads .env first.
duckdb_resource = DuckDBResource(database=dg.EnvVar("DUCKDB_PATH"))

dbt_project = DbtProject(project_dir=DBT_PROJECT_DIR, profiles_dir=DBT_PROJECT_DIR)
# Under `dagster dev`, rebuild dbt's manifest on load so model changes show up.
dbt_project.prepare_if_dev()
dbt_resource = DbtCliResource(project_dir=dbt_project)
