# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Changes to analysis settings (`config/analysis.toml`) are logged here with a reason.

## [Unreleased]

### Added
- P0: project scaffold (uv, ruff, mypy strict, pytest with coverage, pre-commit, CI).
- P0: recon report (`docs/recon.md`) and ADRs 0001–0006.
- P0: `config/sources.toml` (verified upstream files) and a checked loader. `config/analysis.toml` fixed before any results.

### Decisions
- GenAI vs. classic AI stretch dropped: upstream removed `GenAI_posting.csv` on 2025-08-15.
