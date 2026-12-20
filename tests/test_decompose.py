"""Decomposition tests on synthetic data where the true answer is known by construction.

We build AI postings A and all postings T as counts, publish them the way Indeed does
(share = 100 A/T, total = index with 100 on the base date), and check the decomposition
recovers the true changes in ln A and ln T.
"""

from __future__ import annotations

import math
from dataclasses import replace
from datetime import date
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

from ai_labor_signal import cli
from ai_labor_signal.charts import (
    BLUE,
    DENOMINATOR,
    NUMERATOR,
    ORANGE,
    TOTAL,
    decomposition_rows,
    decomposition_spec,
    render_svg,
)
from ai_labor_signal.config import load_analysis
from ai_labor_signal.decompose import (
    DecompositionError,
    Window,
    comparison_windows,
    decompose,
    implied_ai_index,
    log_endpoint,
    revision_allowance,
    rolling_yoy,
    split,
)
from tests.conftest import REPO_ROOT

ANALYSIS = load_analysis(REPO_ROOT / "config" / "analysis.toml")
BASE = "2020-02-01"


def synthetic(
    country: str = "US",
    end: str = "2024-12-31",
    ai_growth: float = 0.30,
    total_growth: float = -0.10,
    season_amp: float = 0.08,
    season_days: float = 364.0,
) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    """Returns (mart rows, true ln A, true ln T) on a daily index."""
    dates = pd.date_range(BASE, end, freq="D")
    t = np.arange(len(dates), dtype=float)
    season = season_amp * np.sin(2 * math.pi * t / season_days)
    ln_t = math.log(1e6) + total_growth * t / 365 + season
    ln_a = math.log(2e4) + ai_growth * t / 365 + 0.5 * season
    mart = pd.DataFrame(
        {
            "date": dates,
            "country": country,
            "ai_share_pct": 100 * np.exp(ln_a - ln_t),
            "total_index_nsa": 100 * np.exp(ln_t - ln_t[0]),
        }
    )
    return mart, pd.Series(ln_a, index=dates), pd.Series(ln_t, index=dates)


def true_change(ln: pd.Series, w: Window, days: int) -> float:
    def end_mean(end: date) -> float:
        idx = pd.date_range(end=pd.Timestamp(end), periods=days, freq="D")
        return float(ln.reindex(idx).mean())

    return end_mean(w.end) - end_mean(w.start)


def test_split_recovers_true_effects_exactly() -> None:
    mart, ln_a, ln_t = synthetic()
    w = Window("test", date(2022, 6, 30), date(2024, 6, 30))
    s = split(mart, w, 28)
    assert s.numerator_effect == pytest.approx(true_change(ln_a, w, 28), abs=1e-10)
    assert s.denominator_effect == pytest.approx(-true_change(ln_t, w, 28), abs=1e-10)
    # The identity: share change = numerator effect + denominator effect, exactly.
    assert s.share_change == pytest.approx(s.numerator_effect + s.denominator_effect, abs=1e-12)


def test_pure_denominator_story() -> None:
    # AI postings flat, all postings halve: the share doubles entirely because of the denominator.
    mart, _, _ = synthetic(ai_growth=0.0, total_growth=-math.log(2), season_amp=0.0)
    w = Window("one year", date(2022, 1, 31), date(2023, 1, 31))
    s = split(mart, w, 28)
    assert s.numerator_effect == pytest.approx(0.0, abs=1e-10)
    assert s.denominator_effect == pytest.approx(math.log(2) * 365 / 365, abs=1e-10)
    assert s.share_end_pct / s.share_start_pct == pytest.approx(2.0, rel=1e-9)


def test_year_over_year_cancels_seasonality() -> None:
    # Strong season, no trend: a 364-day comparison should see (almost) nothing.
    mart, _, _ = synthetic(ai_growth=0.0, total_growth=0.0, season_amp=0.3)
    w = Window("yoy", date(2023, 3, 1), date(2024, 2, 28))
    s = split(mart, w, 28)
    assert abs(s.share_change) < 1e-9
    assert abs(s.numerator_effect) < 1e-9
    # A half-year comparison of the same data is dominated by season, which is why we avoid it.
    half = split(mart, Window("half", date(2023, 9, 1), date(2024, 2, 28)), 28)
    assert abs(half.denominator_effect) > 0.1


