"""Fixtures -> validate -> DuckDB -> dbt build, through the real CLI. No network."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import duckdb
import pytest

from ai_labor_signal import cli
from ai_labor_signal.ingest import GitHubClient
from tests.conftest import FIXTURES, REPO_ROOT, UPSTREAM, FakeGitHub


def args(tmp_path: Path, input_dir: Path = UPSTREAM) -> list[str]:
    return [
        "--sources", str(FIXTURES / "sources.toml"),
        "--analysis", str(REPO_ROOT / "config" / "analysis.toml"),
        "--input-dir", str(input_dir),
        "--data-dir", str(tmp_path),
        "--db", str(tmp_path / "w.duckdb"),
        "--dbt-dir", str(REPO_ROOT / "dbt"),
    ]  # fmt: skip


def test_load_and_build_on_fixtures(tmp_path: Path) -> None:
    assert cli.main(["load", *args(tmp_path)]) == 0
    report = json.loads((tmp_path / "reports" / "validation.json").read_text())
    assert report["ok"] and len(report["files"]) == 5

    assert cli.main(["build", *args(tmp_path)]) == 0
    with duckdb.connect(str(tmp_path / "w.duckdb")) as con:
        n_country, countries = con.execute(
            "select count(*), string_agg(distinct country, ',' order by country) "
            "from mart_country_daily"
        ).fetchall()[0]
        sectors = con.execute(
            "select string_agg(distinct sector, ',' order by sector) from mart_sector_daily"
        ).fetchall()[0][0]
        base = con.execute(
            "select min(total_index_nsa), max(total_index_nsa) from mart_country_daily "
            "where date = date '2020-02-01'"
        ).fetchall()[0]
    assert (n_country, countries) == (120, "GB,US")
    assert sectors == "Data & Analytics,Software Development"  # Accounting filtered out
    assert base == (100.0, 100.0)


def test_validation_failure_exits_nonzero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "upstream"
    shutil.copytree(UPSTREAM, bad)
    text = (bad / "AI_posting.csv").read_text().replace("2020-02-03,US", "2020-02-03,XX")
    (bad / "AI_posting.csv").write_text(text)
    assert cli.main(["load", *args(tmp_path, bad)]) == cli.EXIT_ERROR
    assert "validation failed" in capsys.readouterr().err
    assert not (tmp_path / "w.duckdb").exists()  # nothing loaded
    report = json.loads((tmp_path / "reports" / "validation.json").read_text())
    assert not report["ok"]


def test_refresh_and_fetch_via_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_github: FakeGitHub
) -> None:
    for path in [
        "AI_posting.csv",
        *(str(p.relative_to(UPSTREAM)) for p in UPSTREAM.glob("*/*.csv")),
    ]:
        fake_github.publish(path, "s1", "2026-11-01T00:00:00Z", (UPSTREAM / path).read_bytes())
    monkeypatch.setattr(
        cli,
        "client_from_env",
        lambda cfg: GitHubClient("t/0", transport=fake_github.transport(), pause_s=0),
    )
    base = [a for a in args(tmp_path) if a != str(UPSTREAM) and a != "--input-dir"]
    # The fixture spans 60 days, so shorten the "old data" age to make an alert possible.
    analysis = tmp_path / "analysis.toml"
    analysis.write_text(
        (REPO_ROOT / "config" / "analysis.toml")
        .read_text()
        .replace("min_age_days = 60", "min_age_days = 10")
    )
    base[base.index("--analysis") + 1] = str(analysis)
    assert cli.main(["refresh", *base]) == 0
    # A second release that rewrites old history triggers an alert.
    old = (UPSTREAM / "AI_posting.csv").read_text()
    fake_github.publish(
        "AI_posting.csv", "s2", "2026-12-01T00:00:00Z",
        old.replace("2020-02-01,US,", "2020-02-01,US,9").encode(),
    )  # fmt: skip
    assert cli.main(["refresh", "--fail-on-alert", *base]) == cli.EXIT_REVISION_ALERT
    assert cli.main(["fetch", *base]) == 0
    assert cli.main(["validate", *base]) == 0
    assert cli.main(["backfill", "--source", "ai_share", "--releases", "2", *base]) == 0
    assert cli.main(["sources", *base]) == 0
