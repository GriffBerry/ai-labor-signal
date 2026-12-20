"""Run dbt with settings taken from the project config, so they live in one place."""

from __future__ import annotations

import json
import os
from pathlib import Path

from ai_labor_signal.config import AnalysisConfig, SourcesConfig


class BuildError(RuntimeError):
    pass


def dbt_vars(cfg: SourcesConfig, analysis: AnalysisConfig) -> dict[str, object]:
    by_name = {s.name: s for s in cfg.sources}
    return {
        "base_date": analysis.base_date,
        "total_variable": analysis.total_index_variable,
        "sector_variable": analysis.sector_variable,
        "focus_sectors": list(analysis.sector_names),
        "countries": list(by_name["postings_index"].countries),
        "sector_countries": list(by_name["sector_index"].countries),
        "sectors_not_published": {c: list(v) for c, v in analysis.sectors_not_published.items()},
    }


def run_dbt(command: list[str], dbt_dir: Path, db_path: Path, variables: dict[str, object]) -> None:
    """Invoke dbt in-process. Raises BuildError if any model or test fails."""
    from dbt.cli.main import dbtRunner  # imported lazily: dbt is slow to import

    os.environ["AILS_DUCKDB_PATH"] = str(db_path.resolve())
    os.environ.setdefault("DO_NOT_TRACK", "1")
    args = [
        *command,
        "--project-dir",
        str(dbt_dir),
        "--profiles-dir",
        str(dbt_dir),
        "--vars",
        json.dumps(variables),
    ]
    result = dbtRunner().invoke(args)
    if not result.success:
        raise BuildError(f"dbt {' '.join(command)} failed: {result.exception or 'see output'}")
