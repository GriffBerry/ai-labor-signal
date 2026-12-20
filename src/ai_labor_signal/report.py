"""Deterministic text: the headline, three findings and the data-health badge.

Every sentence comes from a fixed template filled with numbers from the decomposition, so the
words can never say more than the numbers do. No language model writes anything here. Each
template has explicit branches for the cases where its claim would stop being true (for
example, if no country's market shrank).
"""

from __future__ import annotations

import csv
import json
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pandas as pd

from ai_labor_signal.charts import COUNTRY_NAMES
from ai_labor_signal.config import AnalysisConfig
from ai_labor_signal.ingest import read_manifest

FOCUS_COUNTRY = "US"  # the country every headline names; chosen as the largest market
REFERENCE_LABELS = {"2022-11-30": "ChatGPT's release"}
THE = {"GB", "NL", "US"}


def name(code: str) -> str:
    n = COUNTRY_NAMES.get(code, code)
    return f"the {n}" if code in THE else n


def join_names(codes: Sequence[str]) -> str:
    names = [name(c) for c in codes]
    if len(names) <= 2:
        return " and ".join(names)
    return ", ".join(names[:-1]) + ", and " + names[-1]


def lp(x: float) -> str:
    """Log points, signed, no decimals, typographic minus: 0.682 -> '+68', -0.057 -> '\u22126'."""
    v = round(100 * x)
    if v == 0:
        return "0"
    return f"+{v}" if v > 0 else f"\u2212{-v}"


def count_of(k: int, n: int) -> str:
    return f"all {n}" if k == n else f"{k} of {n}"


def pct(x: float) -> str:
    return f"{round(100 * x):d}%"


def market_share_of_rise(row: pd.Series) -> tuple[float, float, float]:
    """Fraction of the (log) rise in the AI share explained by the shrinking market, with a
    range combining the ends of the two ranges. Only meaningful when the share rose."""
    point = row["denominator_effect"] / row["share_change"]
    low = row["denominator_low"] / row["share_change_high"]
    high = (
        row["denominator_high"] / row["share_change_low"]
        if row["share_change_low"] > 0
        else math.inf
    )
    return float(point), float(low), float(high)


def _window(summary: pd.DataFrame, label: str) -> pd.DataFrame:
    w = summary[summary["window"] == label]
    if w.empty:
        raise ValueError(f"summary has no {label!r} rows")
    return w.sort_values("country")


def _reference(analysis: AnalysisConfig) -> tuple[str, str]:
    ref = analysis.reference_dates[0]
    return f"since_{ref}", REFERENCE_LABELS.get(ref, ref)


def headline(summary: pd.DataFrame, analysis: AnalysisConfig) -> str:
    label, ref_name = _reference(analysis)
    since = _window(summary, label)
    n = len(since)
    rose = since[since["share_change_low"] > 0]
    if rose.empty:
        return (
            f"Since {ref_name}, the AI share of Indeed job postings has not clearly risen "
            f"in any of the {n} countries tracked."
        )
    half = rose[rose["denominator_effect"] >= 0.5 * rose["share_change"]]
    first = (
        f"Since {ref_name}, the AI share of Indeed job postings has risen in "
        f"{count_of(len(rose), n)} countries tracked."
    )
    if half.empty:
        second = "In none of them does a shrinking job market explain half of that rise"
    else:
        second = (
            f"In {len(half)} of them ({join_names(list(half['country']))}), a shrinking job "
            "market explains at least half of that rise"
        )
    focus = rose[rose["country"] == FOCUS_COUNTRY]
    if focus.empty:
        return f"{first} {second}."
    f_row = focus.iloc[0]
    if f_row["denominator_effect"] > 0:
        point, _, _ = market_share_of_rise(f_row)
        tail = f"; in {name(FOCUS_COUNTRY)} it explains about {pct(point)}."
    else:
        tail = (
            f"; in {name(FOCUS_COUNTRY)} the job market grew, so AI postings rose faster "
            "than the share."
        )
    return f"{first} {second}{tail}"


def finding_past_year(summary: pd.DataFrame) -> str:
    yoy = _window(summary, "yoy")
    n = len(yoy)
    rose = yoy[yoy["share_change"] > 0]
    led = rose[rose["numerator_effect"] > rose["denominator_effect"]]
    end = yoy["end_date"].iloc[0]
    text = (
        f"Over the past year (to {end}), growth in AI postings did more than the job market "
        f"to move the AI share in {count_of(len(led), n)} countries."
    )
    focus = yoy[yoy["country"] == FOCUS_COUNTRY]
    if not focus.empty:
        r = focus.iloc[0]
        text += (
            f" In {name(FOCUS_COUNTRY)}, implied AI postings changed by "
            f"{lp(r['numerator_effect'])} log points (range {lp(r['numerator_low'])} to "
            f"{lp(r['numerator_high'])})."
        )
    return text


