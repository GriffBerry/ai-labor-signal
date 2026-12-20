"""Branches of the Trends page templates and chart guards."""

from __future__ import annotations

from typing import Any

import pandas as pd
import pytest

from ai_labor_signal.charts import (
    country_levels_spec,
    decomposition_panel_spec,
    sigma_spec,
    trend_spec,
)
from ai_labor_signal.config import load_analysis
from ai_labor_signal.report import trends_text
from tests.conftest import REPO_ROOT
from tests.test_report_site import BASE_SUMMARY

ANALYSIS = load_analysis(REPO_ROOT / "config" / "analysis.toml")
REF, LATEST = "2022-11-30", "2026-11-30"


def breaks(weeks: dict[str, int]) -> pd.DataFrame:
    rows = []
    for c, w in weeks.items():
        d = (pd.Timestamp(REF) + pd.Timedelta(weeks=w)).date().isoformat()
        rows.append({"sample": "primary", "country": c, "break_date": d, "weeks_from_reference": w})
        rows.append(
            {"sample": "sensitivity", "country": c, "break_date": d, "weeks_from_reference": w}
        )
    return pd.DataFrame(rows)


def growth(changes: dict[str, tuple[float, float]]) -> pd.DataFrame:
    return pd.DataFrame(
        [{"country": c, "change_low": lo, "change_high": hi} for c, (lo, hi) in changes.items()]
    )


def summary(
    s0: tuple[float, float, float] = (0.3, 0.25, 0.35),
    s1: tuple[float, float, float] = (0.2, 0.15, 0.22),
    beta: tuple[float, float, float] = (-0.4, -0.6, -0.2),
    tau: float = 0.8,
    ties: list[list[str]] | None = None,
) -> dict[str, Any]:
    sig = lambda v: {"value": v[0], "low": v[1], "high": v[2]}  # noqa: E731
    return {
        "reference_date": REF,
        "latest": LATEST,
        "sigma": {REF: sig(s0), LATEST: sig(s1)},
        "beta": {"value": beta[0], "low": beta[1], "high": beta[2]},
        "ranks": {LATEST: {"US": 1, "GB": 2}},
        "kendall_tau": {f"{REF}→{LATEST}": tau},
        "ties_latest": ties or [],
    }


def test_branches_before_and_converging() -> None:
    t = trends_text(
        summary(), breaks({"US": -10, "GB": -20}), growth({"US": (-0.1, 0.1)}), None, ANALYSIS
    )
    assert t["bends"].startswith(
        "In all 2 countries the AI-share trend bent most before ChatGPT's release"
    )
    assert "(median 15 weeks before)" in t["bends"]
    assert "can't be told apart from no change in the United States." in t["growth"]
    assert "sped up" not in t["growth"]
    assert t["spread"].startswith("Countries' AI shares have grown more alike:")
    assert t["catch_up"].startswith(
        "Low-share countries caught up: the catch-up slope is \u22120.40"
    )
    assert "stayed similar" in t["ranks"] and "The United States now ranks first." in t["ranks"]
    assert "too close to call" not in t["ranks"]
    assert t["method"] is None


def test_branches_mixed_timing_and_weak_results() -> None:
    t = trends_text(
        summary(s1=(0.25, 0.1, 0.4), beta=(0.3, 0.1, 0.5), tau=0.3, ties=[["GB", "US"]]),
        breaks({"US": 10, "GB": -5}),
        growth({"US": (0.1, 0.2), "GB": (-0.2, -0.1)}),
        None,
        ANALYSIS,
    )
    assert t["bends"].startswith(
        "The AI-share trend bent most after ChatGPT's release in 1 of 2 countries "
        "and before it in 1"
    )
    assert (
        "clearly sped up in the United States; it clearly slowed in the United Kingdom."
        in t["growth"]
    )
    assert "grown more alike (not robustly)" in t["spread"]
    assert t["catch_up"].startswith("Low-share countries fell further behind")
    assert "partly reshuffled" in t["ranks"]
    assert "1 pair is too close to call given past revisions" in t["ranks"]
    assert "(the United Kingdom and the United States)" in t["ranks"]


def test_chart_guards() -> None:
    with pytest.raises(ValueError, match="no rows for window"):
        decomposition_panel_spec(BASE_SUMMARY, "since_1999-01-01")
    with pytest.raises(ValueError, match="no rows for country"):
        country_levels_spec(pd.DataFrame({"country": ["US"]}), "GB")
    with pytest.raises(ValueError, match="no rows for country"):
        trend_spec(pd.DataFrame({"country": ["US"]}), "GB", "2024-01-01", REF, (1.0, 10.0))
    spec = sigma_spec(pd.DataFrame({"date": ["2020-01-05"], "sigma": [0.25]}), REF)
    assert spec["layer"][0]["data"]["values"] == [{"date": "2020-01-05", "sigma": 0.25}]
