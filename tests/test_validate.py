from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pandas as pd
import pytest

from ai_labor_signal.validate import (
    ValidationError,
    daily_complete,
    validate_ai_share,
    validate_index,
    validate_sector,
)
from tests.conftest import UPSTREAM

BASE = "2020-02-01"
SECTORS = ("Software Development", "Data & Analytics")
AI = UPSTREAM / "AI_posting.csv"
IDX = UPSTREAM / "US" / "aggregate_job_postings_US.csv"
SEC = UPSTREAM / "US" / "job_postings_by_sector_US.csv"


def corrupt(src: Path, tmp_path: Path, edit: Callable[[pd.DataFrame], pd.DataFrame]) -> Path:
    df = pd.read_csv(src, dtype=str)
    out = tmp_path / src.name
    edit(df).to_csv(out, index=False)
    return out


def test_fixtures_pass_and_are_coerced() -> None:
    ai = validate_ai_share(AI, ["US", "GB"])
    assert len(ai) == 120
    assert str(ai["date"].dtype).startswith("datetime64")
    assert ai["AI_share_postings"].dtype == float
    assert len(validate_index(IDX, "US", BASE)) == 120
    assert len(validate_sector(SEC, "US", SECTORS, BASE)) == 360


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (lambda d: d.rename(columns={"AI_share_postings": "ai_share"}), "columns"),
        (lambda d: pd.concat([d, d.head(1)]), "uniqueness"),
        (lambda d: d.drop(index=5), "every country needs every day"),
        (lambda d: d.assign(AI_share_postings="120"), "in_range"),
        (lambda d: d.assign(AI_share_postings=d["AI_share_postings"].where(d.index != 3)), "null"),
        (
            lambda d: d.assign(AI_share_postings=d["AI_share_postings"].where(d.index != 3, "abc")),
            "coerce_dtype",
        ),
        (lambda d: d[d["jobcountry"] == "US"], "countries must be exactly"),
        (lambda d: d.assign(jobcountry=d["jobcountry"].replace("GB", "UK")), "isin"),
        (
            lambda d: d.assign(date=d["date"].where(d.index != 0, "2099-01-01")),
            "less_than_or_equal",
        ),
    ],
)
def test_ai_share_failures(
    tmp_path: Path, edit: Callable[[pd.DataFrame], pd.DataFrame], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        validate_ai_share(corrupt(AI, tmp_path, edit), ["US", "GB"])


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (
            lambda d: d.assign(
                indeed_job_postings_index_NSA=d["indeed_job_postings_index_NSA"].where(
                    d["date"] != BASE, "99"
                )
            ),
            "equal 100",
        ),
        (lambda d: d[d["date"] != BASE], "equal 100"),
        (lambda d: d[d["variable"] == "total postings"], "both variables"),
        (lambda d: d.assign(jobcountry="GB"), "isin"),
        (lambda d: d.assign(indeed_job_postings_index_SA="-1"), "in_range"),
        (
            lambda d: d.assign(variable=d["variable"].replace("new postings", "fresh postings")),
            "isin",
        ),
    ],
)
def test_index_failures(
    tmp_path: Path, edit: Callable[[pd.DataFrame], pd.DataFrame], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        validate_index(corrupt(IDX, tmp_path, edit), "US", BASE)


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        # A renamed sector must stop the pipeline, not silently drop out of the chart.
        (
            lambda d: d.assign(
                display_name=d["display_name"].replace("Data & Analytics", "Data and Analytics")
            ),
            "exact names",
        ),
        (
            lambda d: d.drop(index=d.index[d["display_name"] == "Software Development"][10]),
            "every day",
        ),
        (lambda d: pd.concat([d, d.tail(1)]), "uniqueness"),
    ],
)
def test_sector_failures(
    tmp_path: Path, edit: Callable[[pd.DataFrame], pd.DataFrame], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        validate_sector(corrupt(SEC, tmp_path, edit), "US", SECTORS, BASE)


def test_error_message_is_readable(tmp_path: Path) -> None:
    path = corrupt(AI, tmp_path, lambda d: d.assign(AI_share_postings="120"))
    with pytest.raises(ValidationError) as info:
        validate_ai_share(path, ["US", "GB"])
    assert str(path) in str(info.value)
    assert "and 110 more" in info.value.details  # 120 failures, first 10 shown


def test_daily_complete() -> None:
    df = pd.DataFrame(
        {"g": ["a", "a", "b"], "date": pd.to_datetime(["2020-01-01", "2020-01-02", "2020-01-05"])}
    )
    assert daily_complete(df, ["g"])
    assert not daily_complete(df.assign(g="a"), ["g"])


def test_negative_values_allowed_outside_focus_sectors(tmp_path: Path) -> None:
    # Hiring Lab publishes small negatives for some non-focus sectors (spring 2020).
    path = corrupt(
        SEC,
        tmp_path,
        lambda d: d.assign(
            indeed_job_postings_index=d["indeed_job_postings_index"].where(
                d["display_name"] != "Accounting", "-2.5"
            )
        ),
    )
    assert len(validate_sector(path, "US", SECTORS, BASE)) == 360


def test_negative_values_fail_in_focus_sectors(tmp_path: Path) -> None:
    path = corrupt(
        SEC,
        tmp_path,
        lambda d: d.assign(
            indeed_job_postings_index=d["indeed_job_postings_index"].where(
                d["display_name"] != "Data & Analytics", "-2.5"
            )
        ),
    )
    with pytest.raises(ValidationError, match="focus sector index must be within"):
        validate_sector(path, "US", SECTORS, BASE)


def test_unpublished_sector_can_be_excused(tmp_path: Path) -> None:
    # Like France: no Data & Analytics sector at all.
    path = corrupt(SEC, tmp_path, lambda d: d[d["display_name"] != "Data & Analytics"])
    with pytest.raises(ValidationError, match="exact names"):
        validate_sector(path, "US", SECTORS, BASE)
    assert len(validate_sector(path, "US", ("Software Development",), BASE)) == 240