def finding_market(summary: pd.DataFrame, analysis: AnalysisConfig) -> str:
    label, ref_name = _reference(analysis)
    since = _window(summary, label)
    shrank = since[(since["share_change"] > 0) & (since["denominator_effect"] > 0)]
    if shrank.empty:
        return f"Since {ref_name}, no country's overall job market shrank on Indeed."
    # The country whose overall market shrank the most (largest denominator effect).
    top = shrank.iloc[int(shrank["denominator_effect"].to_numpy().argmax())]
    point, low, high = market_share_of_rise(top)
    fell = 1 - math.exp(-float(top["denominator_effect"]))
    high_text = "more" if math.isinf(high) else pct(high)
    return (
        f"The job market shrank most in {name(str(top['country']))}: all postings fell "
        f"{pct(fell)} between {top['start_date']} and {top['end_date']}, which explains about "
        f"{pct(point)} of the rise in its AI share (range {pct(low)} to {high_text})."
    )


def finding_uncertainty(summary: pd.DataFrame, analysis: AnalysisConfig) -> str:
    label, ref_name = _reference(analysis)
    since = _window(summary, label)
    unclear = since[(since["numerator_low"] <= 0) & (since["numerator_high"] >= 0)]
    if not unclear.empty:
        r = unclear.iloc[0]
        others = len(unclear) - 1
        more = f" ({others} other countr{'y' if others == 1 else 'ies'} too)" if others else ""
        return (
            f"In {name(str(r['country']))}{more}, the data can't tell whether AI postings grew at "
            f"all since {ref_name}: the range runs from {lp(r['numerator_low'])} to "
            f"{lp(r['numerator_high'])} log points."
        )
    width = since["numerator_high"] - since["numerator_low"]
    r = since.iloc[int(width.to_numpy().argmax())]
    return (
        f"Uncertainty is widest in {name(str(r['country']))}: its AI-postings effect since "
        f"{ref_name} ranges from {lp(r['numerator_low'])} to {lp(r['numerator_high'])} log "
        "points, mostly because of past data revisions."
    )


def findings(summary: pd.DataFrame, analysis: AnalysisConfig) -> list[str]:
    return [
        finding_past_year(summary),
        finding_market(summary, analysis),
        finding_uncertainty(summary, analysis),
    ]


def health(data_dir: Path, data_through: str, analysis: AnalysisConfig) -> dict[str, Any]:
    """Data-health facts for the badge, read from files the pipeline writes."""
    validation_path = data_dir / "reports" / "validation.json"
    files_total = files_ok = 0
    checks_ok = False
    if validation_path.exists():
        v = json.loads(validation_path.read_text())
        files_total = len(v["files"])
        files_ok = sum(1 for f in v["files"] if f["ok"])
        checks_ok = bool(v["ok"])
    manifest = read_manifest(data_dir / "manifest.csv")
    last_refreshed = max((r.fetched_at[:10] for r in manifest), default="unknown")

    release: dict[str, Any] | None = None
    log_path = data_dir / "revision_log.csv"
    if log_path.exists():
        with log_path.open(newline="") as fh:
            ai_rows = [r for r in csv.DictReader(fh) if r["source"] == "ai_share"]
        if ai_rows:
            last = max(ai_rows, key=lambda r: r["new_committed_at"])
            release = {
                "date": last["new_committed_at"][:10],
                "rows_revised": int(last["rows_changed"]),
                "alert_rows": int(last["n_alerts"]),
            }

    status = "passed" if checks_ok else "FAILED"
    badge = f"Data checks {status} ({files_ok}/{files_total} files)"
    revisions = ""
    if release is not None:
        rev = analysis.revisions
        revisions = (
            f"Latest AI-share release ({release['date']}) revised {release['rows_revised']:,} "
            f"values; {release['alert_rows']:,} values older than {rev.min_age_days} days moved "
            f"by more than {rev.ai_share_alert_pp} pp."
        )
    return {
        "checks_ok": checks_ok,
        "files_total": files_total,
        "files_ok": files_ok,
        "last_refreshed": last_refreshed,
        "data_through": data_through,
        "latest_ai_release": release,
        "badge": badge,
        "revisions": revisions,
    }


def build_report(summary: pd.DataFrame, analysis: AnalysisConfig, data_dir: Path) -> dict[str, Any]:
    data_through = str(summary["end_date"].max())
    return {
        "headline": headline(summary, analysis),
        "findings": findings(summary, analysis),
        "health": health(data_dir, data_through, analysis),
    }


def _signed2(x: float) -> str:
    return f"{x:+.2f}".replace("-", "\u2212")


