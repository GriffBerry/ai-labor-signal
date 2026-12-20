"""Read the warehouse and past releases, run the decomposition, write outputs."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from ai_labor_signal.charts import decomposition_spec, render_svg
from ai_labor_signal.config import AnalysisConfig
from ai_labor_signal.decompose import decompose, revision_allowance, rolling_yoy, weekly_levels
from ai_labor_signal.ingest import read_manifest, versions_by_path
from ai_labor_signal.readme import update_readme
from ai_labor_signal.report import build_report
from ai_labor_signal.site import build_site

AI_SHARE_PATH = "AI_posting.csv"


def load_mart(db_path: Path) -> pd.DataFrame:
    with duckdb.connect(str(db_path)) as con:
        df = con.execute(
            "select date, country, ai_share_pct, total_index_nsa "
            "from mart_country_daily order by country, date"
        ).df()
    df["date"] = pd.to_datetime(df["date"])
    return df


def load_vintages(data_dir: Path) -> list[pd.DataFrame]:
    """Every distinct past release of the AI share file we hold, oldest first."""
    versions = versions_by_path(read_manifest(data_dir / "manifest.csv")).get(AI_SHARE_PATH, [])
    seen: set[str] = set()
    out: list[pd.DataFrame] = []
    for row in versions:
        if row.sha256 in seen:  # some upstream commits re-publish identical bytes
            continue
        seen.add(row.sha256)
        df = pd.read_csv(data_dir / Path(row.snapshot), dtype={"jobcountry": str})
        df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d")
        out.append(df)
    return out


@dataclass(frozen=True)
class AnalysisOutputs:
    summary: Path
    daily: Path
    chart_spec: Path
    chart_svg: Path


def run_analysis(
    db_path: Path, data_dir: Path, analysis: AnalysisConfig, out_dir: Path
) -> AnalysisOutputs:
    mart = load_mart(db_path)
    vintages = load_vintages(data_dir)
    allowance = revision_allowance(vintages, analysis.endpoint_window_days)
    summary = decompose(mart, analysis, allowance, history_releases=len(vintages))
    daily = rolling_yoy(
        mart, analysis.yoy_lag_days, analysis.endpoint_window_days, analysis.base_date
    )
    spec = decomposition_spec(summary)

    out_dir.mkdir(parents=True, exist_ok=True)
    outputs = AnalysisOutputs(
        summary=out_dir / "decomposition_summary.csv",
        daily=out_dir / "decomposition_daily.csv",
        chart_spec=out_dir / "decomposition_chart.vl.json",
        chart_svg=out_dir / "decomposition_chart.svg",
    )
    summary.to_csv(outputs.summary, index=False, float_format="%.6f")
    daily.assign(date=daily["date"].dt.strftime("%Y-%m-%d")).to_csv(
        outputs.daily, index=False, float_format="%.6f"
    )
    outputs.chart_spec.write_text(json.dumps(spec, indent=1) + "\n")
    svg = render_svg(spec)
    outputs.chart_svg.write_text(svg if svg.endswith("\n") else svg + "\n")  # POSIX text file
    return outputs


def _summary(out_dir: Path) -> pd.DataFrame:
    path = out_dir / "decomposition_summary.csv"
    if not path.exists():
        raise FileNotFoundError(f"{path} missing; run `analyze` first")
    return pd.read_csv(path, dtype={"start_date": str, "end_date": str})


def write_report(
    out_dir: Path, data_dir: Path, analysis: AnalysisConfig, readme: Path, figure: Path
) -> dict[str, Any]:
    """Report JSON for the site, README blocks, and the README figure, all from one summary."""
    report = build_report(_summary(out_dir), analysis, data_dir)
    (out_dir / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    readme.write_text(update_readme(readme.read_text(), report))
    figure.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(out_dir / "decomposition_chart.svg", figure)
    return report


def write_site(
    db_path: Path, out_dir: Path, analysis: AnalysisConfig, site_dir: Path
) -> list[Path]:
    report_path = out_dir / "report.json"
    if not report_path.exists():
        raise FileNotFoundError(f"{report_path} missing; run `report` first")
    report = json.loads(report_path.read_text())
    levels = weekly_levels(load_mart(db_path), analysis.base_date)
    reference = f"since_{analysis.reference_dates[0]}"
    return build_site(
        report, _summary(out_dir), levels, reference, site_dir,
        static_svg=out_dir / "decomposition_chart.svg",
    )  # fmt: skip
