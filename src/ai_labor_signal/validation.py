"""Check the break method on synthetic series with known answers (methodology 9c).

Two scenarios, each with many independent series:
- no break: ln(share) grows at a constant rate. Any "break" the method claims is false.
- break: growth changes on a known date. We check whether the method finds it.

For each series we record what the published method reports (the break date) and what the
bootstrap would have claimed if we had published it (a slope-change interval and a date
interval). The study's output is committed in docs/validation/break_method.json, and the site
shows it.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ai_labor_signal.breaks import DAYS_PER_YEAR, bootstrap_break, prepare
from ai_labor_signal.config import BreakSettings

STUDY_START, STUDY_END = "2019-01-01", "2026-11-30"


def synthetic_series(
    before: float,
    after: float,
    true_break: str,
    noise_sd: float,
    ar_daily: float,
    seed: int,
    start: str = STUDY_START,
    end: str = STUDY_END,
) -> pd.Series:
    """Daily share with a hinge in ln(share), an annual season and AR(1) noise (stationary
    variance noise_sd^2), shaped like Indeed's series."""
    days = pd.date_range(start, end, freq="D")
    t = (days - days[0]).days.to_numpy() / DAYS_PER_YEAR
    tb = (pd.Timestamp(true_break) - days[0]).days / DAYS_PER_YEAR
    rng = np.random.default_rng(seed)
    shocks = rng.normal(0.0, noise_sd * math.sqrt(1 - ar_daily**2), len(t))
    e = np.empty(len(t))
    e[0] = rng.normal(0.0, noise_sd)
    for i in range(1, len(t)):
        e[i] = ar_daily * e[i - 1] + shocks[i]
    ln = (
        math.log(2.0)
        + before * t
        + (after - before) * np.maximum(t - tb, 0.0)
        + 0.04 * np.sin(2 * math.pi * t)
        + e
    )
    return pd.Series(np.exp(ln), index=days)


@dataclass(frozen=True)
class ScenarioResult:
    scenario: str
    series: int
    claimed_breaks: int  # slope-change interval excludes zero
    date_interval_covers: int  # true date inside the bootstrap date interval (break only)
    median_error_weeks: float  # |estimated - true| (break only)
    p90_error_weeks: float


def _scenario(
    name: str, slopes: tuple[float, ...], settings: BreakSettings, start: str
) -> ScenarioResult:
    v = settings.validation
    alpha = (1 - v.interval) / 2
    claimed = covers = 0
    errors: list[float] = []
    for i in range(v.seeds):
        s = synthetic_series(
            slopes[0], slopes[1], v.true_break, v.noise_sd, v.noise_ar_daily, v.seed + i
        )
        dates, y, t = prepare(s, start, settings.frequency_days)
        draws = bootstrap_break(
            y,
            t,
            settings.trim,
            settings.seasonal_harmonics,
            v.block_weeks,
            v.bootstrap_draws,
            v.seed + i,
        )
        lo, hi = np.quantile(draws.slope_change, [alpha, 1 - alpha])
        claimed += not (lo <= 0 <= hi)
        true_t = (pd.Timestamp(v.true_break) - dates[0]).days / DAYS_PER_YEAR
        t_lo, t_hi = np.quantile(draws.tau_years, [alpha, 1 - alpha])
        covers += bool(t_lo <= true_t <= t_hi)
        errors.append(abs(draws.tau_hat_years - true_t) * DAYS_PER_YEAR / 7)
    is_break = slopes[0] != slopes[1]
    return ScenarioResult(
        scenario=name,
        series=v.seeds,
        claimed_breaks=claimed,
        date_interval_covers=covers if is_break else 0,
        median_error_weeks=float(np.median(errors)) if is_break else float("nan"),
        p90_error_weeks=float(np.quantile(errors, 0.9)) if is_break else float("nan"),
    )


def run_study(settings: BreakSettings) -> dict[str, Any]:
    v = settings.validation
    start = settings.sample_start
    no_break = _scenario("no_break", v.slopes_no_break, settings, start)
    with_break = _scenario("break", v.slopes_break, settings, start)
    return {
        "settings": {
            "series_per_scenario": v.seeds,
            "bootstrap_draws": v.bootstrap_draws,
            "block_weeks": v.block_weeks,
            "nominal_interval": v.interval,
            "noise_sd": v.noise_sd,
            "noise_ar_daily": v.noise_ar_daily,
            "true_break": v.true_break,
            "sample_start": start,
            "slopes_no_break": list(v.slopes_no_break),
            "slopes_break": list(v.slopes_break),
        },
        "no_break": {
            "false_break_rate": no_break.claimed_breaks / no_break.series,
            "expected_rate": round(1 - v.interval, 4),
        },
        "break": {
            "detection_rate": with_break.claimed_breaks / with_break.series,
            "date_interval_coverage": with_break.date_interval_covers / with_break.series,
            "nominal_coverage": v.interval,
            "median_error_weeks": round(with_break.median_error_weeks, 1),
            "p90_error_weeks": round(with_break.p90_error_weeks, 1),
        },
    }


def write_study(settings: BreakSettings, path: Path) -> dict[str, Any]:
    result = run_study(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=1) + "\n")
    return result
