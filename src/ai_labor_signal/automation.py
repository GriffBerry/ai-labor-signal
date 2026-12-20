"""The weekly refresh as one function: pull, validate, record revisions, rebuild, report.

The workflow (`.github/workflows/refresh.yml`) runs `ai-labor-signal refresh-all`, which
writes `data/reports/outcome.json` and `data/reports/issue.md`. The workflow then only
acts on that outcome:
- ok      commit the updated manifest, revision log, README and figure; deploy.
- alert   same as ok, and open a GitHub issue (old data moved more than ADR-0006 allows).
- failed  commit and deploy nothing, so the site keeps the last good data; open an issue.

Keeping the decisions here, not in YAML, means they are typed and tested.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from ai_labor_signal.analyze import run_analysis, run_trends, write_report, write_site
from ai_labor_signal.breaks import BreakError
from ai_labor_signal.build import BuildError, dbt_vars, run_dbt
from ai_labor_signal.config import AnalysisConfig, SourcesConfig
from ai_labor_signal.decompose import DecompositionError
from ai_labor_signal.ingest import GitHubClient, IngestError, Ingestor
from ai_labor_signal.load import inputs_from_manifest, load_duckdb, validate_all
from ai_labor_signal.pipeline import record_revisions
from ai_labor_signal.readme import ReadmeError
from ai_labor_signal.revisions import RevisionLogRow
from ai_labor_signal.validate import ValidationError

MAX_MESSAGE = 3000
MAX_ALERT_ROWS = 20
EXPECTED_ERRORS = (
    IngestError,
    ValidationError,
    BuildError,
    DecompositionError,
    BreakError,
    ReadmeError,
    FileNotFoundError,
)


@dataclass(frozen=True)
class Paths:
    data_dir: Path
    db: Path
    dbt_dir: Path
    out_dir: Path
    readme: Path
    figure: Path
    site_dir: Path


@dataclass
class Outcome:
    status: str  # "ok" | "alert" | "failed"
    stage: str
    message: str
    new_versions: list[str] = field(default_factory=list)
    revisions: list[dict[str, Any]] = field(default_factory=list)
    alert_rows: int = 0
    simulated: bool = False
    new_snapshots: list[str] = field(default_factory=list)

    @property
    def title(self) -> str:
        prefix = "[test] " if self.simulated else ""
        if self.status == "failed":
            return f"{prefix}Data refresh failed at {self.stage}"
        if self.status == "alert":
            alerted = [r for r in self.revisions if int(r["n_alerts"]) > 0]
            first = alerted[0] if alerted else {"path": "upstream data", "new_sha": ""}
            more = f" and {len(alerted) - 1} more" if len(alerted) > 1 else ""
            return f"{prefix}Revision alert: {first['path']} @ {str(first['new_sha'])[:7]}{more}"
        return f"{prefix}Data refresh ok"


def refresh_all(
    cfg: SourcesConfig, analysis: AnalysisConfig, paths: Paths, client: GitHubClient
) -> Outcome:
    stage = "refresh"
    new: list[str] = []
    snapshots: list[str] = []
    revisions: list[RevisionLogRow] = []
    alerts = pd.DataFrame()
    try:
        ing = Ingestor(cfg, paths.data_dir, client)
        changed = ing.refresh()
        ing.fetch_history("ai_share")
        new = [f"{c.current.path} @ {c.current.upstream_sha[:7]}" for c in changed]
        snapshots = [c.current.snapshot for c in changed]

        # Validate before diffing: never compare against a file that broke its schema.
        stage = "validate"
        inputs = inputs_from_manifest(cfg, paths.data_dir)
        report_path = paths.data_dir / "reports" / "validation.json"
        frames = validate_all(inputs, cfg, analysis, report_path)

        stage = "revisions"
        revisions, alerts = record_revisions(changed, paths.data_dir, analysis.revisions)
        load_duckdb(frames, paths.db)

        stage = "build"
        run_dbt(["build"], paths.dbt_dir, paths.db, dbt_vars(cfg, analysis))
        stage = "analyze"
        run_analysis(paths.db, paths.data_dir, analysis, paths.out_dir)
        stage = "trends"
        run_trends(paths.db, paths.data_dir, analysis, paths.out_dir)
        stage = "report"
        write_report(paths.out_dir, paths.data_dir, analysis, paths.readme, paths.figure)
        stage = "site"
        write_site(paths.db, paths.out_dir, analysis, paths.site_dir)
    except EXPECTED_ERRORS as exc:
        return Outcome("failed", stage, str(exc), new, [asdict(r) for r in revisions], len(alerts))
    status = "alert" if len(alerts) else "ok"
    message = "Refreshed and rebuilt." if new else "No new upstream versions; rebuilt."
    return Outcome(
        status, "done", message, new, [asdict(r) for r in revisions], len(alerts),
        new_snapshots=snapshots,
    )  # fmt: skip


def simulated_outcome() -> Outcome:
    """Exercise the issue path in the real workflow without touching data."""
    return Outcome(
        "failed",
        "validate",
        "SIMULATED: a manual test of the failure path. No data problem exists.",
        simulated=True,
    )


def _alert_table(alerts_csv: Path) -> str:
    if not alerts_csv.exists():
        return ""
    a = pd.read_csv(alerts_csv)
    if a.empty:
        return ""
    lines = ["| File | Key | Column | Old | New | Change |", "|---|---|---|---|---|---|"]
    for _, r in a.head(MAX_ALERT_ROWS).iterrows():
        lines.append(
            f"| {r['path']} | {r['key']} | {r['column']} | {r['old']:.3f} | {r['new']:.3f} "
            f"| {r['change']:+.3f} |"
            if pd.notna(r["change"])
            else f"| {r['path']} | {r['key']} | {r['column']} | | | removed |"
        )
    more = len(a) - MAX_ALERT_ROWS
    if more > 0:
        lines.append(f"\n…and {more:,} more rows.")
    return "\n".join(lines)


def issue_body(outcome: Outcome, data_dir: Path, run_url: str = "") -> str:
    parts = []
    if outcome.simulated:
        parts.append("> **This is a test issue** created by a manual run. Close it.\n")
    status = f"failed at `{outcome.stage}`" if outcome.status == "failed" else "revision alert"
    parts.append(f"**Status:** {status}")
    if run_url:
        parts.append(f"**Run:** {run_url}")
    if outcome.new_versions:
        parts.append("**New upstream versions:** " + ", ".join(outcome.new_versions))
    message = outcome.message
    if len(message) > MAX_MESSAGE:
        message = message[:MAX_MESSAGE] + "\n… (truncated; see the run log)"
    parts.append(f"\n### What happened\n```text\n{message}\n```")
    if outcome.revisions:
        rows = [
            "| File | Release end | Values revised | Largest move | Alert rows |",
            "|---|---|---|---|---|",
        ]
        for r in outcome.revisions:
            rows.append(
                f"| {r['path']} | {r['release_end']} | {int(r['rows_changed']):,} | "
                f"{float(r['max_abs_change']):.3f} ({r['max_change_at']}) | "
                f"{int(r['n_alerts']):,} |"
            )
        parts.append("\n### Revisions in this refresh\n" + "\n".join(rows))
    table = _alert_table(data_dir / "reports" / "revision_alerts.csv")
    if table and outcome.status == "alert":
        parts.append("\n### Old values that moved past the threshold (ADR-0006)\n" + table)
    if outcome.status == "failed":
        parts.append(
            "\n### What to do\nNothing was committed or deployed; the site still shows the last "
            "good data. Check whether the upstream file changed shape. If the change is real, "
            "update the schema or config with a CHANGELOG entry, then re-run the workflow."
        )
    else:
        parts.append(
            "\n### What to do\nNothing is broken: the data passed validation and the site was "
            "updated. Check whether this revision changes any published finding, and note it in "
            "the CHANGELOG if it does."
        )
    return "\n".join(parts) + "\n"


def write_outcome(outcome: Outcome, data_dir: Path) -> tuple[Path, Path]:
    reports = data_dir / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    run_url = ""
    if os.environ.get("GITHUB_RUN_ID"):
        run_url = (
            f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/"
            f"{os.environ.get('GITHUB_REPOSITORY', '')}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
        )
    outcome_path = reports / "outcome.json"
    outcome_path.write_text(
        json.dumps({**asdict(outcome), "title": outcome.title}, indent=1) + "\n"
    )
    issue_path = reports / "issue.md"
    issue_path.write_text(issue_body(outcome, data_dir, run_url))
    return outcome_path, issue_path
