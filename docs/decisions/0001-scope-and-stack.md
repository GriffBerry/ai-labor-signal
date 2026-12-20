# ADR-0001: Right-sized scope and stack

- Status: accepted
- Date: 2026-12-20

## Context
The inputs are 16 CSVs from two public GitHub repos:
- AI share: ~26k rows
- country indexes: ~45k rows
- sector indexes: ~1.4M rows, of which we keep 2 sectors

That's about 73 MB per full pull. Updates arrive roughly monthly (AI share) and weekly (indexes). The repo has to be rebuilt by one command on a laptop and in free GitHub Actions minutes.

## Decision
| Need | Choice | Why it earns its place |
|---|---|---|
| Environment | `uv` + Python 3.12 | One lockfile, fast installs. 3.12 rather than the machine's 3.14 because dbt and pandera support lags new Pythons |
| Storage / SQL | DuckDB (embedded file) | Columnar SQL on a file; reads CSV directly; nothing to host |
| Transforms | dbt-duckdb (ADR-0004) | Tested, documented SQL models with lineage |
| Validation | pandera | Declarative schemas that fail loudly |
| Orchestration | Make + GitHub Actions cron | A weekly job with one dependency chain doesn't need a scheduler service |
| Site | static HTML + Vega-Lite (ADR-0005) | Free hosting on Pages, nothing to run |
| Quality | ruff, mypy `--strict` on `src/`, pytest + coverage, pre-commit | Standard and fast |

## Alternatives rejected
- **Airflow / Prefect / Dagster:** a scheduler server for one weekly linear job is like hiring a dispatcher for one delivery route.
- **Spark:** built for data that doesn't fit on one machine. Ours fits in RAM many times over.
- **Cloud warehouse (BigQuery, Snowflake):** costs money, needs credentials, and adds nothing at 73 MB.
- **pandas only, no SQL layer:** workable, but transforms become untestable script steps. DuckDB + dbt gives each step a name, a test and a lineage edge.
