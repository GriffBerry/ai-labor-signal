"""Compare two releases of the same upstream file and summarize what was revised (ADR-0006).

Analogy: like `git diff` for a spreadsheet, keyed by (date, country) instead of line number,
with a noise floor so rounding-level changes don't count as revisions.
"""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass, fields
from pathlib import Path

import pandas as pd

from ai_labor_signal.config import RevisionSettings

INDEX_VALUES = ("indeed_job_postings_index_SA", "indeed_job_postings_index_NSA")


@dataclass(frozen=True)
class DiffSpec:
    keys: tuple[str, ...]
    values: tuple[str, ...]
    noise: float  # |change| at or below this is noise
    alert: float  # |change| above this, on old enough data, opens an issue


def spec_for(source: str, s: RevisionSettings) -> DiffSpec:
    if source == "ai_share":
        return DiffSpec(
            ("date", "jobcountry"),
            ("AI_share_postings",),
            s.ai_share_noise_floor_pp,
            s.ai_share_alert_pp,
        )
    if source == "postings_index":
        return DiffSpec(
            ("date", "variable"), INDEX_VALUES, s.index_noise_floor_points, s.index_alert_points
        )
    if source == "sector_index":
        return DiffSpec(
            ("date", "variable", "display_name"),
            ("indeed_job_postings_index",),
            s.index_noise_floor_points,
            s.index_alert_points,
        )
    raise ValueError(f"no diff spec for source {source!r}")


@dataclass(frozen=True)
class RevisionResult:
    release_end: str
    rows_compared: int
    rows_added: int
    rows_removed: int
    rows_changed: int
    max_abs_change: float
    max_change_at: str
    n_alerts: int
    alerts: pd.DataFrame  # key columns + column, old, new, change, reason


def _key_str(row: pd.Series, keys: tuple[str, ...]) -> str:
    parts = []
    for k in keys:
        v = row[k]
        parts.append(v.strftime("%Y-%m-%d") if isinstance(v, pd.Timestamp) else str(v))
    return " ".join(parts)


def diff_releases(
    old: pd.DataFrame, new: pd.DataFrame, spec: DiffSpec, min_age_days: int
) -> RevisionResult:
    """Diff two validated frames (dates already parsed)."""
    keys = list(spec.keys)
    merged = old[keys + list(spec.values)].merge(
        new[keys + list(spec.values)],
        on=keys,
        how="outer",
        suffixes=("_old", "_new"),
        indicator=True,
    )
    release_end = new["date"].max()
    cutoff = release_end - pd.Timedelta(days=min_age_days)
    both = merged[merged["_merge"] == "both"].copy()
    removed = merged[merged["_merge"] == "left_only"]
    added = merged[merged["_merge"] == "right_only"]

    changed = pd.Series(False, index=both.index)
    best_abs, best_at = 0.0, ""
    alert_parts: list[pd.DataFrame] = []
    for col in spec.values:
        delta = both[f"{col}_new"] - both[f"{col}_old"]
        mag = delta.abs()
        changed |= mag > spec.noise
        if not mag.empty and mag.max() > best_abs:
            best_abs = float(mag.max())
            top = both.iloc[int(mag.to_numpy().argmax())]
            best_at = _key_str(top, spec.keys) + f" {col}"
        hit = (mag > spec.alert) & (both["date"] < cutoff)
        if hit.any():
            part = both.loc[hit, keys].copy()
            part["column"] = col
            part["old"] = both.loc[hit, f"{col}_old"]
            part["new"] = both.loc[hit, f"{col}_new"]
            part["change"] = delta[hit]
            part["reason"] = f"|change| > {spec.alert} on data older than {min_age_days} days"
            alert_parts.append(part)

    old_removed = removed[removed["date"] < cutoff]
    if not old_removed.empty:
        part = old_removed[keys].copy()
        part["column"] = "<row>"
        part["old"] = float("nan")
        part["new"] = float("nan")
        part["change"] = float("nan")
        part["reason"] = f"row removed, older than {min_age_days} days"
        alert_parts.append(part)

    alerts = (
        pd.concat(alert_parts, ignore_index=True)
        if alert_parts
        else pd.DataFrame(columns=[*keys, "column", "old", "new", "change", "reason"])
    )
    return RevisionResult(
        release_end=release_end.strftime("%Y-%m-%d"),
        rows_compared=len(both),
        rows_added=len(added),
        rows_removed=len(removed),
        rows_changed=int(changed.sum()),
        max_abs_change=round(best_abs, 6),
        max_change_at=best_at,
        n_alerts=len(alerts),
        alerts=alerts,
    )


@dataclass(frozen=True)
class RevisionLogRow:
    checked_at: str
    source: str
    path: str
    old_sha: str
    new_sha: str
    old_committed_at: str
    new_committed_at: str
    release_end: str
    rows_compared: int
    rows_added: int
    rows_removed: int
    rows_changed: int
    max_abs_change: float
    max_change_at: str
    n_alerts: int


REVISION_LOG_FIELDS = [f.name for f in fields(RevisionLogRow)]


def append_revision_log(path: Path, rows: list[RevisionLogRow]) -> None:
    """Append to the committed revision log, skipping (path, old_sha, new_sha) already logged."""
    seen: set[tuple[str, str, str]] = set()
    if path.exists():
        with path.open(newline="") as fh:
            seen = {(r["path"], r["old_sha"], r["new_sha"]) for r in csv.DictReader(fh)}
    fresh = [r for r in rows if (r.path, r.old_sha, r.new_sha) not in seen]
    if not fresh:
        return
    new_file = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=REVISION_LOG_FIELDS, lineterminator="\n")
        if new_file:
            writer.writeheader()
        for r in fresh:
            writer.writerow(asdict(r))