def test_implied_ai_index_tracks_ai_postings() -> None:
    mart, ln_a, _ = synthetic()
    idx = implied_ai_index(mart, BASE)
    assert idx.loc[pd.Timestamp(BASE)] == pytest.approx(100.0)
    expected = 100 * np.exp(ln_a - ln_a.iloc[0])
    np.testing.assert_allclose(idx.to_numpy(), expected.to_numpy(), rtol=1e-10)
    with pytest.raises(DecompositionError, match="base date"):
        implied_ai_index(mart[mart["date"] > BASE], BASE)


def test_log_endpoint_requires_every_day() -> None:
    mart, _, _ = synthetic()
    s = mart.set_index("date")["ai_share_pct"]
    with pytest.raises(DecompositionError, match="missing days"):
        log_endpoint(s.drop(pd.Timestamp("2023-06-15")), date(2023, 6, 20), 28)
    with pytest.raises(DecompositionError, match="non-positive"):
        log_endpoint(s.where(s.index != pd.Timestamp("2023-06-15"), 0.0), date(2023, 6, 20), 28)


def test_comparison_windows() -> None:
    windows = comparison_windows(date(2026, 11, 30), 364, ["2022-11-30"])
    assert [(w.label, w.start, w.end) for w in windows] == [
        ("yoy", date(2025, 12, 1), date(2026, 11, 30)),
        ("since_2022-11-30", date(2022, 12, 5), date(2026, 11, 30)),
    ]
    # Same weekday at both ends, so 7-day averages line up.
    assert all(w.start.weekday() == w.end.weekday() for w in windows)


def _vintage(
    mart: pd.DataFrame, end: str, bump: float = 0.0, bump_from: str | None = None
) -> pd.DataFrame:
    v = (
        mart[mart["date"] <= end]
        .rename(columns={"country": "jobcountry", "ai_share_pct": "AI_share_postings"})[
            ["date", "jobcountry", "AI_share_postings"]
        ]
        .copy()
    )
    if bump_from is not None:
        mask = (v["date"] >= bump_from) & (v["jobcountry"] == "US")
        v.loc[mask, "AI_share_postings"] *= math.exp(bump)
    return v


def test_revision_allowance_measures_endpoint_revisions() -> None:
    us, _, _ = synthetic("US")
    gb, _, _ = synthetic("GB")
    both = pd.concat([us, gb])
    v1 = _vintage(both, "2024-10-31")
    # The next release revises US's last month by +0.02 in log terms, GB untouched.
    v2 = _vintage(both, "2024-11-30", bump=0.02, bump_from="2024-10-01")
    v3 = _vintage(both, "2024-12-31", bump=0.02, bump_from="2024-10-01")
    allowance = revision_allowance([v1, v2, v3], 28)
    assert allowance["US"] == pytest.approx(0.02, abs=1e-12)
    assert allowance["GB"] == pytest.approx(0.0, abs=1e-12)
    assert revision_allowance([v1], 28) == {}


def test_decompose_ranges_and_point_estimate() -> None:
    mart = pd.concat([synthetic("US")[0], synthetic("GB", ai_growth=0.1)[0]])
    out = decompose(mart, ANALYSIS, {"US": 0.05}, history_releases=3)
    assert set(out["window"]) == {"yoy", "since_2022-11-30"}
    assert len(out) == 4
    us = out[(out["country"] == "US") & (out["window"] == "yoy")].iloc[0]
    w = Window("yoy", date.fromisoformat(us["start_date"]), date.fromisoformat(us["end_date"]))
    point = split(mart[mart["country"] == "US"], w, ANALYSIS.endpoint_window_days)
    assert us["numerator_effect"] == pytest.approx(point.numerator_effect)
    others = [
        split(mart[mart["country"] == "US"], w, d)
        for d in ANALYSIS.endpoint_window_sensitivity_days
    ]
    assert us["numerator_low"] == pytest.approx(min(s.numerator_effect for s in others) - 0.05)
    assert us["numerator_high"] == pytest.approx(max(s.numerator_effect for s in others) + 0.05)
    # Revisions move the share, not the total index: no allowance on the denominator.
    assert us["denominator_low"] == pytest.approx(min(s.denominator_effect for s in others))
    assert (
        out["share_change"] - out["numerator_effect"] - out["denominator_effect"]
    ).abs().max() < 1e-12
    assert (out["numerator_low"] <= out["numerator_effect"]).all()
    assert (out["numerator_effect"] <= out["numerator_high"]).all()
    gb = out[out["country"] == "GB"].iloc[0]
    assert gb["revision_allowance"] == 0.0 and gb["revision_history_releases"] == 3


