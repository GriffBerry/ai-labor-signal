"""Growth in the AI share per year before vs. after a reference date (methodology 9b).

Windows are k x 364 days on each side, so both ends of each window share a weekday and a
season. Endpoints are mean ln(share) over trailing windows, as in the decomposition. The point
estimate and the range come from fixed settings, chosen before any result was seen.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from ai_labor_signal.decompose import log_endpoint

DAYS_PER_YEAR = 365.25


@dataclass(frozen=True)
class GrowthResult:
    country: str
    reference_date: str
    point_years: int
    before: float  # ln points per year
    before_low: float
    before_high: float
    after: float
    after_low: float
    after_high: float
    change: float
    change_low: float
    change_high: float


def growth_around(
    country: str,
    series: pd.Series,
    reference: str,
    years: Sequence[int],
    endpoint_days: Sequence[int],
    point_years: int,
    point_days: int,
) -> GrowthResult:
    s = series.sort_index()
    s.index = pd.DatetimeIndex(s.index)
    ref = date.fromisoformat(reference)
    combos: dict[tuple[int, int], tuple[float, float]] = {}
    for k in years:
        span = k * 364
        per_year = span / DAYS_PER_YEAR
        for d in endpoint_days:
            mid = log_endpoint(s, ref, d)
            before = (mid - log_endpoint(s, ref - timedelta(days=span), d)) / per_year
            after = (log_endpoint(s, ref + timedelta(days=span), d) - mid) / per_year
            combos[(k, d)] = (before, after)
    if (point_years, point_days) not in combos:
        raise ValueError("point window must be one of the configured combinations")
    b_all = [b for b, _ in combos.values()]
    a_all = [a for _, a in combos.values()]
    c_all = [a - b for b, a in combos.values()]
    b, a = combos[(point_years, point_days)]
    return GrowthResult(
        country=country,
        reference_date=reference,
        point_years=point_years,
        before=b,
        before_low=min(b_all),
        before_high=max(b_all),
        after=a,
        after_low=min(a_all),
        after_high=max(a_all),
        change=a - b,
        change_low=min(c_all),
        change_high=max(c_all),
    )
