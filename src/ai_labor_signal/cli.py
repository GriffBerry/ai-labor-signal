"""Command-line entry point: `ai-labor-signal <command>`.

refresh   snapshot the latest upstream versions, diff against the previous ones
backfill  snapshot the last N releases of one source (revision history)
fetch     re-download exactly the versions in the committed manifest (fresh clone)
validate  check every input file; write data/reports/validation.json
load      validate, then load inputs into DuckDB's raw schema
build     run dbt build (models + tests)
docs      generate dbt docs (lineage graph) into dbt/target
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from ai_labor_signal.analyze import run_analysis, run_trends, write_report, write_site
from ai_labor_signal.automation import Paths, refresh_all, simulated_outcome, write_outcome
from ai_labor_signal.breaks import BreakError
from ai_labor_signal.build import BuildError, dbt_vars, run_dbt
from ai_labor_signal.config import ConfigError, load_analysis, load_sources
from ai_labor_signal.decompose import DecompositionError
from ai_labor_signal.ingest import IngestError, Ingestor, client_from_env
from ai_labor_signal.load import inputs_from_dir, inputs_from_manifest, load_duckdb, validate_all
from ai_labor_signal.pipeline import record_revisions
from ai_labor_signal.readme import ReadmeError
from ai_labor_signal.release import build_release, select_rows
from ai_labor_signal.validate import ValidationError
from ai_labor_signal.validation import write_study

EXIT_ERROR = 1
EXIT_REVISION_ALERT = 3


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--sources", type=Path, default=Path("config/sources.toml"))
    common.add_argument("--analysis", type=Path, default=Path("config/analysis.toml"))
    common.add_argument("--data-dir", type=Path, default=Path("data"))
    common.add_argument(
        "--input-dir", type=Path, default=None, help="read inputs from here (fixtures)"
    )
    common.add_argument("--db", type=Path, default=Path("data/warehouse.duckdb"))
    common.add_argument("--dbt-dir", type=Path, default=Path("dbt"))

    parser = argparse.ArgumentParser(prog="ai-labor-signal")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("sources", parents=[common], help="list every upstream file")
    p = sub.add_parser("refresh", parents=[common], help="snapshot latest upstream versions")
    p.add_argument("--fail-on-alert", action="store_true")
    p = sub.add_parser("backfill", parents=[common], help="snapshot past releases of a source")
    p.add_argument("--source", required=True)
    p.add_argument("--releases", type=int, default=6)
    sub.add_parser("fetch", parents=[common], help="download the manifest's versions")
    sub.add_parser("validate", parents=[common], help="validate inputs")
    sub.add_parser("load", parents=[common], help="validate and load into DuckDB")
    sub.add_parser("build", parents=[common], help="dbt build")
    sub.add_parser("docs", parents=[common], help="dbt docs generate")
    p = sub.add_parser("analyze", parents=[common], help="decomposition + chart")
    p.add_argument("--out", type=Path, default=Path("data/outputs"))
    p = sub.add_parser("trends", parents=[common], help="break dates, growth, convergence, ranks")
    p.add_argument("--out", type=Path, default=Path("data/outputs"))
    p = sub.add_parser(
        "validate-method", parents=[common], help="synthetic study of the break method"
    )
    p.add_argument("--study", type=Path, default=Path("docs/validation/break_method.json"))
    p = sub.add_parser("report", parents=[common], help="headline, findings, README blocks")
    p.add_argument("--out", type=Path, default=Path("data/outputs"))
    p.add_argument("--readme", type=Path, default=Path("README.md"))
    p.add_argument("--figure", type=Path, default=Path("docs/img/decomposition.svg"))
    p = sub.add_parser(
        "refresh-all", parents=[common], help="weekly refresh: every stage, then an outcome file"
    )
    p.add_argument("--out", type=Path, default=Path("data/outputs"))
    p.add_argument("--readme", type=Path, default=Path("README.md"))
    p.add_argument("--figure", type=Path, default=Path("docs/img/decomposition.svg"))
    p.add_argument("--site-dir", type=Path, default=Path("build/site"))
    p.add_argument(
        "--simulate-failure",
        action="store_true",
        help="skip the pipeline and report a fake failure (tests the issue path)",
    )
    p = sub.add_parser("release-assets", parents=[common], help="package snapshots for a Release")
    p.add_argument("--release-dir", type=Path, default=Path("build/release"))
    p.add_argument(
        "--all", action="store_true", help="every manifest version (default: last refresh only)"
    )
    p = sub.add_parser("site", parents=[common], help="build the static site")
    p.add_argument("--out", type=Path, default=Path("data/outputs"))
    p.add_argument("--site-dir", type=Path, default=Path("build/site"))
    return parser


def _print_revisions(rows: Sequence[object], n_alerts: int) -> None:
    print(f"{len(rows)} file(s) diffed against their previous release; {n_alerts} alert(s)")
    for r in rows:
        print(f"  {r}")


def run(args: argparse.Namespace) -> int:
    cfg = load_sources(args.sources)
    analysis = load_analysis(args.analysis)

    if args.command == "sources":
        for f in cfg.files():
            print(f"{f.repo}@{f.branch}:{f.path}")
        return 0

    if args.command in {"refresh", "backfill", "fetch"}:
        client = client_from_env(cfg)
        try:
            ing = Ingestor(cfg, args.data_dir, client)
            if args.command == "fetch":
                paths = ing.fetch_latest()
                history = ing.fetch_history("ai_share")
                print(
                    f"{len(paths)} snapshot(s) present and verified "
                    f"(+ {history} AI-share release(s) for revision ranges)"
                )
                return 0
            changed = (
                ing.refresh()
                if args.command == "refresh"
                else ing.backfill(args.source, args.releases)
            )
        finally:
            client.close()
        new = [c.current.path for c in changed]
        print(f"{len(new)} new upstream version(s): {', '.join(new) or 'none'}")
        rows, alerts = record_revisions(changed, args.data_dir, analysis.revisions)
        _print_revisions(rows, len(alerts))
        if args.command == "refresh" and args.fail_on_alert and len(alerts):
            return EXIT_REVISION_ALERT
        return 0

    if args.command in {"validate", "load"}:
        inputs = (
            inputs_from_dir(cfg, args.input_dir)
            if args.input_dir
            else inputs_from_manifest(cfg, args.data_dir)
        )
        frames = validate_all(inputs, cfg, analysis, args.data_dir / "reports" / "validation.json")
        print(f"{len(inputs)} file(s) passed validation")
        if args.command == "load":
            counts = load_duckdb(frames, args.db)
            print("loaded " + ", ".join(f"raw.{k}={v:,}" for k, v in counts.items()))
        return 0

    if args.command == "analyze":
        out = run_analysis(args.db, args.data_dir, analysis, args.out)
        print(f"wrote {out.summary}, {out.daily}, {out.chart_svg}")
        return 0

    if args.command == "trends":
        summary = run_trends(args.db, args.data_dir, analysis, args.out)
        print(f"trends through {summary['latest']} written to {args.out}")
        return 0

    if args.command == "validate-method":
        study = write_study(analysis.breaks, args.study)
        nb, br = study["no_break"], study["break"]
        print(
            f"false-break rate {nb['false_break_rate']:.0%} (expected {nb['expected_rate']:.0%}); "
            f"date-interval coverage {br['date_interval_coverage']:.0%} "
            f"(nominal {br['nominal_coverage']:.0%}); median date error "
            f"{br['median_error_weeks']} weeks"
        )
        return 0

    if args.command == "refresh-all":
        if args.simulate_failure:
            outcome = simulated_outcome()
        else:
            client = client_from_env(cfg)
            try:
                run_paths = Paths(
                    args.data_dir, args.db, args.dbt_dir, args.out, args.readme, args.figure,
                    args.site_dir,
                )  # fmt: skip
                outcome = refresh_all(cfg, analysis, run_paths, client)
            finally:
                client.close()
        outcome_path, issue_path = write_outcome(outcome, args.data_dir)
        print(f"status={outcome.status} stage={outcome.stage}: {outcome.title}")
        print(f"wrote {outcome_path} and {issue_path}")
        return 0  # the workflow acts on outcome.json; failures are reported, not raised

    if args.command == "release-assets":
        outcome_file: Path | None = None if args.all else args.data_dir / "reports" / "outcome.json"
        release_rows = select_rows(args.data_dir, outcome_file)
        assets = build_release(release_rows, args.data_dir, args.release_dir)
        print(f"{len(assets)} asset(s) in {args.release_dir}")
        return 0

    if args.command == "report":
        report = write_report(args.out, args.data_dir, analysis, args.readme, args.figure)
        print(report["headline"])
        return 0

    if args.command == "site":
        pages = write_site(args.db, args.out, analysis, args.site_dir)
        print(f"built {len(pages)} page(s) in {args.site_dir}")
        return 0

    variables = dbt_vars(cfg, analysis)
    if args.command == "build":
        run_dbt(["build"], args.dbt_dir, args.db, variables)
    else:
        run_dbt(["docs", "generate"], args.dbt_dir, args.db, variables)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return run(args)
    except (
        ConfigError,
        IngestError,
        ValidationError,
        BuildError,
        DecompositionError,
        BreakError,
        ReadmeError,
        FileNotFoundError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
