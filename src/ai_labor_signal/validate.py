"""Schemas for the three upstream file types. Any surprise fails loudly.

Each check guards a fact the analysis relies on: exact column names, value ranges, one row
per key, no missing days, the index base date equal to 100, and the sectors we use present
under their exact names. If Hiring Lab renames, drops or reshapes anything, the refresh
stops here instead of publishing a wrong chart.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np
import pandas as pd
import pandera.pandas as pa
from pandera.errors import SchemaError, SchemaErrors

VARIABLES = ("total postings", "new postings")
AI_SHARE_COLUMNS = ("date", "jobcountry", "AI_share_postings")
INDEX_COLUMNS = (
    "date",
    "jobcountry",
    "indeed_job_postings_index_SA",
    "indeed_job_postings_index_NSA",
    "variable",
)
SECTOR_COLUMNS = ("date", "jobcountry", "indeed_job_postings_index", "variable", "display_name")
# Index values are % of the Feb 1, 2020 level. 0 or 1000+ would mean a broken file.
INDEX_RANGE = (0.0, 1000.0)
BASE_TOLERANCE = 0.01


class ValidationError(ValueError):
    """A source file broke its schema. The message lists the first failures."""

    def __init__(self, label: str, details: str) -> None:
        super().__init__(f"{label}: validation failed\n{details}")
        self.label = label
        self.details = details


def read_raw(path: Path) -> pd.DataFrame:
    """Read every column as text; the schema does all type coercion, so bad values fail there."""
    return pd.read_csv(path, dtype=str)


def daily_complete(df: pd.DataFrame, groups: Sequence[str]) -> bool:
    """True if every group has exactly one row per day between its first and last date."""
    for _, g in df.groupby(list(groups)):
        dates = g["date"]
        span = (dates.max() - dates.min()).days + 1
        if dates.nunique() != len(dates) or span != len(dates):
            return False
    return True


def _frame_check(fn: Callable[[pd.DataFrame], bool], error: str) -> pa.Check:
    return pa.Check(fn, error=error)


def _date_column() -> pa.Column:
    latest = pd.Timestamp.today().normalize() + pd.Timedelta(days=1)
    return pa.Column(
        "datetime64[ns]",
        checks=[pa.Check.ge(pd.Timestamp("2019-01-01")), pa.Check.le(latest)],
        coerce=True,
        nullable=False,
    )


def ai_share_schema(countries: Sequence[str]) -> pa.DataFrameSchema:
    expected = set(countries)
    return pa.DataFrameSchema(
        {
            "date": _date_column(),
            "jobcountry": pa.Column(str, pa.Check.isin(sorted(expected)), nullable=False),
            # Percent, not a fraction (docs/recon.md section 3).
            "AI_share_postings": pa.Column(
                float, pa.Check.in_range(0.0, 100.0), coerce=True, nullable=False
            ),
        },
        strict=True,
        unique=["date", "jobcountry"],
        report_duplicates="all",
        checks=[
            _frame_check(
                lambda df: set(df["jobcountry"]) == expected,
                f"countries must be exactly {sorted(expected)}",
            ),
            _frame_check(
                lambda df: daily_complete(df, ["jobcountry"]), "every country needs every day"
            ),
        ],
        name="ai_share",
    )


def _base_is_100(df: pd.DataFrame, base: pd.Timestamp, columns: Sequence[str]) -> bool:
    at_base = df[df["date"] == base]
    if at_base.empty:
        return False
    return bool(((at_base[list(columns)] - 100.0).abs() <= BASE_TOLERANCE).all().all())


def index_schema(country: str, base_date: str) -> pa.DataFrameSchema:
    base = pd.Timestamp(base_date)
    value = pa.Column(float, pa.Check.in_range(*INDEX_RANGE), coerce=True, nullable=False)
    return pa.DataFrameSchema(
        {
            "date": _date_column(),
            "jobcountry": pa.Column(str, pa.Check.isin([country]), nullable=False),
            "indeed_job_postings_index_SA": value,
            "indeed_job_postings_index_NSA": value,
            "variable": pa.Column(str, pa.Check.isin(VARIABLES), nullable=False),
        },
        strict=True,
        unique=["date", "variable"],
        report_duplicates="all",
        checks=[
            _frame_check(
                lambda df: set(df["variable"]) == set(VARIABLES),
                f"both variables required: {VARIABLES}",
            ),
            _frame_check(lambda df: daily_complete(df, ["variable"]), "every day required"),
            _frame_check(
                lambda df: _base_is_100(
                    df, base, ["indeed_job_postings_index_SA", "indeed_job_postings_index_NSA"]
                ),
                f"index must equal 100 on {base_date}",
            ),
        ],
        name=f"postings_index_{country}",
    )


def sector_schema(country: str, sectors: Sequence[str], base_date: str) -> pa.DataFrameSchema:
    base = pd.Timestamp(base_date)
    required = set(sectors)

    def focus(df: pd.DataFrame) -> pd.DataFrame:
        return df[df["display_name"].isin(required)]

    return pa.DataFrameSchema(
        {
            "date": _date_column(),
            "jobcountry": pa.Column(str, pa.Check.isin([country]), nullable=False),
            # Only finite numbers here: Hiring Lab publishes small negative values for some
            # non-focus sectors (spring 2020, "new postings"; docs/recon.md). The strict range
            # check below applies to the sectors we actually use.
            "indeed_job_postings_index": pa.Column(
                float, pa.Check(lambda s: np.isfinite(s)), coerce=True, nullable=False
            ),
            "variable": pa.Column(str, pa.Check.isin(VARIABLES), nullable=False),
            "display_name": pa.Column(str, nullable=False),
        },
        strict=True,
        unique=["date", "variable", "display_name"],
        report_duplicates="all",
        checks=[
            _frame_check(
                lambda df: bool(focus(df)["indeed_job_postings_index"].between(*INDEX_RANGE).all()),
                f"focus sector index must be within {INDEX_RANGE}",
            ),
            _frame_check(
                lambda df: (
                    set(zip(focus(df)["display_name"], focus(df)["variable"], strict=True))
                    == {(s, v) for s in required for v in VARIABLES}
                ),
                f"sectors must be present under exact names: {sorted(required)}",
            ),
            _frame_check(
                lambda df: daily_complete(focus(df), ["display_name", "variable"]),
                "focus sectors need every day",
            ),
            _frame_check(
                lambda df: _base_is_100(focus(df), base, ["indeed_job_postings_index"]),
                f"sector index must equal 100 on {base_date}",
            ),
        ],
        name=f"sector_index_{country}",
    )


def _summarize(exc: SchemaErrors | SchemaError, limit: int = 10) -> str:
    cases = exc.failure_cases
    if isinstance(cases, pd.DataFrame) and not cases.empty:
        cols = [c for c in ("column", "check", "failure_case", "index") if c in cases.columns]
        shown = cases[cols].head(limit).to_string(index=False)
        more = len(cases) - limit
        return shown + (f"\n... and {more} more" if more > 0 else "")
    return str(exc)


def run_schema(schema: pa.DataFrameSchema, df: pd.DataFrame, label: str) -> pd.DataFrame:
    """Validate (lazily, to collect every failure) and return the coerced frame."""
    if list(df.columns) != list(schema.columns):
        raise ValidationError(
            label, f"columns {list(df.columns)} != expected {list(schema.columns)}"
        )
    try:
        return schema.validate(df, lazy=True)
    except (SchemaErrors, SchemaError) as exc:
        raise ValidationError(label, _summarize(exc)) from exc


def validate_ai_share(path: Path, countries: Sequence[str]) -> pd.DataFrame:
    return run_schema(ai_share_schema(countries), read_raw(path), str(path))


def validate_index(path: Path, country: str, base_date: str) -> pd.DataFrame:
    return run_schema(index_schema(country, base_date), read_raw(path), str(path))


def validate_sector(
    path: Path, country: str, sectors: Sequence[str], base_date: str
) -> pd.DataFrame:
    return run_schema(sector_schema(country, sectors, base_date), read_raw(path), str(path))
