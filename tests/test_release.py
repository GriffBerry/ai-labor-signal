from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai_labor_signal import cli
from ai_labor_signal.ingest import IngestError, ManifestRow, append_manifest, sha256_bytes
from ai_labor_signal.release import asset_name, build_release, select_rows


def _row(tmp: Path, sha: str, path: str, content: bytes) -> ManifestRow:
    rel = f"snapshots/x/{sha}/{Path(path).name}"
    (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
    (tmp / rel).write_bytes(content)
    return ManifestRow("ai_share", path, "", "hiring-lab/ai-tracker", sha, "2026-12-16T00:00:00Z",
                       sha256_bytes(content), len(content), "x", rel)  # fmt: skip


def test_assets_are_unique_hash_checked_and_attributed(tmp_path: Path) -> None:
    rows = [
        _row(tmp_path, "a" * 40, "AI_posting.csv", b"v1"),
        _row(tmp_path, "b" * 40, "AI_posting.csv", b"v2"),
    ]
    out = tmp_path / "rel"
    assets = build_release(rows, tmp_path, out)
    assert [a.name for a in assets] == [
        "ai_share--aaaaaaaaaa--AI_posting.csv",
        "ai_share--bbbbbbbbbb--AI_posting.csv",
    ]
    assert assets[1].read_bytes() == b"v2"
    notes = (out / "NOTES.md").read_text()
    assert "CC BY 4.0" in notes and "not affiliated" in notes
    assert f"https://github.com/hiring-lab/ai-tracker/commit/{'a' * 40}" in notes
    # A duplicate asset name or a corrupted snapshot stops the release.
    with pytest.raises(IngestError, match="duplicate"):
        build_release([rows[0], rows[0]], tmp_path, out)
    (tmp_path / rows[0].snapshot).write_bytes(b"tampered")
    with pytest.raises(IngestError, match="manifest hash"):
        build_release(rows, tmp_path, out)
    assert asset_name(rows[1]).endswith("--AI_posting.csv")


def test_select_rows_and_cli(tmp_path: Path) -> None:
    rows = [
        _row(tmp_path, "a" * 40, "AI_posting.csv", b"v1"),
        _row(tmp_path, "b" * 40, "AI_posting.csv", b"v2"),
    ]
    append_manifest(tmp_path / "manifest.csv", rows)
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "outcome.json").write_text(
        json.dumps({"new_snapshots": [rows[1].snapshot]})
    )
    assert select_rows(tmp_path, tmp_path / "reports" / "outcome.json") == [rows[1]]
    assert select_rows(tmp_path, None) == rows
    base = ["release-assets", "--data-dir", str(tmp_path), "--release-dir", str(tmp_path / "r")]
    assert cli.main(base) == 0 and len(list((tmp_path / "r").glob("*.csv"))) == 1
    assert cli.main([*base, "--all"]) == 0 and len(list((tmp_path / "r").glob("*.csv"))) == 2
