from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd
import pytest

from ai_labor_signal.convergence import (
    beta,
    endpoint_levels,
    kendall_tau_b,
    ranks,
    sigma_at,
    sigma_weekly,
    statistical_ties,
)


def daily(
    levels: dict[str, tuple[float, float]], start: str = "2020-01-01", end: str = "2022-12-31"
) -> pd.DataFrame:
    """Each country's share moves log-linearly from levels[c][0] to levels[c][1] (percent)."""
    days = pd.date_range(start, end, freq="D")
    frac = np.linspace(0, 1, len(days))
    frames = [
        pd.DataFrame(
            {
                "date": days,
                "country": c,
                "ai_share_pct": np.exp(np.log(a) + frac * (np.log(b) - np.log(a))),
            }
        )
        for c, (a, b) in levels.items()
    ]
    return pd.concat(frames, ignore_index=True)


CONVERGING = daily({"US": (1.0, 4.0), "GB": (2.0, 4.0), "DE": (4.0, 4.0)})


def test_sigma_falls_when_countries_converge() -> None:
    s = sigma_weekly(CONVERGING, "2020-01-01", 7)
    assert s.iloc[0] > s.iloc[-1] and s.iloc[-1] == pytest.approx(0.0, abs=0.01)
    assert (s.index.to_series().diff().dropna().dt.days == 7).all()


def test_beta_negative_when_laggards_catch_up() -> None:
    start = endpoint_levels(CONVERGING, date(2020, 1, 28), 28)
    end = endpoint_levels(CONVERGING, date(2022, 12, 31), 28)
    b = beta(start, end)
    assert b.value == pytest.approx(-1.0, abs=0.05)  # growth exactly offsets the starting gap
    assert b.low <= b.value <= b.high


def test_sigma_leave_one_out_range() -> None:
    levels = pd.Series({"US": math.log(1), "GB": math.log(2), "DE": math.log(4), "FR": math.log(8)})
    r = sigma_at(levels)
    assert r.value == pytest.approx(float(levels.std(ddof=0)))
    assert r.low < r.value < r.high or r.low <= r.value <= r.high


def test_ranks_and_kendall() -> None:
    levels = pd.Series({"US": 3.0, "GB": 1.0, "DE": 2.0})
    assert ranks(levels).to_dict() == {"US": 1, "GB": 3, "DE": 2}
    assert kendall_tau_b([1, 2, 3, 4], [1, 2, 3, 4]) == pytest.approx(1.0)
    assert kendall_tau_b([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    assert kendall_tau_b([1, 2, 3], [1, 3, 2]) == pytest.approx(1 / 3)
    assert kendall_tau_b([1, 1, 2], [1, 2, 3]) == pytest.approx(2 / math.sqrt(6))  # tie in x
    assert kendall_tau_b([1, 2, 3], [5, 5, 6]) == pytest.approx(2 / math.sqrt(6))  # tie in y
    assert kendall_tau_b([1, 1], [2, 2]) != kendall_tau_b([1, 1], [2, 2])  # nan: no information


def test_statistical_ties() -> None:
    levels = pd.Series({"US": 2.00, "GB": 2.05, "DE": 3.0})
    assert statistical_ties(levels, {"US": 0.03, "GB": 0.03}) == [("GB", "US")]
    assert statistical_ties(levels, {}) == []
