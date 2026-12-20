# ADR-0004: dbt-duckdb for transforms

- Status: accepted
- Date: 2026-12-20

## Context
The transform steps are few:
- clean and type 16 CSVs
- stack the 9 country index files
- keep 2 sectors
- join the share to the NSA index
- build the marts the analysis and site read

That's maybe 8–10 SQL models. The question is whether dbt is worth its overhead at that size.

## Decision
Use **dbt-duckdb**, with `staging` (one model per source, renamed and typed), `intermediate` (joins and filters) and `marts` (what Python and the site read).

Why it earns its place even at this size:
- **Tests next to the SQL:** `unique` on (date, country), `not_null`, accepted values for `variable` and `display_name`, and relationships between share and index. These run in CI on fixtures.
- **Lineage:** `dbt docs` gives a reviewer the pipeline graph without reading code.
- **It's the analyst-team standard,** so a reviewer recognizes the layout at a glance.
- **Overhead is low:** DuckDB is embedded, so there's no server, and dbt is one dependency in the lockfile.

Analysis that SQL does badly (log decomposition with ranges, later break detection and forecasts) stays in typed, tested Python under `src/`, reading from marts.

## Alternatives rejected
- **Plain `.sql` files run by Python:** fewer dependencies, but we'd rebuild ordering, tests and docs by hand.
- **pandas only:** transforms become opaque script steps with no lineage.
- **SQLMesh:** capable, but less recognizable, and its main advantages (virtual environments, column-level lineage) don't matter at this size.

## Revisit if
dbt adds more than ~30 s to CI or blocks the Python 3.12 pin. Then fall back to plain SQL files with the same layer names.
