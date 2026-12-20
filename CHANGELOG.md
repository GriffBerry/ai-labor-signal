# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Changes to analysis settings (`config/analysis.toml`) are logged here with a reason.

## [Unreleased]

### Added
- P0: project scaffold (uv, ruff, mypy strict, pytest with coverage, pre-commit, CI).
- P0: recon report (`docs/recon.md`) and ADRs 0001–0006.
- P0: `config/sources.toml` (verified upstream files) and a checked loader. `config/analysis.toml` fixed before any results.
- P1: ingestion with commit-pinned snapshots and a committed manifest; backfill of the last 18 AI-share releases.
- P1: pandera validation for all 16 files; revision diff and committed `data/revision_log.csv`.
- P1: DuckDB raw load and dbt-duckdb models (staging, intermediate, marts) with 39 tests; fixtures from pinned upstream files; CI runs dbt on fixtures.
- P1: `docs/data-dictionary.md`.
- P2: `decompose.py`: implied AI postings index, an exact log split of the AI-share change into numerator and denominator effects (year over year and since ChatGPT), ranges from smoothing sensitivity plus an observed revision allowance, and a daily year-over-year series. Tested on synthetic data with known answers.
- P2: decomposition chart (Vega-Lite spec + static SVG), `docs/methodology.md`, and `make analyze` in the pipeline.

### Changed (settings, with reasons)
- 2026-12-20 `revisions.index_noise_floor_points = 0.005` added: indexes are published to 2 decimals. New key; no existing setting changed.
- 2026-12-20 `sectors.not_published = { FR = ["Data & Analytics"] }` added: France doesn't publish that sector (found by validation).
- 2026-12-20 Sector validation: the 0–1000 range check now applies to focus sectors only. Hiring Lab publishes small negative values for some non-focus sectors in spring 2020 (docs/recon.md). Chosen by Griff from options after validation failed.

- 2026-12-20 `[ranges] revision_statistic = "max"` added and the since-reference anchoring rule documented, both **before any decomposition result was computed**. They pin down how ADR-0003's "spread across revision vintages" is measured.

### Decisions
- GenAI vs. classic AI stretch dropped: upstream removed `GenAI_posting.csv` on 2025-08-15.
