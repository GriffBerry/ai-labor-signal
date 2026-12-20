"""Split each country's change in AI share into a numerator and a denominator effect.

The AI share is s = A / T (AI postings over all postings). Taking logs turns the ratio into a
difference, ln s = ln A - ln T, so over any comparison

    change in ln s  =  change in ln A  -  change in ln T
    (share change)     (numerator)        (minus the denominator effect)

and the two effects add up to the share change exactly. Nothing is left to allocate.

Indeed doesn't publish A. Because s is a raw ratio and T is indexed (100 = 2020-02-01),
s x T is proportional to A, so the implied AI index s x T / (s0 x T0) x 100 follows AI postings
(ADR-0003). The scale factor cancels in every change, so it never matters.

Each endpoint is the mean of ln(value) over a trailing window (a geometric mean). Averaging
logs is linear, so the identity above still holds exactly after smoothing.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

from ai_labor_signal.config import AnalysisConfig

SHARE, TOTAL = "ai_share_pct", "total_index_nsa"


class DecompositionError(ValueError):
    pass


@dataclass(frozen=True)
class Window:
    label: str
    start: date
    end: date


def comparison_windows(
    latest: date, step_days: int, reference_dates: Sequence[str]
) -> list[Window]:
    """Year over year, plus one window per reference date.

    A reference window starts a whole number of `step_days` (364 = 52 weeks) before `latest`,
    choosing the number that lands closest to the reference date. Both ends then fall on the
    same weekday and in the same season, so seasonal factors cancel.
    """
    windows = [Window("yoy", latest - timedelta(days=step_days), latest)]
    for ref in reference_dates:
        r = date.fromisoformat(ref)
        steps = max(1, round((latest - r).days / step_days))
        windows.append(Window(f"since_{ref}", latest - timedelta(days=steps * step_days), latest))
    return windows


def _daily(country_df: pd.DataFrame, column: str) -> pd.Series:
    s = country_df.set_index("date")[column].astype(float)
    s.index = pd.DatetimeIndex(s.index)
    return s.sort_index()


def log_endpoint(series: pd.Series, end: date, days: int) -> float:
    """Mean of ln(value) over the `days` days ending on `end` (inclusive). Every day required."""
    idx = pd.date_range(end=pd.Timestamp(end), periods=days, freq="D")
    vals = series.reindex(idx)
    if vals.isna().any():
        raise DecompositionError(f"missing days in the {days}-day window ending {end}")
    if (vals <= 0).any():
        raise DecompositionError(f"non-positive values in the window ending {end}")
    return float(np.log(vals.to_numpy()).mean())


def implied_ai_index(country_df: pd.DataFrame, base_date: str) -> pd.Series:
    """s x T rescaled to 100 on the base date: an index of AI postings (ADR-0003)."""
    level = _daily(country_df, SHARE) * _daily(country_df, TOTAL)
    base = pd.Timestamp(base_date)
    if base not in level.index:
        raise DecompositionError(f"base date {base_date} missing")
    return 100.0 * level / float(level.loc[base])


@dataclass(frozen=True)
class Split:
    share_start_pct: float
    share_end_pct: float
    share_change: float  # change in ln(share)
    numerator_effect: float  # change in ln(AI postings)
    denominator_effect: float  # minus the change in ln(all postings)


def split(country_df: pd.DataFrame, window: Window, endpoint_days: int) -> Split:
    s, t = _daily(country_df, SHARE), _daily(country_df, TOTAL)
    ls0, ls1 = (
        log_endpoint(s, window.start, endpoint_days),
        log_endpoint(s, window.end, endpoint_days),
    )
    lt0, lt1 = (
        log_endpoint(t, window.start, endpoint_days),
        log_endpoint(t, window.end, endpoint_days),
    )
    d_share, d_total = ls1 - ls0, lt1 - lt0
    return Split(
        share_start_pct=float(np.exp(ls0)),
        share_end_pct=float(np.exp(ls1)),
        share_change=d_share,
        numerator_effect=d_share + d_total,
        denominator_effect=-d_total,
    )


def revision_allowance(vintages: Sequence[pd.DataFrame], endpoint_days: int) -> dict[str, float]:
    """Per country, the largest change a later release made to an earlier release's final
    endpoint (mean of ln share over its last `endpoint_days` days). Vintages: oldest first,
    columns date, jobcountry, AI_share_postings."""
    out: dict[str, float] = {}
    for old, new in itertools.pairwise(vintages):
        end = pd.Timestamp(old["date"].max()).date()
        for country, old_c in old.groupby("jobcountry"):
            new_c = new[new["jobcountry"] == country]
            if new_c.empty:
                continue
            o = log_endpoint(_series(old_c), end, endpoint_days)
            n = log_endpoint(_series(new_c), end, endpoint_days)
            key = str(country)
            out[key] = max(out.get(key, 0.0), abs(n - o))
    return out


def _series(v: pd.DataFrame) -> pd.Series:
    s = v.set_index("date")["AI_share_postings"].astype(float)
    s.index = pd.DatetimeIndex(s.index)
    return s.sort_index()


SUMMARY_COLUMNS = [
    "country", "window", "start_date", "end_date", "share_start_pct", "share_end_pct",
    "share_change", "share_change_low", "share_change_high",
    "numerator_effect", "numerator_low", "numerator_high",
    "denominator_effect", "denominator_low", "denominator_high",
    "revision_allowance", "revision_history_releases",
]  # fmt: skip


def decompose(
    mart: pd.DataFrame,
    analysis: AnalysisConfig,
    allowance: dict[str, float],
    history_releases: int,
) -> pd.DataFrame:
    """One row per (country, window): point estimate at the configured endpoint window, plus a
    range = min/max across the sensitivity windows, widened by the revision allowance.

    Revisions move the share (and so the implied numerator), not the total index, so the
    allowance widens the share change and numerator effect only.
    """
    sizes = tuple(analysis.endpoint_window_sensitivity_days)
    if analysis.endpoint_window_days not in sizes:
        raise DecompositionError("endpoint_window_days must be one of the sensitivity windows")
    latest = min(pd.Timestamp(g["date"].max()).date() for _, g in mart.groupby("country"))
    windows = comparison_windows(latest, analysis.yoy_lag_days, analysis.reference_dates)

    rows = []
    for country, cdf in mart.groupby("country", sort=True):
        delta = allowance.get(str(country), 0.0)
        for w in windows:
            splits = {d: split(cdf, w, d) for d in sizes}
            point = splits[analysis.endpoint_window_days]
            sc = [x.share_change for x in splits.values()]
            ne = [x.numerator_effect for x in splits.values()]
            de = [x.denominator_effect for x in splits.values()]
            rows.append(
                {
                    "country": country,
                    "window": w.label,
                    "start_date": w.start.isoformat(),
                    "end_date": w.end.isoformat(),
                    **{k: v for k, v in asdict(point).items()},
                    "share_change_low": min(sc) - delta,
                    "share_change_high": max(sc) + delta,
                    "numerator_low": min(ne) - delta,
                    "numerator_high": max(ne) + delta,
                    "denominator_low": min(de),
                    "denominator_high": max(de),
                    "revision_allowance": delta,
                    "revision_history_releases": history_releases,
                }
            )
    return pd.DataFrame(rows, columns=SUMMARY_COLUMNS)


DAILY_COLUMNS = [
    "date", "country", "share_change", "numerator_effect", "denominator_effect", "implied_ai_index",
]  # fmt: skip


def rolling_yoy(
    mart: pd.DataFrame, lag_days: int, endpoint_days: int, base_date: str
) -> pd.DataFrame:
    """Daily year-over-year split per country (same endpoint smoothing as `split`)."""
    frames = []
    for country, cdf in mart.groupby("country", sort=True):
        s, t = _daily(cdf, SHARE), _daily(cdf, TOTAL)
        full = pd.date_range(s.index.min(), s.index.max(), freq="D")
        ls = np.log(s.reindex(full)).rolling(endpoint_days, min_periods=endpoint_days).mean()
        lt = np.log(t.reindex(full)).rolling(endpoint_days, min_periods=endpoint_days).mean()
        d_share = ls - ls.shift(lag_days)
        d_total = lt - lt.shift(lag_days)
        frame = pd.DataFrame(
            {
                "date": full,
                "country": country,
                "share_change": d_share.to_numpy(),
                "numerator_effect": (d_share + d_total).to_numpy(),
                "denominator_effect": (-d_total).to_numpy(),
                "implied_ai_index": implied_ai_index(cdf, base_date).reindex(full).to_numpy(),
            }
        )
        frames.append(frame.dropna(subset=["share_change"]))
    return pd.concat(frames, ignore_index=True)[DAILY_COLUMNS]


LEVEL_COLUMNS = ["date", "country", "implied_ai_index", "total_index_nsa"]


def weekly_levels(mart: pd.DataFrame, base_date: str) -> pd.DataFrame:
    """Implied AI index and total index every 7th day from the base date, plus each
    country's latest day: small enough to embed in a web page."""
    base = pd.Timestamp(base_date)
    frames = []
    for country, cdf in mart.groupby("country", sort=True):
        ai = implied_ai_index(cdf, base_date)
        total = _daily(cdf, TOTAL)
        idx = pd.DatetimeIndex(ai.index)
        keep = ((idx - base).days % 7 == 0) | (idx == idx.max())
        frames.append(
            pd.DataFrame(
                {
                    "date": idx[keep],
                    "country": country,
                    "implied_ai_index": ai.to_numpy()[keep],
                    "total_index_nsa": total.reindex(idx[keep]).to_numpy(),
                }
            )
        )
    return pd.concat(frames, ignore_index=True)[LEVEL_COLUMNS]
