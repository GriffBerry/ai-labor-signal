"""Command-line entry point. Later phases add ingest, validate, build and report commands."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from ai_labor_signal.config import load_sources

DEFAULT_SOURCES = Path("config/sources.toml")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ai-labor-signal")
    sub = parser.add_subparsers(dest="command", required=True)
    p_sources = sub.add_parser("sources", help="list every upstream file the pipeline reads")
    p_sources.add_argument("--config", type=Path, default=DEFAULT_SOURCES)

    args = parser.parse_args(argv)
    if args.command == "sources":
        cfg = load_sources(args.config)
        for f in cfg.files():
            print(f"{f.repo}@{f.branch}:{f.path}")
    return 0
