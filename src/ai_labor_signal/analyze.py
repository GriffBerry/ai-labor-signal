"""Read the warehouse and past releases, run the decomposition, write outputs."""

from __future__ import annotations

import itertools
import json
import shutil
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from ai_labor_signal.breaks import estimate_break, fitted_curve
from ai_labor_signal.charts import decomposition_spec, render_svg
from ai_labor_signal.config import AnalysisConfig
from ai_labor_signal.convergence import (
    beta,
    endpoint_levels,
    kendall_tau_b,
    ranks,
    sigma_at,
    sigma_weekly,
    statistical_ties,
)
from ai_labor_signal.decompose import decompose, revision_allowance, rolling_yoy, weekly_levels
from ai_labor_signal.growth import growth_around
from ai_labor_signal.ingest import read_manifest, versions_by_path
from ai_labor_signal.readme import update_readme
from ai_labor_signal.report import build_report, trends_text
from ai_labor_signal.site import TrendsInputs, build_site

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
    trends = out_dir / "trends_summary.json"
    if trends.exists():
        study_path = Path("docs/validation/break_method.json")
        report["trends"] = trends_text(
            json.loads(trends.read_text()),
            pd.read_csv(out_dir / "trends_breaks.csv"),
            pd.read_csv(out_dir / "trends_growth.csv"),
            json.loads(study_path.read_text()) if study_path.exists() else None,
            analysis,
        )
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
    trends = None
    if "trends" in report and (out_dir / "trends_summary.json").exists():
        study_path = Path("docs/validation/break_method.json")
        trends = TrendsInputs(
            text=report["trends"],
            summary=json.loads((out_dir / "trends_summary.json").read_text()),
            breaks=pd.read_csv(out_dir / "trends_breaks.csv"),
            growth=pd.read_csv(out_dir / "trends_growth.csv"),
            curves=pd.read_csv(out_dir / "trends_curves.csv"),
            sigma=pd.read_csv(out_dir / "trends_sigma.csv"),
            study=json.loads(study_path.read_text()) if study_path.exists() else None,
        )
    return build_site(
        report, _summary(out_dir), levels, reference, site_dir,
        static_svg=out_dir / "decomposition_chart.svg", trends=trends,
    )  # fmt: skip


def load_ai_daily(db_path: Path) -> pd.DataFrame:
    with duckdb.connect(str(db_path)) as con:
        df = con.execute(
            "select date, country, ai_share_pct from mart_ai_share_daily order by country, date"
        ).df()
    df["date"] = pd.to_datetime(df["date"])
    return df


def run_trends(
    db_path: Path, data_dir: Path, analysis: AnalysisConfig, out_dir: Path
) -> dict[str, Any]:
    """Tier 2 (P5): break dates, growth around the reference date, convergence, ranks."""
    daily = load_ai_daily(db_path)
    brk = analysis.breaks
    reference = analysis.reference_dates[0]
    latest = pd.Timestamp(daily.groupby("country")["date"].max().min()).date()
    days = analysis.endpoint_window_days

    break_rows, curve_frames, growth_rows = [], [], []
    for country, cdf in daily.groupby("country", sort=True):
        s = cdf.set_index("date")["ai_share_pct"].astype(float)
        for i, start in enumerate((brk.sample_start, *brk.sensitivity_sample_starts)):
            r = estimate_break(str(country), s, brk, start, reference)
            break_rows.append({"sample": "primary" if i == 0 else "sensitivity", **asdict(r)})
        curve_frames.append(fitted_curve(s, brk, brk.sample_start).assign(country=country))
        g = growth_around(
            str(country), s, reference, analysis.growth.years,
            analysis.endpoint_window_sensitivity_days, analysis.growth.point_years, days,
        )  # fmt: skip
        growth_rows.append(asdict(g))

    sigma = sigma_weekly(daily, str(daily["date"].min().date()), brk.frequency_days)
    conv_anchors = [*analysis.convergence_anchor_dates, latest.isoformat()]
    sigma_points = {
        a: asdict(sigma_at(endpoint_levels(daily, date.fromisoformat(a), days)))
        for a in conv_anchors
    }
    b = beta(
        endpoint_levels(daily, date.fromisoformat(reference), days),
        endpoint_levels(daily, latest, days),
    )
    rank_anchors = [*analysis.rank_anchor_dates, latest.isoformat()]
    levels = {a: endpoint_levels(daily, date.fromisoformat(a), days) for a in rank_anchors}
    rank_table = {a: ranks(v).to_dict() for a, v in levels.items()}
    countries = sorted(levels[rank_anchors[0]].index)
    taus = {
        f"{x}→{y}": kendall_tau_b(
            [float(levels[x][c]) for c in countries], [float(levels[y][c]) for c in countries]
        )
        for x, y in [*itertools.pairwise(rank_anchors), (rank_anchors[0], rank_anchors[-1])]
    }
    allowance = revision_allowance(load_vintages(data_dir), days)
    ties = statistical_ties(levels[rank_anchors[-1]], allowance)

    summary = {
        "reference_date": reference,
        "latest": latest.isoformat(),
        "sigma": sigma_points,
        "beta": {**asdict(b), "start": reference, "end": latest.isoformat()},
        "ranks": rank_table,
        "shares_pct": {
            a: {c: round(float(np.exp(v[c])), 3) for c in v.index} for a, v in levels.items()
        },
        "kendall_tau": taus,
        "ties_latest": [list(t) for t in ties],
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(break_rows).to_csv(out_dir / "trends_breaks.csv", index=False, float_format="%.6f")
    pd.DataFrame(growth_rows).to_csv(
        out_dir / "trends_growth.csv", index=False, float_format="%.6f"
    )
    curves = pd.concat(curve_frames, ignore_index=True)
    curves.assign(date=curves["date"].dt.strftime("%Y-%m-%d")).to_csv(
        out_dir / "trends_curves.csv", index=False, float_format="%.6f"
    )
    sigma.rename_axis("date").reset_index().assign(
        date=lambda d: d["date"].dt.strftime("%Y-%m-%d")
    ).to_csv(out_dir / "trends_sigma.csv", index=False, float_format="%.6f")
    (out_dir / "trends_summary.json").write_text(
        json.dumps(summary, indent=1, ensure_ascii=False) + "\n"
    )
    return summary
