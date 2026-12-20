from __future__ import annotations

from pathlib import Path

import pytest

from ai_labor_signal.cli import main
from ai_labor_signal.config import ConfigError, load_sources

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
    assert main(["sources", "--config", str(REAL_CONFIG)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "hiring-lab/ai-tracker@main:AI_posting.csv"
    assert len(out) == 16
