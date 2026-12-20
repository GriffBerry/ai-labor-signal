"""Validate every input file, then load them into DuckDB's `raw` schema for dbt.

Nothing reaches the warehouse without passing validation. All files are checked before
any error is raised, so one run reports every problem at once.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import duckdb
import pandas as pd

from ai_labor_signal.config import AnalysisConfig, SourcesConfig
from ai_labor_signal.ingest import latest_inputs, utc_now_iso
from ai_labor_signal.validate import (
    ValidationError,
    validate_ai_share,
    validate_index,
    validate_sector,
)

RAW_TABLES = ("ai_share", "postings_index", "sector_index")


@dataclass(frozen=True)
class Input:
    source: str
    path: str  # upstream path
    country: str | None
    local: Path
    upstream_sha: str


@dataclass(frozen=True)
class FileReport:
    path: str
    upstream_sha: str
    rows: int
    ok: bool
    error: str


def inputs_from_dir(cfg: SourcesConfig, input_dir: Path) -> list[Input]:
    """Inputs laid out like upstream paths under one folder (used for fixtures)."""
    return [Input(f.source, f.path, f.country, input_dir / f.path, "fixture") for f in cfg.files()]


def inputs_from_manifest(cfg: SourcesConfig, data_dir: Path) -> list[Input]:
    resolved = latest_inputs(cfg, data_dir)
    return [Input(f.source, f.path, f.country, *resolved[f.path]) for f in cfg.files()]


def ai_countries(cfg: SourcesConfig) -> list[str]:
    """The AI share file must hold exactly the countries we have index files for."""
    for s in cfg.sources:
        if s.name == "postings_index":
            return list(s.countries)
    raise ValueError("sources config has no postings_index source")


def validate_one(inp: Input, cfg: SourcesConfig, analysis: AnalysisConfig) -> pd.DataFrame:
    if inp.source == "ai_share":
        return validate_ai_share(inp.local, ai_countries(cfg))
    if inp.country is None:
        raise ValueError(f"{inp.path}: country-level source without a country")
    if inp.source == "postings_index":
        return validate_index(inp.local, inp.country, analysis.base_date)
    if inp.source == "sector_index":
        return validate_sector(
            inp.local, inp.country, analysis.sectors_for(inp.country), analysis.base_date
        )
    raise ValueError(f"unknown source {inp.source!r}")


def validate_all(
    inputs: list[Input], cfg: SourcesConfig, analysis: AnalysisConfig, report_path: Path | None
) -> dict[str, pd.DataFrame]:
    """Validate every input; raise one error listing every failed file."""
    frames: dict[str, list[pd.DataFrame]] = {t: [] for t in RAW_TABLES}
    reports: list[FileReport] = []
    failures: list[ValidationError] = []
    for inp in inputs:
        try:
            df = validate_one(inp, cfg, analysis)
        except ValidationError as exc:
            failures.append(exc)
            reports.append(FileReport(inp.path, inp.upstream_sha, 0, False, exc.details))
            continue
        df = df.assign(upstream_sha=inp.upstream_sha)
        frames[inp.source].append(df)
        reports.append(FileReport(inp.path, inp.upstream_sha, len(df), True, ""))

    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(
                {
                    "checked_at": utc_now_iso(),
                    "ok": not failures,
                    "files": [asdict(r) for r in reports],
                },
                indent=2,
            )
            + "\n"
        )
    if failures:
        details = "\n\n".join(str(f) for f in failures)
        raise ValidationError(f"{len(failures)} of {len(inputs)} files", details)
    return {name: pd.concat(dfs, ignore_index=True) for name, dfs in frames.items()}


def load_duckdb(frames: dict[str, pd.DataFrame], db_path: Path) -> dict[str, int]:
    """Replace the raw tables. Returns row counts per table."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    with duckdb.connect(str(db_path)) as con:
        # DuckDB 2.x requires each result to be consumed before the next statement.
        con.execute("create schema if not exists raw").fetchall()
        for name in RAW_TABLES:
            df = frames[name]
            con.register("incoming", df)
            con.execute(f"create or replace table raw.{name} as select * from incoming").fetchall()
            con.unregister("incoming")
            ((n,),) = con.execute(f"select count(*) from raw.{name}").fetchall()
            counts[name] = int(n)
    return counts