def test_decompose_rejects_point_window_outside_sensitivity() -> None:
    bad = replace(ANALYSIS, endpoint_window_days=30)
    with pytest.raises(DecompositionError, match="sensitivity"):
        decompose(synthetic()[0], bad, {}, 0)


def test_rolling_yoy_matches_split_and_identity() -> None:
    mart, _, _ = synthetic()
    daily = rolling_yoy(mart, 364, 28, BASE)
    assert (
        daily["share_change"] - daily["numerator_effect"] - daily["denominator_effect"]
    ).abs().max() < 1e-12
    row = daily[daily["date"] == pd.Timestamp("2024-06-30")].iloc[0]
    s = split(mart, Window("yoy", date(2023, 7, 2), date(2024, 6, 30)), 28)
    assert row["numerator_effect"] == pytest.approx(s.numerator_effect, abs=1e-12)
    # First usable day: 28-day window plus a 364-day lag after the start.
    assert daily["date"].min() == pd.Timestamp(BASE) + pd.Timedelta(days=364 + 27)


def test_chart_rows_and_spec() -> None:
    mart = pd.concat([synthetic("US")[0], synthetic("GB", ai_growth=0.9)[0]])
    summary = decompose(mart, ANALYSIS, {}, 0)
    rows = decomposition_rows(summary)
    assert len(rows) == 2 * 2 * 3  # countries x windows x components
    gb = next(
        r for r in rows if r["country"] == "GB" and r["component"] == TOTAL and r["window"] == "yoy"
    )
    assert gb["order"] == 0  # largest yoy share change first
    src = summary[(summary["country"] == "GB") & (summary["window"] == "yoy")].iloc[0]
    assert gb["value"] == pytest.approx(round(100 * src["share_change"], 2))
    spec = decomposition_spec(summary)
    color = spec["spec"]["layer"][0]["encoding"]["color"]["scale"]
    assert color == {"domain": [NUMERATOR, DENOMINATOR], "range": [BLUE, ORANGE]}
    assert render_svg(spec).lstrip().startswith("<svg")


def test_analyze_cli_on_synthetic_warehouse(tmp_path: Path) -> None:
    mart = pd.concat([synthetic("US")[0], synthetic("GB")[0]])
    db = tmp_path / "w.duckdb"
    with duckdb.connect(str(db)) as con:
        con.register("m", mart)
        con.execute("create table mart_country_daily as select * from m").fetchall()
    out = tmp_path / "out"
    args = ["analyze", "--db", str(db), "--data-dir", str(tmp_path), "--out", str(out)]
    assert cli.main(args) == 0
    summary = pd.read_csv(out / "decomposition_summary.csv")
    assert len(summary) == 4 and (summary["revision_history_releases"] == 0).all()
    assert (out / "decomposition_chart.svg").read_text().lstrip().startswith("<svg")
    assert len(pd.read_csv(out / "decomposition_daily.csv")) > 0
    # Too little history for a year-over-year comparison fails loudly, not silently.
    short = tmp_path / "short.duckdb"
    with duckdb.connect(str(short)) as con:
        con.register("m", mart[mart["date"] < "2020-06-01"])
        con.execute("create table mart_country_daily as select * from m").fetchall()
    assert (
        cli.main(["analyze", "--db", str(short), "--data-dir", str(tmp_path), "--out", str(out)])
        == cli.EXIT_ERROR
    )


def test_load_vintages_dedupes_identical_releases(tmp_path: Path) -> None:
    from ai_labor_signal.analyze import load_vintages
    from ai_labor_signal.ingest import ManifestRow, append_manifest, sha256_bytes

    mart, _, _ = synthetic("US", end="2021-03-31")
    rows = []
    for i, end in enumerate(["2021-01-31", "2021-02-28", "2021-02-28"], start=1):
        v = _vintage(mart, end).assign(date=lambda d: d["date"].dt.strftime("%Y-%m-%d"))
        content = v.to_csv(index=False).encode()
        rel = f"snapshots/ai_share/s{i}/AI_posting.csv"
        (tmp_path / rel).parent.mkdir(parents=True)
        (tmp_path / rel).write_bytes(content)
        rows.append(
            ManifestRow("ai_share", "AI_posting.csv", "", "hiring-lab/ai-tracker", f"s{i}",
                        f"2021-0{i}-15T00:00:00Z", sha256_bytes(content), len(content), "x", rel)
        )  # fmt: skip
    append_manifest(tmp_path / "manifest.csv", rows)
    vintages = load_vintages(tmp_path)
    assert [str(v["date"].max().date()) for v in vintages] == ["2021-01-31", "2021-02-28"]
