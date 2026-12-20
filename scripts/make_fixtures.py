"""Rebuild tests/fixtures/upstream/ from commit-pinned upstream files (run by hand, needs network).

Fixtures are small trimmed slices of real Hiring Lab data (CC BY 4.0): 2 countries, 60 days,
the 2 focus sectors plus 1 extra sector, so the filtering is exercised.
Usage: uv run python scripts/make_fixtures.py
"""

from __future__ import annotations

import io
from pathlib import Path

import pandas as pd

from ai_labor_signal.ingest import GitHubClient

AI_SHA = "b4c8b821c786ff2b2f567a96651da83ec8f549aa"  # hiring-lab/ai-tracker, 2026-12-16
DATA_SHA = "f3af731060673a4f4f4647e371dda8da31c2abdf"  # hiring-lab/data, 2026-12-11
COUNTRIES = ("US", "GB")
START, END = "2020-02-01", "2020-03-31"
SECTORS = ("Software Development", "Data & Analytics", "Accounting")
OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "upstream"


def trim(raw: bytes, **filters: tuple[str, ...]) -> str:
    df = pd.read_csv(io.BytesIO(raw), dtype=str)
    df = df[(df["date"] >= START) & (df["date"] <= END)]
    for col, allowed in filters.items():
        df = df[df[col].isin(allowed)]
    return df.to_csv(index=False, lineterminator="\n")


def main() -> None:
    client = GitHubClient(
        "ai-labor-signal-fixtures/0.1 (+https://github.com/GriffBerry/ai-labor-signal)"
    )
    OUT.mkdir(parents=True, exist_ok=True)
    raw = client.download("hiring-lab/ai-tracker", AI_SHA, "AI_posting.csv")
    (OUT / "AI_posting.csv").write_text(trim(raw, jobcountry=COUNTRIES))
    for c in COUNTRIES:
        (OUT / c).mkdir(exist_ok=True)
        agg = f"{c}/aggregate_job_postings_{c}.csv"
        (OUT / agg).write_text(trim(client.download("hiring-lab/data", DATA_SHA, agg)))
        sec = f"{c}/job_postings_by_sector_{c}.csv"
        (OUT / sec).write_text(
            trim(client.download("hiring-lab/data", DATA_SHA, sec), display_name=SECTORS)
        )
    client.close()
    print(f"wrote fixtures to {OUT}")


if __name__ == "__main__":
    main()
