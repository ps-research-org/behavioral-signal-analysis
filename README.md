# Behavioral Signal Analysis

A Python research data foundation for behavioral-signal analysis. The initial scaffold provides a local SQLite registry/cache, Parquet staging, and Databricks bundle targets for development and production. Video decoding and computer-vision models are intentionally outside this foundation milestone.

## Requirements

- Python 3.11+
- [uv](https://docs.astral.sh/uv/)
- Databricks CLI for bundle validation and deployment

## Local setup

```bash
uv sync --group dev
cp .env.example .env
uv run pytest
```

`BSA_CACHE_DB` and `BSA_STAGING_DIR` default to paths under `data/`. Local databases and staged datasets are ignored by Git.

## Data foundation

- `CacheStore` keeps video identity and analysis-run metadata in SQLite. Video identity uses SHA-256 content hashes so repeated registrations of identical bytes reuse one record.
- `write_parquet()` stages structured records locally. It does not upload files to Databricks yet.
- `src/sql/ddl/tables/` defines the Databricks video registry and analysis-run history.
- `src/sql/ddl/views/` defines a video summary and a view of successful runs eligible for cache reuse.
- The Delta tables store metadata and analysis history. Video binaries belong in approved object storage or Unity Catalog Volumes.

## Databricks environments

The bundle follows the `psychology-research-lab` layout and uses the existing `workspace` catalog. Development uses `bronze_dev`, `silver_dev`, and `gold_dev`; production uses `bronze`, `silver`, and `gold`. The dev bundle root is under `/Workspace/Shared`; the prod bundle root is under `/Workspace/Users/${workspace.current_user.userName}`.

Authenticate with the Databricks CLI, then validate a target:

```bash
databricks auth login --host https://dbc-529dd4ff-5e81.cloud.databricks.com
databricks bundle validate -t dev
databricks bundle validate -t prod
```

The bundle's `run_as` setting expects the deployment service principal ID through the Databricks bundle variable `deployer_client_id`. Keep credentials and IDs out of tracked configuration; provide the value using the CLI's supported bundle variable mechanism. The SQL DDL uses the same `:catalog`, `:bronze_schema`, `:silver_schema`, and `:gold_schema` parameters as the lab repository. Provision the catalog and schemas and grant permissions before applying the DDL. The bundle does not apply the SQL files automatically yet.

## Layout

```text
configs/                         Environment-specific schema names
src/behavioral_signal_analysis/  Python package
src/sql/ddl/tables/              Delta table definitions
src/sql/ddl/views/               Research-facing views
tests/                           Foundation tests
data/                             Local-only cache and staged data
databricks.yml                    Databricks Asset Bundle targets
```
