"""Are countries' AI shares converging? Sigma and beta convergence, plus rank stability.

With only nine countries, conventional standard errors mean little, so ranges are
leave-one-country-out: recompute without each country in turn and report the min and max.
That shows whether any single country (Canada is the obvious suspect) drives the result.
"""

from __future__ import annotations

import itertools
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from ai_labor_signal.breaks import weekly
from ai_labor_signal.decompose import log_endpoint


def _series(daily: pd.DataFrame, country: str) -> pd.Series:
    c = daily[daily["country"] == country]
    s = c.set_index("date")["ai_share_pct"].astype(float)
    s.index = pd.DatetimeIndex(s.index)
    return s.sort_index()


def endpoint_levels(daily: pd.DataFrame, anchor: date, days: int) -> pd.Series:
    """Mean ln(share) over the `days` days ending on `anchor`, per country."""
    countries = sorted(daily["country"].unique())
    return pd.Series(
        {c: log_endpoint(_series(daily, c), anchor, days) for c in countries}, name="ln_share"
    )


def sigma_weekly(daily: pd.DataFrame, start: str, step_days: int) -> pd.Series:
    """Cross-country standard deviation of ln(share) on every `step_days`-th day."""
    panel = pd.DataFrame(
        {
            c: np.log(weekly(_series(daily, c), start, step_days))
            for c in sorted(daily["country"].unique())
        }
    ).dropna()
    return panel.std(axis=1, ddof=0).rename("sigma")


@dataclass(frozen=True)
class Ranged:
    value: float
    low: float
    high: float


def sigma_at(levels: pd.Series) -> Ranged:
    loo = [float(levels.drop(c).std(ddof=0)) for c in levels.index]
    return Ranged(float(levels.std(ddof=0)), min(loo), max(loo))


def _slope(x: pd.Series, y: pd.Series) -> float:
    xc = x - x.mean()
    denom = float((xc * xc).sum())
    return float((xc * (y - y.mean())).sum() / denom) if denom > 0 else float("nan")


def beta(start_levels: pd.Series, end_levels: pd.Series) -> Ranged:
    """OLS slope of growth (end - start ln share) on the starting ln share."""
    growth = end_levels - start_levels
    loo = [_slope(start_levels.drop(c), growth.drop(c)) for c in start_levels.index]
    return Ranged(_slope(start_levels, growth), min(loo), max(loo))


def ranks(levels: pd.Series) -> pd.Series:
    """1 = highest share. Exact ties share the lower rank number."""
    return levels.rank(ascending=False, method="min").astype(int)


def kendall_tau_b(x: Sequence[float], y: Sequence[float]) -> float:
    """Kendall's tau-b between two orderings (handles ties)."""
    concordant = discordant = ties_x = ties_y = 0
    for i, j in itertools.combinations(range(len(x)), 2):
        dx = np.sign(x[i] - x[j])
        dy = np.sign(y[i] - y[j])
        if dx == 0 and dy == 0:
            continue
        if dx == 0:
            ties_x += 1
        elif dy == 0:
            ties_y += 1
        elif dx == dy:
            concordant += 1
        else:
            discordant += 1
    denom = np.sqrt((concordant + discordant + ties_x) * (concordant + discordant + ties_y))
    return float((concordant - discordant) / denom) if denom else float("nan")


def statistical_ties(levels: pd.Series, allowance: Mapping[str, float]) -> list[tuple[str, str]]:
    """Pairs whose ln-share gap is smaller than their combined revision allowances."""
    out = []
    for a, b in itertools.combinations(sorted(levels.index), 2):
        if abs(levels[a] - levels[b]) < allowance.get(a, 0.0) + allowance.get(b, 0.0):
            out.append((a, b))
    return out
