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
- P5: Trends page (bend dates with sample-start sensitivity, growth before vs. after ChatGPT, convergence, ranks and a "We checked our method" panel), with template text, and ADR-0008.
- P5: `breaks.py` (hinge break date, point estimate only), `growth.py` (growth before vs. after ChatGPT over pre-set windows), `convergence.py` (sigma, beta, ranks, Kendall's tau, statistical ties), `validation.py` (synthetic study of the break method; results in `docs/validation/break_method.json`), the `trends` and `validate-method` commands, and a trends stage in the weekly refresh.
- P4: `ai-labor-signal release-assets` and a refresh step that attaches new snapshots to a GitHub Release, plus a baseline release of every manifest version. This implements ADR-0002 decision 4, which had been decided but not yet built.
- P4: `ai-labor-signal refresh-all` (tested end to end for ok, alert and failure outcomes), the weekly `refresh.yml` workflow (commit, deploy, deduplicated `data-health` issues), `pages.yml` made callable, and ADR-0007.
- P3: deterministic headline, findings and data-health text (`report.py`); README memo blocks filled by `ai-labor-signal report`; static site (overview, decomposition, countries, method & limits) with table views, built by `ai-labor-signal site`; Pages deploy workflow.
- P2: decomposition chart (Vega-Lite spec + static SVG), `docs/methodology.md`, and `make analyze` in the pipeline.

### Changed (Tier 2 settings)
- 2026-12-20 `[breaks]`, `[convergence]`, `[ranks]` added and methodology §9–11 written, **before any P5 result was computed**.
- 2026-12-20 **Break reporting changed after a synthetic validation, still before any real P5 result.** Tests on series with known answers showed the planned bootstrap intervals and significance rule are badly overconfident: false breaks in 24/30 no-break series, and 90% date intervals covering the truth 17/30 times. Bootstrap settings moved to `[breaks.validation]` (used only by the study), `[growth]` added for before/after-ChatGPT growth over pre-set windows, and methodology §9 rewritten. Decided by Griff from options.

### Fixed
- P5: the bend-date sentence said "In 0 of N countries … before" when every bend preceded the reference date, and "1 pairs are". Both found by the new template tests.
- P4: a reshaped upstream file crashed the revision diff (raw `KeyError`) before validation could report it. New files are now validated before diffing, and the diff raises a clear validation error on missing columns. Found by the new end-to-end test.

### Changed (settings, with reasons)
- 2026-12-20 `revisions.index_noise_floor_points = 0.005` added: indexes are published to 2 decimals. New key; no existing setting changed.
- 2026-12-20 `sectors.not_published = { FR = ["Data & Analytics"] }` added: France doesn't publish that sector (found by validation).
- 2026-12-20 Sector validation: the 0–1000 range check now applies to focus sectors only. Hiring Lab publishes small negative values for some non-focus sectors in spring 2020 (docs/recon.md). Chosen by Griff from options after validation failed.

- 2026-12-20 `[ranges] revision_statistic = "max"` added and the since-reference anchoring rule documented, both **before any decomposition result was computed**. They pin down how ADR-0003's "spread across revision vintages" is measured.

- 2026-12-20 Presentation (not analysis) rules, set after seeing the P2 results: the headline names the United States as its focus country; finding 2 reports the country whose overall market shrank most (it first picked the largest market share of the rise, which repeated finding 3's country). Small multiples on the countries page share one y-scale.

### Decisions
- GenAI vs. classic AI stretch dropped: upstream removed `GenAI_posting.csv` on 2025-08-15.
