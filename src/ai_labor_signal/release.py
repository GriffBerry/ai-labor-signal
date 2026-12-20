"""Package snapshots as GitHub Release assets (ADR-0002, decision 4).

The manifest records which upstream versions we used. Release assets keep a copy of the
files themselves, in case upstream history ever changes. Asset names must be unique within
a release, so each file is named `{source}--{sha10}--{filename}`.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

from ai_labor_signal.ingest import IngestError, ManifestRow, read_manifest, sha256_bytes

NOTES = "NOTES.md"


def asset_name(row: ManifestRow) -> str:
    return f"{row.source}--{row.upstream_sha[:10]}--{PurePosixPath(row.path).name}"


def select_rows(data_dir: Path, outcome_path: Path | None) -> list[ManifestRow]:
    """All manifest rows, or only those the last refresh added (listed in outcome.json)."""
    rows = read_manifest(data_dir / "manifest.csv")
    if outcome_path is None:
        return rows
    wanted = set(json.loads(outcome_path.read_text()).get("new_snapshots", []))
    return [r for r in rows if r.snapshot in wanted]


def build_release(rows: Iterable[ManifestRow], data_dir: Path, out_dir: Path) -> list[Path]:
    """Copy each snapshot (hash-checked) under a unique asset name and write NOTES.md."""
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    written: list[Path] = []
    lines = [
        "Snapshots of Indeed Hiring Lab data used by this project, unchanged.",
        "",
        "Source: Indeed Hiring Lab ([AI Tracker](https://github.com/hiring-lab/ai-tracker), "
        "[Job Postings Index](https://github.com/hiring-lab/data)), licensed "
        "[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). This project is "
        "independent and not affiliated with or endorsed by Indeed.",
        "",
        "| Asset | Upstream file | Upstream commit | sha256 |",
        "|---|---|---|---|",
    ]
    for row in rows:
        src = data_dir / Path(row.snapshot)
        content = src.read_bytes()
        if sha256_bytes(content) != row.sha256:
            raise IngestError(f"{row.snapshot} does not match its manifest hash")
        name = asset_name(row)
        target = out_dir / name
        if target.exists():
            raise IngestError(f"duplicate asset name {name}")
        target.write_bytes(content)
        written.append(target)
        commit = f"https://github.com/{row.repo}/commit/{row.upstream_sha}"
        lines.append(
            f"| `{name}` | `{row.repo}/{row.path}` | [{row.upstream_sha[:10]}]({commit}) "
            f"| `{row.sha256}` |"
        )
    (out_dir / NOTES).write_text("\n".join(lines) + "\n")
    return written
