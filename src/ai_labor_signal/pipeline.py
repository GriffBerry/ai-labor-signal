"""Glue between ingest and revision detection: diff each changed file against its previous
release and record the result in the committed revision log."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from ai_labor_signal.config import RevisionSettings
from ai_labor_signal.ingest import ChangedFile, utc_now_iso
from ai_labor_signal.revisions import (
    RevisionLogRow,
    append_revision_log,
    diff_releases,
    spec_for,
)
from ai_labor_signal.validate import ValidationError, read_raw

ALERT_COLUMNS = ["path", "old_sha", "new_sha", "key", "column", "old", "new", "change", "reason"]


def parse_for_diff(path: Path, keys: tuple[str, ...], values: tuple[str, ...]) -> pd.DataFrame:
    """Light parse for diffing. Old releases are compared, not re-validated."""
    df = read_raw(path)
    if missing := [c for c in (*keys, *values) if c not in df.columns]:
        raise ValidationError(str(path), f"cannot diff revisions: missing columns {missing}")
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d")
    for v in values:
        df[v] = pd.to_numeric(df[v])
    return df[[*keys, *values]]


def diff_changed(
    changed: list[ChangedFile], data_dir: Path, settings: RevisionSettings
) -> tuple[list[RevisionLogRow], pd.DataFrame]:
    rows: list[RevisionLogRow] = []
    alert_frames: list[pd.DataFrame] = []
    checked_at = utc_now_iso()
    for ch in changed:
        prev, cur = ch.previous, ch.current
        if prev is None:
            continue
        spec = spec_for(cur.source, settings)
        old = parse_for_diff(data_dir / Path(prev.snapshot), spec.keys, spec.values)
        new = parse_for_diff(data_dir / Path(cur.snapshot), spec.keys, spec.values)
        res = diff_releases(old, new, spec, settings.min_age_days)
        rows.append(
            RevisionLogRow(
                checked_at=checked_at,
                source=cur.source,
                path=cur.path,
                old_sha=prev.upstream_sha,
                new_sha=cur.upstream_sha,
                old_committed_at=prev.upstream_committed_at,
                new_committed_at=cur.upstream_committed_at,
                release_end=res.release_end,
                rows_compared=res.rows_compared,
                rows_added=res.rows_added,
                rows_removed=res.rows_removed,
                rows_changed=res.rows_changed,
                max_abs_change=res.max_abs_change,
                max_change_at=res.max_change_at,
                n_alerts=res.n_alerts,
            )
        )
        if res.n_alerts:
            a = res.alerts
            key = a[list(spec.keys)].astype(str).agg(" ".join, axis=1)
            alert_frames.append(
                pd.DataFrame(
                    {
                        "path": cur.path,
                        "old_sha": prev.upstream_sha,
                        "new_sha": cur.upstream_sha,
                        "key": key,
                        "column": a["column"],
                        "old": a["old"],
                        "new": a["new"],
                        "change": a["change"],
                        "reason": a["reason"],
                    }
                )
            )
    alerts = (
        pd.concat(alert_frames, ignore_index=True)
        if alert_frames
        else pd.DataFrame(columns=ALERT_COLUMNS)
    )
    return rows, alerts


def record_revisions(
    changed: list[ChangedFile], data_dir: Path, settings: RevisionSettings
) -> tuple[list[RevisionLogRow], pd.DataFrame]:
    """Diff, append to `data/revision_log.csv`, and write alerts to `data/reports/`."""
    rows, alerts = diff_changed(changed, data_dir, settings)
    append_revision_log(data_dir / "revision_log.csv", rows)
    reports = data_dir / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    alerts.to_csv(reports / "revision_alerts.csv", index=False)
    return rows, alerts
