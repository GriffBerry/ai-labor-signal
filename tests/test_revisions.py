from __future__ import annotations

import csv
from pathlib import Path

import pandas as pd
import pytest

from ai_labor_signal.config import RevisionSettings
from ai_labor_signal.ingest import ChangedFile, ManifestRow
from ai_labor_signal.pipeline import record_revisions
from ai_labor_signal.revisions import (
    DiffSpec,
    RevisionLogRow,
    append_revision_log,
    diff_releases,
    spec_for,
)

SETTINGS = RevisionSettings(
    ai_share_noise_floor_pp=0.01,
    ai_share_alert_pp=0.25,
    index_noise_floor_points=0.005,
    index_alert_points=3.0,
    min_age_days=60,
)
SPEC = spec_for("ai_share", SETTINGS)


def share(values: dict[str, float], country: str = "US") -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": pd.to_datetime(list(values)),
            "jobcountry": country,
            "AI_share_postings": list(values.values()),
        }
    )


OLD = share({"2026-01-01": 2.0, "2026-06-01": 3.0, "2026-10-01": 4.0})


def test_identical_releases_have_no_revisions() -> None:
    r = diff_releases(OLD, OLD.copy(), SPEC, 60)
    assert (r.rows_compared, r.rows_changed, r.n_alerts, r.max_abs_change) == (3, 0, 0, 0.0)
    assert r.release_end == "2026-10-01"


def test_noise_is_not_a_revision() -> None:
    new = OLD.assign(AI_share_postings=OLD["AI_share_postings"] + 0.005)
    r = diff_releases(OLD, new, SPEC, 60)
    assert r.rows_changed == 0
    assert r.max_abs_change == pytest.approx(0.005)


def test_recent_revision_is_counted_but_not_alerted() -> None:
    new = share({"2026-01-01": 2.0, "2026-06-01": 3.0, "2026-10-01": 5.0})
    r = diff_releases(OLD, new, SPEC, 60)
    assert (r.rows_changed, r.n_alerts) == (1, 0)
    assert r.max_change_at == "2026-10-01 US AI_share_postings"


def test_old_revision_raises_an_alert() -> None:
    new = share({"2026-01-01": 2.5, "2026-06-01": 3.1, "2026-10-01": 4.0})
    r = diff_releases(OLD, new, SPEC, 60)
    assert r.rows_changed == 2
    assert r.n_alerts == 1  # 2026-01-01 moved 0.5 pp; 2026-06-01 moved only 0.1
    alert = r.alerts.iloc[0]
    assert alert["column"] == "AI_share_postings"
    assert alert["change"] == pytest.approx(0.5)


def test_added_and_removed_rows() -> None:
    new = share({"2026-06-01": 3.0, "2026-10-01": 4.0, "2026-11-01": 4.2})
    r = diff_releases(OLD, new, SPEC, 60)
    assert (r.rows_added, r.rows_removed) == (1, 1)
    assert r.n_alerts == 1  # 2026-01-01 disappeared: old history deleted
    assert r.alerts.iloc[0]["reason"].startswith("row removed")


def test_index_spec_checks_both_columns() -> None:
    spec = spec_for("postings_index", SETTINGS)
    old = pd.DataFrame(
        {
            "date": pd.to_datetime(["2025-01-01", "2026-01-01"]),
            "variable": "total postings",
            "indeed_job_postings_index_SA": [100.0, 90.0],
            "indeed_job_postings_index_NSA": [100.0, 90.0],
        }
    )
    new = old.assign(indeed_job_postings_index_NSA=[104.0, 90.0])
    r = diff_releases(old, new, spec, 60)
    assert r.n_alerts == 1
    assert r.max_change_at.endswith("indeed_job_postings_index_NSA")


def test_spec_for_sector_and_unknown() -> None:
    assert spec_for("sector_index", SETTINGS) == DiffSpec(
        ("date", "variable", "display_name"), ("indeed_job_postings_index",), 0.005, 3.0
    )
    with pytest.raises(ValueError, match="no diff spec"):
        spec_for("nope", SETTINGS)


def _row(sha: str, snapshot: str) -> ManifestRow:
    return ManifestRow(
        "ai_share", "AI_posting.csv", "", "hiring-lab/ai-tracker", sha,
        f"2026-0{sha[-1]}-01T00:00:00Z", "h", 1, "2026-12-20T00:00:00Z", snapshot,
    )  # fmt: skip


def test_record_revisions_writes_log_and_alerts(tmp_path: Path) -> None:
    (tmp_path / "old.csv").write_text(
        OLD.assign(date=OLD["date"].dt.strftime("%Y-%m-%d")).to_csv(index=False)
    )
    new = share({"2026-01-01": 2.5, "2026-06-01": 3.0, "2026-10-01": 4.0})
    (tmp_path / "new.csv").write_text(
        new.assign(date=new["date"].dt.strftime("%Y-%m-%d")).to_csv(index=False)
    )
    changed = [
        ChangedFile(previous=None, current=_row("a1", "old.csv")),  # first sighting: skipped
        ChangedFile(previous=_row("a1", "old.csv"), current=_row("a2", "new.csv")),
    ]
    rows, alerts = record_revisions(changed, tmp_path, SETTINGS)
    assert len(rows) == 1 and rows[0].n_alerts == 1
    assert alerts.loc[0, "key"] == "2026-01-01 US"
    # Logging the same pair twice keeps one row.
    record_revisions(changed, tmp_path, SETTINGS)
    with (tmp_path / "revision_log.csv").open() as fh:
        assert len(list(csv.DictReader(fh))) == 1
    assert (tmp_path / "reports" / "revision_alerts.csv").exists()


def test_append_revision_log_noop(tmp_path: Path) -> None:
    append_revision_log(tmp_path / "log.csv", [])
    assert not (tmp_path / "log.csv").exists()
    row = RevisionLogRow("t", "s", "p", "o", "n", "oc", "nc", "e", 1, 0, 0, 0, 0.0, "", 0)
    append_revision_log(tmp_path / "log.csv", [row])
    append_revision_log(tmp_path / "log.csv", [row])
    assert len((tmp_path / "log.csv").read_text().splitlines()) == 2


def test_diff_of_reshaped_file_is_a_validation_error(tmp_path: Path) -> None:
    from ai_labor_signal.pipeline import parse_for_diff
    from ai_labor_signal.validate import ValidationError

    (tmp_path / "f.csv").write_text("date,jobcountry,ai_share\n2026-01-01,US,1.0\n")
    with pytest.raises(ValidationError, match="missing columns"):
        parse_for_diff(tmp_path / "f.csv", ("date", "jobcountry"), ("AI_share_postings",))
