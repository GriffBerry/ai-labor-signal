"""Deterministic text templates, README blocks and the static site build."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from ai_labor_signal import cli
from ai_labor_signal.config import load_analysis
from ai_labor_signal.decompose import weekly_levels
from ai_labor_signal.readme import ReadmeError, replace_block, update_readme
from ai_labor_signal.report import (
    build_report,
    count_of,
    finding_market,
    finding_past_year,
    finding_uncertainty,
    headline,
    join_names,
    lp,
    market_share_of_rise,
    pct,
)
from ai_labor_signal.site import SCRIPTS, build_site, spec_json
from tests.conftest import REPO_ROOT
from tests.test_decompose import synthetic

ANALYSIS = load_analysis(REPO_ROOT / "config" / "analysis.toml")
SINCE = "since_2022-11-30"


def row(country: str, window: str, num: float, den: float, spread: float = 0.05) -> dict[str, Any]:
    share = num + den
    return {
        "country": country, "window": window,
        "start_date": "2022-12-05" if window == SINCE else "2025-12-01", "end_date": "2026-11-30",
        "share_start_pct": 2.0, "share_end_pct": 2.0 * math.exp(share),
        "share_change": share,
        "share_change_low": share - spread, "share_change_high": share + spread,
        "numerator_effect": num, "numerator_low": num - spread, "numerator_high": num + spread,
        "denominator_effect": den, "denominator_low": den - 0.01, "denominator_high": den + 0.01,
        "revision_allowance": 0.0, "revision_history_releases": 0,
    }  # fmt: skip


def summary(*rows: dict[str, Any]) -> pd.DataFrame:
    return pd.DataFrame(list(rows))


BASE_SUMMARY = summary(
    row("US", "yoy", 0.68, -0.06),
    row("GB", "yoy", 0.50, 0.04),
    row("IT", "yoy", 0.20, 0.08),
    row("US", SINCE, 0.95, 0.31),
    row("GB", SINCE, 0.79, 0.74),
    row("IT", SINCE, 0.06, 0.30, spread=0.12),
)


def test_formatting_helpers() -> None:
    assert lp(0.682) == "+68" and lp(-0.057) == "\u22126" and lp(0.001) == "0"
    assert pct(0.25) == "25%" and pct(0.8217) == "82%"
    assert count_of(9, 9) == "all 9" and count_of(3, 9) == "3 of 9"
    assert join_names(["US"]) == "the United States"
    assert join_names(["FR", "IT"]) == "France and Italy"
    assert join_names(["FR", "IT", "NL"]) == "France, Italy, and the Netherlands"


def test_headline_numbers_trace_to_summary() -> None:
    text = headline(BASE_SUMMARY, ANALYSIS)
    assert text.startswith(
        "Since ChatGPT's release, the AI share of Indeed job postings has risen in all 3"
    )
    assert "In 1 of them (Italy)" in text  # IT: 0.30 of 0.36 is above half; GB 0.74/1.53 is not
    us_fraction = 0.31 / 1.26
    assert f"in the United States it explains about {pct(us_fraction)}." in text


def test_headline_branches() -> None:
    none_rose = summary(*[{**r, "share_change_low": -0.1} for r in BASE_SUMMARY.to_dict("records")])
    assert "has not clearly risen in any of the 3" in headline(none_rose, ANALYSIS)
    no_half = summary(row("US", "yoy", 0.6, -0.1), row("US", SINCE, 0.9, 0.1))
    assert "In none of them" in headline(no_half, ANALYSIS)
    grew = summary(row("US", "yoy", 0.6, -0.1), row("US", SINCE, 0.9, -0.1))
    assert "the job market grew, so AI postings rose faster" in headline(grew, ANALYSIS)
    no_focus = summary(row("GB", "yoy", 0.5, 0.0), row("GB", SINCE, 0.8, 0.9))
    assert headline(no_focus, ANALYSIS).endswith("at least half of that rise.")
    with pytest.raises(ValueError, match="no 'since_2022-11-30' rows"):
        headline(summary(row("US", "yoy", 0.6, 0.1)), ANALYSIS)


def test_findings() -> None:
    f1 = finding_past_year(BASE_SUMMARY)
    assert "in all 3 countries" in f1 and "+68 log points (range +63 to +73)" in f1
    f2 = finding_market(BASE_SUMMARY, ANALYSIS)
    assert f2.startswith("The job market shrank most in the United Kingdom: all postings fell 52%")
    point, low, high = market_share_of_rise(BASE_SUMMARY.iloc[4])
    assert f"about {pct(point)}" in f2 and f"(range {pct(low)} to {pct(high)})" in f2
    f3 = finding_uncertainty(BASE_SUMMARY, ANALYSIS)
    assert f3.startswith("In Italy, the data can't tell") and "\u22126 to +18" in f3


def test_finding_branches() -> None:
    grew = summary(row("US", SINCE, 0.9, -0.1), row("US", "yoy", 0.5, -0.1))
    assert "no country's overall job market shrank" in finding_market(grew, ANALYSIS)
    weak = {**row("GB", SINCE, 0.2, 0.3), "share_change_low": -0.01}
    text = finding_market(summary(weak, row("GB", "yoy", 0.1, 0.0)), ANALYSIS)
    assert text.endswith("to more).")
    two_unclear = summary(row("IT", SINCE, 0.02, 0.3), row("NL", SINCE, 0.01, 0.3))
    assert "(1 other country too)" in finding_uncertainty(two_unclear, ANALYSIS)
    clear = summary(row("US", SINCE, 0.9, 0.3), row("CA", SINCE, 1.8, 0.3, spread=0.25))
    assert finding_uncertainty(clear, ANALYSIS).startswith("Uncertainty is widest in Canada")


def test_health_and_report(tmp_path: Path) -> None:
    empty = build_report(BASE_SUMMARY, ANALYSIS, tmp_path)["health"]
    assert empty["badge"] == "Data checks FAILED (0/0 files)" and empty["revisions"] == ""
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "validation.json").write_text(
        json.dumps({"ok": True, "files": [{"ok": True}, {"ok": True}]})
    )
    (tmp_path / "revision_log.csv").write_text(
        "source,new_committed_at,rows_changed,n_alerts\n"
        "ai_share,2026-11-17T00:00:00Z,10,0\n"
        "ai_share,2026-12-16T00:00:00Z,3998,830\n"
        "postings_index,2026-12-30T00:00:00Z,5,0\n"
    )
    report = build_report(BASE_SUMMARY, ANALYSIS, tmp_path)
    h = report["health"]
    assert h["badge"] == "Data checks passed (2/2 files)"
    assert h["revisions"].startswith("Latest AI-share release (2026-12-16) revised 3,998 values")
    assert h["data_through"] == "2026-11-30" and len(report["findings"]) == 3


README = """# x
<!-- report:status -->
old
<!-- /report:status -->
<!-- report:answer -->
<!-- /report:answer -->
hand-written text
<!-- report:findings -->
<!-- /report:findings -->
"""


def test_readme_blocks_are_filled_and_idempotent(tmp_path: Path) -> None:
    report = build_report(BASE_SUMMARY, ANALYSIS, tmp_path)
    once = update_readme(README, report)
    assert update_readme(once, report) == once
    assert "old" not in once and "hand-written text" in once
    assert f"**{report['headline']}**" in once
    assert once.count("\n1. ") == 1 and "\n3. " in once
    with pytest.raises(ReadmeError, match="exactly one 'answer'"):
        replace_block("no markers", "answer", "x")
    with pytest.raises(ReadmeError):
        replace_block(README + README, "answer", "x")


def test_weekly_levels() -> None:
    mart, _, _ = synthetic(end="2020-03-10")
    w = weekly_levels(mart, "2020-02-01")
    dates = list(w["date"].dt.strftime("%Y-%m-%d"))
    assert dates == ["2020-02-01", "2020-02-08", "2020-02-15", "2020-02-22", "2020-02-29",
                     "2020-03-07", "2020-03-10"]  # fmt: skip
    assert w["implied_ai_index"].iloc[0] == pytest.approx(100.0)


def _site(tmp_path: Path) -> list[Path]:
    us, gb = synthetic("US")[0], synthetic("GB")[0]
    levels = weekly_levels(pd.concat([us, gb]), "2020-02-01")
    report = build_report(BASE_SUMMARY, ANALYSIS, tmp_path)
    report["headline"] = "Shares <rose> & fell"  # must be escaped in HTML
    return build_site(
        report, BASE_SUMMARY[BASE_SUMMARY["country"] != "IT"], levels, SINCE, tmp_path / "site"
    )


def test_site_build(tmp_path: Path) -> None:
    pages = _site(tmp_path)
    assert [p.name for p in pages] == [
        "index.html",
        "decomposition.html",
        "countries.html",
        "methodology.html",
    ]
    index = (tmp_path / "site" / "index.html").read_text()
    assert "Shares &lt;rose&gt; &amp; fell" in index
    for s in SCRIPTS:
        assert f'src="{s.src}" integrity="{s.integrity}" crossorigin="anonymous"' in index
    assert "CC BY 4.0" in index and "not affiliated with or endorsed by Indeed" in index
    countries = (tmp_path / "site" / "countries.html").read_text()
    assert 'data-spec="spec-US"' in countries and 'data-spec="spec-GB"' in countries
    assert (tmp_path / "site" / ".nojekyll").exists()
    assert (tmp_path / "site" / "assets" / "site.css").exists()
    # Rebuilding replaces the folder rather than leaving stale pages behind.
    (tmp_path / "site" / "stale.html").write_text("x")
    _site(tmp_path)
    assert not (tmp_path / "site" / "stale.html").exists()


def test_spec_json_cannot_close_its_script_tag() -> None:
    out = spec_json({"text": "</script><script>alert(1)</script>"})
    assert "</script" not in out and json.loads(out)["text"].startswith("</script>")


def test_report_and_site_cli(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    BASE_SUMMARY.to_csv(out / "decomposition_summary.csv", index=False)
    (out / "decomposition_chart.svg").write_text("<svg></svg>")
    readme = tmp_path / "README.md"
    readme.write_text(README)
    common = ["--data-dir", str(tmp_path), "--out", str(out)]
    # The site needs the report first; that error is reported, not raised.
    assert cli.main(["site", *common, "--site-dir", str(tmp_path / "s")]) == cli.EXIT_ERROR
    args = ["report", *common, "--readme", str(readme), "--figure", str(tmp_path / "img" / "d.svg")]
    assert cli.main(args) == 0
    assert (tmp_path / "img" / "d.svg").read_text() == "<svg></svg>"
    assert "Since ChatGPT's release" in readme.read_text()
    import duckdb

    mart = pd.concat([synthetic("US")[0], synthetic("GB")[0]])
    db = tmp_path / "w.duckdb"
    with duckdb.connect(str(db)) as con:
        con.register("m", mart)
        con.execute("create table mart_country_daily as select * from m").fetchall()
    assert cli.main(["site", *common, "--db", str(db), "--site-dir", str(tmp_path / "s")]) == 0
    assert (tmp_path / "s" / "index.html").exists()