def trends_text(
    summary: dict[str, Any],
    breaks: pd.DataFrame,
    growth: pd.DataFrame,
    study: dict[str, Any] | None,
    analysis: AnalysisConfig,
) -> dict[str, Any]:
    """Deterministic sentences for the Trends page (Tier 2)."""
    _, ref_name = _reference(analysis)
    primary = breaks[breaks["sample"] == "primary"].sort_values("country")
    sens = breaks[breaks["sample"] == "sensitivity"].set_index("country")
    n = len(primary)
    after = primary[primary["weeks_from_reference"] > 0]
    weeks = primary["weeks_from_reference"]
    shift = max(
        abs((pd.Timestamp(sens.loc[c, "break_date"]) - pd.Timestamp(d)).days) // 7
        for c, d in zip(primary["country"], primary["break_date"], strict=True)
        if c in sens.index
    )
    before = primary[primary["weeks_from_reference"] < 0]
    if len(after) == n:
        lead = f"In all {n} countries the AI-share trend bent most after {ref_name}"
    elif len(before) == n:
        lead = f"In all {n} countries the AI-share trend bent most before {ref_name}"
    else:
        lead = (
            f"The AI-share trend bent most after {ref_name} in {len(after)} of {n} countries "
            f"and before it in {len(before)}"
        )
    med = int(weeks.median())
    bends = (
        f"{lead}, between {primary['break_date'].min()} and {primary['break_date'].max()} "
        f"(median {abs(med)} weeks {'after' if med >= 0 else 'before'}). Starting the sample in "
        f"2019 instead of 2021 moves these dates by up to {shift} weeks, so treat them as "
        "approximate."
    )

    up = growth[growth["change_low"] > 0]["country"].tolist()
    down = growth[growth["change_high"] < 0]["country"].tolist()
    unclear = [c for c in growth["country"] if c not in up and c not in down]
    k = analysis.growth.point_years
    parts = []
    if up:
        parts.append(f"clearly sped up in {join_names(up)}")
    if down:
        parts.append(f"clearly slowed in {join_names(down)}")
    if unclear:
        parts.append(f"can't be told apart from no change in {join_names(unclear)}")
    growth_text = (
        f"Comparing growth in the AI share over the {k} years after {ref_name} with the {k} "
        f"years before: it {'; it '.join(parts)}."
    )

    sig = summary["sigma"]
    ref_date, latest = summary["reference_date"], summary["latest"]
    s0, s1 = sig[ref_date], sig[latest]
    apart = s1["value"] > s0["value"]
    robust = (s1["low"] > s0["high"]) if apart else (s1["high"] < s0["low"])
    direction = "grown apart" if apart else "grown more alike"
    spread = (
        f"Countries' AI shares have {direction}{'' if robust else ' (not robustly)'}: the spread "
        f"(SD of ln share) went from {s0['value']:.2f} on {ref_date} to {s1['value']:.2f} on "
        f"{latest}; dropping any one country leaves it between {s1['low']:.2f} and "
        f"{s1['high']:.2f}."
    )
    b = summary["beta"]
    if b["low"] < 0 < b["high"] or b["low"] <= 0 <= b["high"]:
        catch_up = (
            f"Low-share countries did not reliably catch up: the catch-up slope is "
            f"{_signed2(b['value'])}, but dropping one country moves it anywhere from "
            f"{_signed2(b['low'])} to {_signed2(b['high'])}."
        )
    else:
        verb = "caught up" if b["value"] < 0 else "fell further behind"
        catch_up = (
            f"Low-share countries {verb}: the catch-up slope is {_signed2(b['value'])} "
            f"({_signed2(b['low'])} to {_signed2(b['high'])} dropping one country at a time)."
        )

    tau = summary["kendall_tau"][f"{ref_date}→{latest}"]
    top = min(summary["ranks"][latest], key=lambda c: summary["ranks"][latest][c])
    ties = summary["ties_latest"]
    stability = (
        "stayed similar" if tau >= 0.6 else ("partly reshuffled" if tau >= 0.2 else "reshuffled")
    )
    ranks_text = (
        f"The country ranking {stability} since {ref_name}: Kendall's tau between the "
        f"{ref_date} and {latest} rankings is {_signed2(tau)} (1 = same order). "
        f"{name(top)[0].upper() + name(top)[1:]} now ranks first."
    )
    if ties:
        pairs = "; ".join(f"{name(a)} and {name(b2)}" for a, b2 in ties)
        many = len(ties) > 1
        ranks_text += (
            f" {len(ties)} pair{'s are' if many else ' is'} too close to call given past "
            f"revisions ({pairs})."
        )

    method = None
    if study is not None:
        nb, br = study["no_break"], study["break"]
        method = (
            f"Tested on {study['settings']['series_per_scenario']} synthetic series with known "
            f"answers, the planned bootstrap claimed a break in {pct(nb['false_break_rate'])} of "
            f"series that had none (it should be about {pct(nb['expected_rate'])}), and its 90% "
            f"date intervals covered the true date only {pct(br['date_interval_coverage'])} of the "
            f"time. When the true trend has one clean bend, the break date itself was off by a "
            f"median of {br['median_error_weeks']} weeks; real series are less tidy, as the "
            "sample-start check above shows. So we publish break dates without intervals or "
            "significance claims."
        )
    return {
        "bends": bends,
        "growth": growth_text,
        "spread": spread,
        "catch_up": catch_up,
        "ranks": ranks_text,
        "method": method,
    }
