"""The weekly refresh end to end: fake GitHub serving synthetic upstream files shaped exactly
like Hiring Lab's, through every stage (dbt included), for the ok, alert and failure paths."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from ai_labor_signal import cli
from ai_labor_signal.automation import Outcome, issue_body, simulated_outcome
from ai_labor_signal.ingest import GitHubClient
from tests.conftest import FIXTURES, REPO_ROOT, FakeGitHub
from tests.test_decompose import synthetic

COUNTRIES = ("US", "GB")
SECTORS = ("Software Development", "Data & Analytics")
README = """# t
<!-- report:status -->
<!-- /report:status -->
<!-- report:answer -->
<!-- /report:answer -->
<!-- report:findings -->
<!-- /report:findings -->
"""


def upstream(end: str = "2025-01-31", bump_us_2021: float = 0.0) -> dict[str, bytes]:
    """Synthetic files with Hiring Lab's exact columns. `bump_us_2021` rewrites old US shares."""
    files: dict[str, bytes] = {}
    ai_frames = []
    for c in COUNTRIES:
        mart, _, _ = synthetic(c, end=end, ai_growth=0.4 if c == "US" else 0.2)
        d = mart["date"].dt.strftime("%Y-%m-%d")
        share = mart["ai_share_pct"].copy()
        if c == "US" and bump_us_2021:
            share[mart["date"].dt.year == 2021] += bump_us_2021
        # Like Indeed's file, the AI share starts in 2019, before the index base date.
        early = pd.date_range("2019-01-01", "2020-01-31", freq="D")
        share = pd.concat([pd.Series(float(share.iloc[0]), index=range(len(early))), share])
        dates = pd.concat([pd.Series(early.strftime("%Y-%m-%d")), d])
        ai_frames.append(
            pd.DataFrame(
                {"date": dates.to_numpy(), "jobcountry": c, "AI_share_postings": share.to_numpy()}
            )
        )
        idx = pd.concat(
            pd.DataFrame(
                {
                    "date": d,
                    "jobcountry": c,
                    "indeed_job_postings_index_SA": mart["total_index_nsa"].round(2),
                    "indeed_job_postings_index_NSA": mart["total_index_nsa"].round(2),
                    "variable": v,
                }
            )
            for v in ("total postings", "new postings")
        )
        files[f"{c}/aggregate_job_postings_{c}.csv"] = idx.to_csv(index=False).encode()
        sec = pd.concat(
            pd.DataFrame(
                {
                    "date": d,
                    "jobcountry": c,
                    "indeed_job_postings_index": 100.0,
                    "variable": v,
                    "display_name": s,
                }
            )
            for v in ("total postings", "new postings")
            for s in SECTORS
        )
        files[f"{c}/job_postings_by_sector_{c}.csv"] = sec.to_csv(index=False).encode()
    files["AI_posting.csv"] = pd.concat(ai_frames).to_csv(index=False).encode()
    return files


def publish(fake: FakeGitHub, files: dict[str, bytes], sha: str, when: str) -> None:
    for path, content in files.items():
        fake.publish(path, sha, when, content)


@pytest.fixture
def run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_github: FakeGitHub):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(
        cli,
        "client_from_env",
        lambda cfg: GitHubClient("t/0", transport=fake_github.transport(), pause_s=0),
    )
    readme = tmp_path / "README.md"
    readme.write_text(README)

    def _run(*extra: str) -> dict[str, object]:
        args = [
            "refresh-all", *extra,
            "--sources", str(FIXTURES / "sources.toml"),
            "--analysis", str(REPO_ROOT / "config" / "analysis.toml"),
            "--data-dir", str(tmp_path / "data"),
            "--db", str(tmp_path / "w.duckdb"),
            "--dbt-dir", str(REPO_ROOT / "dbt"),
            "--out", str(tmp_path / "out"),
            "--readme", str(readme),
            "--figure", str(tmp_path / "img" / "d.svg"),
            "--site-dir", str(tmp_path / "site"),
        ]  # fmt: skip
        assert cli.main(args) == 0  # outcomes are reported in outcome.json, never raised
        result: dict[str, object] = json.loads((tmp_path / "data/reports/outcome.json").read_text())
        return result

    return _run


