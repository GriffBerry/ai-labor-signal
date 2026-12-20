"""Trend breaks, growth windows and the validation study, on synthetic series."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ai_labor_signal.breaks import (
    BreakError,
    block_bootstrap,
    bootstrap_break,
    candidates,
    design,
    estimate_break,
    fit,
    fitted_curve,
    prepare,
    weekly,
)
from ai_labor_signal.config import load_analysis
from ai_labor_signal.growth import growth_around
from ai_labor_signal.validation import run_study, synthetic_series, write_study
from tests.conftest import REPO_ROOT

ANALYSIS = load_analysis(REPO_ROOT / "config" / "analysis.toml")
SETTINGS = ANALYSIS.breaks


def series(
    before: float = 0.05, after: float = 0.60, seed: int = 1, noise: float = 0.03
) -> pd.Series:
    return synthetic_series(before, after, "2023-06-01", noise, 0.995, seed)


def test_ssr_shortcut_matches_least_squares() -> None:
    rng = np.random.default_rng(0)
    t = np.arange(200) / 52.0
    y = 0.3 * t + rng.normal(0, 0.1, 200)
    cand = candidates(200, 0.15)
    est = fit(y, t, cand, 1)
    ssr = [np.linalg.lstsq(design(t, t[i], 1), y, rcond=None)[1][0] for i in cand]
    assert est.tau_index == cand[int(np.argmin(ssr))]
    assert float((est.resid**2).sum()) == pytest.approx(min(ssr), rel=1e-9)


def test_point_estimate_finds_a_known_break() -> None:
    r = estimate_break("US", series(), SETTINGS, "2021-01-01", "2022-11-30")
    assert abs((pd.Timestamp(r.break_date) - pd.Timestamp("2023-06-01")).days) <= 60
    assert r.slope_after == pytest.approx(0.60, abs=0.1)
    assert r.slope_change == pytest.approx(r.slope_after - r.slope_before)
    assert r.weeks_from_reference == round(
        (pd.Timestamp(r.break_date) - pd.Timestamp("2022-11-30")).days / 7
    )
    assert r.sample_start == "2021-01-01" and r.weeks > 300


def test_noise_free_break_is_exact() -> None:
    r = estimate_break("US", series(noise=1e-9), SETTINGS, "2021-01-01", "2022-11-30")
    assert abs((pd.Timestamp(r.break_date) - pd.Timestamp("2023-06-01")).days) <= 7
    assert r.slope_before == pytest.approx(0.05, abs=1e-3)


def test_bootstrap_is_reproducible() -> None:
    _, y, t = prepare(series(), "2021-01-01", 7)
    a = bootstrap_break(y, t, 0.15, 1, 13, 49, seed=7)
    b = bootstrap_break(y, t, 0.15, 1, 13, 49, seed=7)
    assert np.array_equal(a.tau_years, b.tau_years) and np.array_equal(
        a.slope_change, b.slope_change
    )
    assert a.tau_years.shape == (49,)


def test_weekly_sampling_and_gaps() -> None:
    s = series()
    w = weekly(s, "2021-01-01", 7)
    assert w.index[0] == pd.Timestamp("2021-01-01")
    assert (w.index.to_series().diff().dropna().dt.days == 7).all()
    with pytest.raises(BreakError, match="missing days"):
        weekly(s.drop(pd.Timestamp("2021-01-08")), "2021-01-01", 7)


def test_block_bootstrap_keeps_blocks_contiguous() -> None:
    resid = np.arange(100, dtype=float)
    out = block_bootstrap(resid, 10, 50, np.random.default_rng(0))
    assert out.shape == (100, 50)
    assert (np.diff(out[:10], axis=0) == 1).all()
    with pytest.raises(BreakError, match="block length"):
        block_bootstrap(resid, 0, 5, np.random.default_rng(0))


def test_guards() -> None:
    with pytest.raises(BreakError, match="too short"):
        candidates(5, 0.4)
    with pytest.raises(BreakError, match="non-positive"):
        estimate_break("US", series() * 0, SETTINGS, "2021-01-01", "2022-11-30")


def test_fitted_curve_has_no_seasonality() -> None:
    curve = fitted_curve(series(), SETTINGS, "2021-01-01")
    assert list(curve.columns) == ["date", "share_pct", "trend_pct"]
    early = np.diff(np.log(curve["trend_pct"].to_numpy()[:50]))
    assert np.allclose(early, early[0])


def test_growth_before_and_after_reference() -> None:
    s = synthetic_series(0.2, 0.6, "2022-11-30", 1e-9, 0.995, 1)
    s = s / np.exp(0.04 * np.sin(2 * np.pi * (s.index - s.index[0]).days / 365.25))  # no season
    g = growth_around("US", s, "2022-11-30", [1, 2], [14, 28, 56], 2, 28)
    # Trailing endpoints straddle the hinge slightly, so allow a small tolerance.
    assert g.before == pytest.approx(0.2, abs=0.02)
    assert g.after == pytest.approx(0.6, abs=0.03)
    assert g.change == pytest.approx(g.after - g.before)
    assert g.before_low <= g.before <= g.before_high
    assert g.change_low <= g.change <= g.change_high
    with pytest.raises(ValueError, match="point window"):
        growth_around("US", s, "2022-11-30", [1], [28], 2, 28)


def test_validation_study_small(tmp_path: Path) -> None:
    small = replace(SETTINGS, validation=replace(SETTINGS.validation, seeds=4, bootstrap_draws=49))
    result = write_study(small, tmp_path / "v.json")
    assert json.loads((tmp_path / "v.json").read_text()) == result
    assert 0 <= result["no_break"]["false_break_rate"] <= 1
    assert result["no_break"]["expected_rate"] == pytest.approx(0.1)
    assert 0 <= result["break"]["date_interval_coverage"] <= 1
    assert result["break"]["median_error_weeks"] >= 0
    assert result["settings"]["series_per_scenario"] == 4
    assert run_study(small) == result  # deterministic
