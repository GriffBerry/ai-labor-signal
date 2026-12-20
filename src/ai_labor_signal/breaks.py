"""One trend break per country: a continuous hinge in ln(share).

    ln s_t = a + b*t + c*max(t - tau, 0) + sum_k (d_k sin(2 pi k t) + e_k cos(2 pi k t))

t is in years. b is the growth rate before tau, b + c after. tau is chosen by least squares
over weekly candidates (trimmed at both ends) and reported only as "when growth bent most".
The moving-block bootstrap below is kept for the validation study (validation.py), which shows
its intervals are overconfident on data like this, so they are not published (methodology 9c).

Speed: for each candidate tau the design matrix X_tau is fixed, so with X_tau = Q R,
SSR(y) = |y|^2 - |Q'y|^2. One matrix product per candidate scores all bootstrap draws at
once (about 220 candidates x 999 draws per country, in well under a second).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

import numpy as np
import numpy.typing as npt
import pandas as pd

from ai_labor_signal.config import BreakSettings

Array = npt.NDArray[np.float64]
DAYS_PER_YEAR = 365.25


class BreakError(ValueError):
    pass


def weekly(series: pd.Series, start: str, step_days: int) -> pd.Series:
    """Every `step_days`-th day from `start` (inclusive). With a 7-day trailing average and a
    7-day step, the points are non-overlapping weekly averages. Gaps are an error."""
    s = series.sort_index()
    s.index = pd.DatetimeIndex(s.index)
    begin = max(pd.Timestamp(start), s.index.min())
    idx = pd.date_range(begin, s.index.max(), freq=f"{step_days}D")
    out = s.reindex(idx)
    if out.isna().any():
        raise BreakError("missing days in the weekly sample")
    return out


def design(t: Array, tau: float, harmonics: int) -> Array:
    cols = [np.ones_like(t), t, np.maximum(t - tau, 0.0)]
    for k in range(1, harmonics + 1):
        cols += [np.sin(2 * math.pi * k * t), np.cos(2 * math.pi * k * t)]
    return np.column_stack(cols)


def candidates(n: int, trim: float) -> range:
    lo = math.ceil(trim * n)
    hi = n - lo
    if hi - lo < 2:
        raise BreakError("sample too short for the trimmed candidate range")
    return range(lo, hi)


@dataclass(frozen=True)
class Fit:
    tau_index: int
    beta: Array  # a, b, c, seasonal terms
    fitted: Array
    resid: Array


def _factor(t: Array, cand: range, harmonics: int) -> list[tuple[Array, Array]]:
    out = []
    for i in cand:
        q, r = np.linalg.qr(design(t, float(t[i]), harmonics))
        out.append((q, r))
    return out


def _best(y: Array, factors: list[tuple[Array, Array]]) -> tuple[npt.NDArray[np.int64], Array]:
    """For each column of y (n x B): index into `factors` of the best tau, and its SSR."""
    total = (y * y).sum(axis=0)
    ssr = np.stack([total - ((q.T @ y) ** 2).sum(axis=0) for q, _ in factors])
    return np.argmin(ssr, axis=0), ssr.min(axis=0)


def fit(y: Array, t: Array, cand: range, harmonics: int) -> Fit:
    factors = _factor(t, cand, harmonics)
    best, _ = _best(y[:, None], factors)
    j = int(best[0])
    q, r = factors[j]
    beta: Array = np.linalg.solve(r, q.T @ y)
    fitted = design(t, float(t[cand[j]]), harmonics) @ beta
    return Fit(cand[j], beta, fitted, y - fitted)


def block_bootstrap(resid: Array, block: int, draws: int, rng: np.random.Generator) -> Array:
    """n x draws matrix of residuals resampled in contiguous blocks (moving-block bootstrap)."""
    n = len(resid)
    if block < 1 or block > n:
        raise BreakError("block length must be between 1 and the sample size")
    blocks = math.ceil(n / block)
    starts = rng.integers(0, n - block + 1, size=(blocks, draws))
    offsets = np.arange(block)
    idx = (starts[:, None, :] + offsets[None, :, None]).reshape(blocks * block, draws)[:n]
    out: Array = resid[idx]
    return out


def prepare(series: pd.Series, start: str, step_days: int) -> tuple[pd.DatetimeIndex, Array, Array]:
    """Weekly dates, ln(share) and time in years from the first week."""
    w = weekly(series, start, step_days)
    if (w <= 0).any():
        raise BreakError("non-positive shares")
    dates = pd.DatetimeIndex(w.index)
    y = np.log(w.to_numpy(dtype=float))
    t = np.asarray((dates - dates[0]).days, dtype=float) / DAYS_PER_YEAR
    return dates, y, t


@dataclass(frozen=True)
class BreakResult:
    country: str
    sample_start: str
    sample_end: str
    weeks: int
    break_date: str
    slope_before: float  # ln points per year
    slope_after: float
    slope_change: float
    reference_date: str
    weeks_from_reference: int


def estimate_break(
    country: str, series: pd.Series, settings: BreakSettings, sample_start: str, reference: str
) -> BreakResult:
    dates, y, t = prepare(series, sample_start, settings.frequency_days)
    est = fit(y, t, candidates(len(y), settings.trim), settings.seasonal_harmonics)
    break_day = dates[est.tau_index].date()
    ref = date.fromisoformat(reference)
    return BreakResult(
        country=country,
        sample_start=dates[0].date().isoformat(),
        sample_end=dates[-1].date().isoformat(),
        weeks=len(y),
        break_date=break_day.isoformat(),
        slope_before=float(est.beta[1]),
        slope_after=float(est.beta[1] + est.beta[2]),
        slope_change=float(est.beta[2]),
        reference_date=reference,
        weeks_from_reference=round((break_day - ref).days / 7),
    )


@dataclass(frozen=True)
class BootstrapDraws:
    tau_years: Array  # bootstrap break dates, years from the first week
    slope_change: Array
    tau_hat_years: float


def bootstrap_break(
    y: Array,
    t: Array,
    trim: float,
    harmonics: int,
    block: int,
    draws: int,
    seed: int,
) -> BootstrapDraws:
    """Moving-block residual bootstrap of the hinge fit (validation study only)."""
    cand = candidates(len(y), trim)
    est = fit(y, t, cand, harmonics)
    rng = np.random.default_rng(seed)
    y_star = est.fitted[:, None] + block_bootstrap(est.resid, block, draws, rng)
    factors = _factor(t, cand, harmonics)
    best, _ = _best(y_star, factors)
    change = np.empty(draws)
    for j in np.unique(best):
        cols = np.flatnonzero(best == j)
        q, r = factors[int(j)]
        change[cols] = np.linalg.solve(r, q.T @ y_star[:, cols])[2]
    return BootstrapDraws(t[np.array(cand)[best]], change, float(t[est.tau_index]))


def fitted_curve(series: pd.Series, settings: BreakSettings, sample_start: str) -> pd.DataFrame:
    """Weekly ln-share points and the fitted hinge (seasonal terms removed), for charts."""
    dates, y, t = prepare(series, sample_start, settings.frequency_days)
    est = fit(y, t, candidates(len(y), settings.trim), settings.seasonal_harmonics)
    trend = design(t, float(t[est.tau_index]), 0) @ est.beta[:3]
    return pd.DataFrame({"date": dates, "share_pct": np.exp(y), "trend_pct": np.exp(trend)})
