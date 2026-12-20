from __future__ import annotations

from pathlib import Path

import pytest

from ai_labor_signal.cli import main
from ai_labor_signal.config import ConfigError, load_analysis, load_sources

REPO_ROOT = Path(__file__).resolve().parents[1]
REAL_CONFIG = REPO_ROOT / "config" / "sources.toml"

GOOD_SOURCE = """
[[sources]]
name = "x"
repo = "owner/repo"
branch = "main"
path = "{country}/file_{country}.csv"
license = "CC-BY-4.0"
countries = ["US", "GB"]
"""


def write(tmp_path: Path, body: str, user_agent: str = 'user_agent = "test/0"') -> Path:
    p = tmp_path / "sources.toml"
    p.write_text(f"{user_agent}\n{body}")
    return p


def test_real_config_lists_expected_files() -> None:
    cfg = load_sources(REAL_CONFIG)
    files = cfg.files()
    # 1 AI share file + 9 country index files + 6 sector files (verified in recon).
    assert len(files) == 16
    paths = {f.path for f in files}
    assert "AI_posting.csv" in paths
    assert "US/aggregate_job_postings_US.csv" in paths
    assert "GB/job_postings_by_sector_GB.csv" in paths
    assert "IE/job_postings_by_sector_IE.csv" not in paths  # Hiring Lab publishes no IE sectors


def test_template_expands_per_country(tmp_path: Path) -> None:
    cfg = load_sources(write(tmp_path, GOOD_SOURCE))
    assert [(f.path, f.country) for f in cfg.files()] == [
        ("US/file_US.csv", "US"),
        ("GB/file_GB.csv", "GB"),
    ]


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('["US", "GB"]', '["us"]', "bad country code"),
        ('["US", "GB"]', '["US", "US"]', "duplicate"),
        ('["US", "GB"]', "[]", "if and only if"),
        ('repo = "owner/repo"', 'repo = "not a repo"', "owner/name"),
        ('branch = "main"', 'branch = ""', "non-empty string"),
        ('license = "CC-BY-4.0"', 'license = "CC-BY-4.0"\nextra = 1', "unknown keys"),
        ('license = "CC-BY-4.0"\n', "", "missing keys"),
        ('["US", "GB"]', '"US"', "list of strings"),
    ],
)
def test_bad_source_fails_loudly(tmp_path: Path, old: str, new: str, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        load_sources(write(tmp_path, GOOD_SOURCE.replace(old, new)))


def test_missing_user_agent(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="user_agent"):
        load_sources(write(tmp_path, GOOD_SOURCE, user_agent=""))


def test_no_sources(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="at least one"):
        load_sources(write(tmp_path, ""))


def test_duplicate_source_names(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="unique"):
        load_sources(write(tmp_path, GOOD_SOURCE + GOOD_SOURCE))


def test_cli_sources(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["sources", "--sources", str(REAL_CONFIG)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "hiring-lab/ai-tracker@main:AI_posting.csv"
    assert len(out) == 16


REAL_ANALYSIS = REPO_ROOT / "config" / "analysis.toml"


def test_real_analysis_config() -> None:
    a = load_analysis(REAL_ANALYSIS)
    assert a.total_index_column == "indeed_job_postings_index_NSA"
    assert a.sector_names == ("Software Development", "Data & Analytics")
    assert a.revisions.min_age_days == 60
    assert a.revisions.ai_share_alert_pp == 0.25


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("[sectors]", "[sectorz]", r"\[sectors\] table"),
        ("min_age_days = 60", 'min_age_days = "60"', "must be int"),
        ("min_age_days = 60", "min_age_days = true", "got bool"),
        ("yoy_lag_days = 364", "yoy_lag_days = 364.5", "must be int"),
        ('reference_dates = ["2022-11-30"]', "reference_dates = []", "non-empty list"),
    ],
)
def test_bad_analysis_config(tmp_path: Path, old: str, new: str, message: str) -> None:
    text = REAL_ANALYSIS.read_text()
    assert old in text
    p = tmp_path / "analysis.toml"
    p.write_text(text.replace(old, new))
    with pytest.raises(ConfigError, match=message):
        load_analysis(p)


def test_int_accepted_where_float_expected(tmp_path: Path) -> None:
    p = tmp_path / "analysis.toml"
    p.write_text(
        REAL_ANALYSIS.read_text().replace("index_alert_points = 3.0", "index_alert_points = 3")
    )
    assert load_analysis(p).revisions.index_alert_points == 3.0


def test_sectors_not_published() -> None:
    a = load_analysis(REAL_ANALYSIS)
    assert a.sectors_for("FR") == ("Software Development",)
    assert a.sectors_for("US") == ("Software Development", "Data & Analytics")


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ('{ fr = ["Data & Analytics"] }', "bad country code"),
        ('{ FR = "Data & Analytics" }', "list of strings"),
        ('{ FR = ["Accounting"] }', "non-focus sectors"),
        ('"FR"', "must be a table"),
    ],
)
def test_bad_not_published(tmp_path: Path, value: str, message: str) -> None:
    text = REAL_ANALYSIS.read_text()
    old = 'not_published = { FR = ["Data & Analytics"] }'
    assert old in text
    p = tmp_path / "analysis.toml"
    p.write_text(text.replace(old, f"not_published = {value}"))
    with pytest.raises(ConfigError, match=message):
        load_analysis(p)


def test_revision_statistic_must_be_max(tmp_path: Path) -> None:
    p = tmp_path / "analysis.toml"
    p.write_text(
        REAL_ANALYSIS.read_text().replace(
            'revision_statistic = "max"', 'revision_statistic = "p90"'
        )
    )
    with pytest.raises(ConfigError, match="only 'max'"):
        load_analysis(p)


def test_tier2_settings() -> None:
    a = load_analysis(REAL_ANALYSIS)
    assert a.breaks.sample_start == "2021-01-01" and a.breaks.trim == 0.15
    assert a.breaks.validation.seeds == 100 and a.breaks.validation.block_weeks == 13
    assert a.growth.years == (1, 2) and a.growth.point_years == 2
    assert a.convergence_anchor_dates == ("2019-12-31", "2022-11-30")
    assert a.rank_anchor_dates == ("2019-12-31", "2022-11-30")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("trim = 0.15", "trim = 0.6", r"breaks\.trim"),
        ("interval = 0.90", "interval = 1.5", r"breaks\.trim"),
        ("point_years = 2", "point_years = 3", r"growth\.point_years"),
    ],
)
def test_bad_tier2_settings(tmp_path: Path, old: str, new: str, message: str) -> None:
    p = tmp_path / "analysis.toml"
    text = REAL_ANALYSIS.read_text()
    assert old in text
    p.write_text(text.replace(old, new))
    with pytest.raises(ConfigError, match=message):
        load_analysis(p)
