# job-radar

[![CI](https://github.com/moritz-podiebrad/job-radar/actions/workflows/ci.yml/badge.svg)](https://github.com/moritz-podiebrad/job-radar/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)

A local data pipeline that collects new job ads every day, ranks them against a personal profile and emails the best matches.

> **Status:** work in progress. Milestones M0 (repository setup), M1 (BA ingestion), M2 (dbt models), M1b (nationwide search) and M5a (keyword ranking) are done; the pipeline is being built step by step. See the [roadmap](#roadmap).

## How it works

Planned data flow, following the medallion architecture:

```text
BA API            Adzuna API
   │                  │
raw_ba_jobs      raw_adzuna_jobs        ← Bronze (Python): API responses, unchanged
   │                  │
stg_ba_jobs      stg_adzuna_jobs        ← Silver (dbt): typed, personal data removed
          \        /
       int_jobs_unified → int_jobs_dedup → int_job_lifecycle
                  │
           mart_job_corpus              ← Gold (dbt): active ads + retrieval text
                  │
     job_embeddings → job_matches       ← Gold (Python): hybrid ranking
                  │
            email_digest                ← Output: top matches by email
```

- **Ingestion** loads only what is new since the last successful run.
- **Ranking** combines keyword search (BM25) and semantic search (sentence embeddings) with Reciprocal Rank Fusion, then applies hard filters from the profile.
- **Runs locally and free of charge:** no paid APIs, no cloud database.

## Tech stack

| Task | Tools |
|---|---|
| Orchestration | Dagster |
| Transformation | dbt-core, dbt-duckdb |
| Storage | DuckDB |
| Ingestion | httpx, tenacity, pydantic |
| Retrieval | DuckDB full-text search (BM25), sentence-transformers, Reciprocal Rank Fusion |
| Digest | Jinja2, smtplib |
| Quality | ruff, pytest, pre-commit, GitHub Actions |
| Environment | uv, Python 3.12 |

## Getting started

Requirements: [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git. Developed on Windows with PowerShell.

```powershell
git clone https://github.com/moritz-podiebrad/job-radar.git
cd job-radar
uv sync                       # create .venv with Python 3.12 and all dependencies
uv run pre-commit install     # enable the Git hooks (once per clone)
Copy-Item .env.example .env   # then fill in your own values
Copy-Item config/search.example.yaml config/search.yaml   # then set your keywords; a location is optional
Copy-Item profiles/example.yaml profiles/profile.yaml       # then define your areas and filters
```

`.env` holds API keys and SMTP credentials and is never committed. Set `DUCKDB_PATH` to an absolute path: Dagster starts dbt inside `dbt/`, where a relative path would point elsewhere.

## Running the pipeline

```powershell
uv run dagster dev    # opens the Dagster UI at http://127.0.0.1:3000
```

In the UI, open **Assets** and click **Materialize all**. The ingestion runs first: it searches the last 30 days, nationwide unless `config/search.yaml` sets a location, logs which ads are still online and fetches details only for new or changed ads. Then dbt builds the Silver and Gold models; dbt tests show up as asset checks. Finally `job_matches` ranks the active ads once per profile area with BM25. After changing only `profiles/profile.yaml`, materializing `job_matches` alone is enough. The first nationwide run takes about half an hour, because every ad needs one details request; later runs take a few minutes.

## Development

| Purpose | Command |
|---|---|
| Run tests | `uv run pytest` |
| Lint | `uv run ruff check .` |
| Format | `uv run ruff format .` |
| Run all pre-commit hooks | `uv run pre-commit run --all-files` |
| Build dbt models without Dagster | `uv run --env-file .env dbt build --project-dir dbt --profiles-dir dbt` |
| Refresh the dbt manifest (after dbt changes, before `pytest`) | `uv run --env-file .env dbt parse --project-dir dbt --profiles-dir dbt` |
| Regenerate the profile schema (after changing the profile model) | `uv run python -c "import json, pathlib; from job_radar.config import Profile; pathlib.Path('profiles/profile.schema.json').write_text(json.dumps(Profile.model_json_schema(), indent=2) + '\n', encoding='utf-8', newline='\n')"` |

## Project structure

```text
src/job_radar/   Python package: ingestion, retrieval, digest, Dagster definitions
dbt/             dbt models (staging, intermediate, marts) and data tests
config/          tuning parameters and search config template
profiles/        example profile (real profiles stay local)
tests/           pytest tests and anonymised fixtures
docs/            project plan and decision records
```

## Roadmap

Milestones are listed in build order. A first end-to-end version with nationwide BA data (M1b, M5a, M6) comes first, then semantic ranking (M5b). A second source (M3) is added only if BA coverage proves insufficient.

| Milestone | Scope | Status |
|---|---|---|
| M0 | Repository setup: uv, ruff, pytest, pre-commit, CI | ✅ done |
| M1 | Ingestion from the Bundesagentur für Arbeit API | ✅ done |
| M2 | dbt models: staging, lifecycle, corpus | ✅ done |
| M1b | Nationwide BA search, completeness warning | ✅ done |
| M5a | Ranking v1: BM25 and profile filters | ✅ done |
| M6 | Email digest and daily schedule | planned |
| M5b | Ranking v2: embeddings and Reciprocal Rank Fusion | planned |
| M3 | Adzuna as second source, cross-source deduplication (if needed) | planned |
| M4 | Data quality: volume checks, dbt build in CI | planned |
| M7 | Documentation and v1 release | planned |

## Data and privacy

- Job data is stored only in a local DuckDB file and is never committed.
- Personal fields such as contact names, emails and phone numbers are removed in the staging layer at the latest.
- APIs are called at a moderate rate, with retries and backoff.

## License

[Apache License 2.0](LICENSE)