def test_ok_then_alert_then_failure(run, fake_github: FakeGitHub, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    readme = tmp_path / "README.md"

    # 1. First release: everything builds, README and site are written.
    publish(fake_github, upstream(), "s1", "2023-01-10T00:00:00Z")
    first = run()
    assert first["status"] == "ok" and first["stage"] == "done"
    assert len(first["new_versions"]) == 5  # type: ignore[arg-type]
    assert len(first["new_snapshots"]) == 5  # type: ignore[arg-type]
    assert "Since ChatGPT's release" in readme.read_text()
    assert (tmp_path / "site" / "index.html").exists()

    # 2. Nothing new upstream: still ok, nothing new recorded.
    again = run()
    assert again["status"] == "ok" and again["new_versions"] == []

    # 3. A release that rewrites 2021 US values by 0.5 pp: alert, but still rebuilt.
    publish(fake_github, {"AI_posting.csv": upstream(bump_us_2021=0.5)["AI_posting.csv"]},
            "s2", "2023-02-10T00:00:00Z")  # fmt: skip
    alert = run()
    assert alert["status"] == "alert" and alert["alert_rows"] == 365
    assert alert["title"] == "Revision alert: AI_posting.csv @ s2"
    body = (tmp_path / "data/reports/issue.md").read_text()
    assert "Old values that moved past the threshold" in body and "+0.500" in body
    assert "Nothing is broken" in body

    # 4. A release that renames a column: fails at validation; README and site untouched.
    readme_before = readme.read_text()
    site_mtime = (tmp_path / "site" / "index.html").stat().st_mtime_ns
    broken = upstream()["US/aggregate_job_postings_US.csv"].replace(
        b"indeed_job_postings_index_NSA", b"index_nsa"
    )
    publish(fake_github, {"US/aggregate_job_postings_US.csv": broken}, "s3", "2023-03-10T00:00:00Z")
    failed = run()
    assert failed["status"] == "failed" and failed["stage"] == "validate"
    assert failed["title"] == "Data refresh failed at validate"
    assert "aggregate_job_postings_US.csv" in str(failed["message"])
    assert readme.read_text() == readme_before
    assert (tmp_path / "site" / "index.html").stat().st_mtime_ns == site_mtime
    assert "Nothing was committed or deployed" in (tmp_path / "data/reports/issue.md").read_text()


def test_upstream_unreachable_fails_at_refresh(run, fake_github: FakeGitHub) -> None:  # type: ignore[no-untyped-def]
    out = run()  # nothing published: the API returns no commits
    assert out["status"] == "failed" and out["stage"] == "refresh"


def test_simulated_failure(run, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    out = run("--simulate-failure")
    assert out["simulated"] is True and out["title"] == "[test] Data refresh failed at validate"
    assert "This is a test issue" in (tmp_path / "data/reports/issue.md").read_text()


def test_issue_body_details(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    long = Outcome("failed", "build", "x" * 5000)
    assert "truncated" in issue_body(long, tmp_path)
    assert "Run:" not in issue_body(simulated_outcome(), tmp_path)
    assert "**Run:** https://x" in issue_body(simulated_outcome(), tmp_path, "https://x")
    (tmp_path / "reports").mkdir()
    rows = [
        {"path": "AI_posting.csv", "key": f"2021-01-{i:02d} US", "column": "AI_share_postings",
         "old": 1.0, "new": 1.5, "change": 0.5, "reason": "r"}
        for i in range(1, 26)
    ]  # fmt: skip
    rows.append({**rows[0], "column": "<row>", "old": None, "new": None, "change": None})
    pd.DataFrame(rows).to_csv(tmp_path / "reports" / "revision_alerts.csv", index=False)
    rev = {
        "path": "AI_posting.csv", "new_sha": "abcdef123", "release_end": "2021-03-31",
        "rows_changed": 26, "max_abs_change": 0.5, "max_change_at": "x", "n_alerts": 26,
    }  # fmt: skip
    alert = Outcome("alert", "done", "ok", revisions=[rev, {**rev, "path": "b.csv"}], alert_rows=26)
    assert alert.title == "Revision alert: AI_posting.csv @ abcdef1 and 1 more"
    body = issue_body(alert, tmp_path)
    assert "and 6 more rows" in body and body.count("| AI_posting.csv | 2021-01-") == 20
    assert Outcome("ok", "done", "").title == "Data refresh ok"
    monkeypatch.setenv("GITHUB_RUN_ID", "42")
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    from ai_labor_signal.automation import write_outcome

    _, issue = write_outcome(simulated_outcome(), tmp_path)
    assert "https://github.com/o/r/actions/runs/42" in issue.read_text()
