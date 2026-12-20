"""Build the static site (ADR-0005): Jinja2 pages, chart specs embedded inline, charts drawn in
the browser by vega-embed loaded from a CDN with pinned versions and integrity hashes.

Specs are embedded rather than fetched, so pages work from any host (or straight from disk)
and each page is one request plus three cached scripts.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
from jinja2 import Environment, PackageLoader, StrictUndefined, select_autoescape

from ai_labor_signal.charts import (
    COUNTRY_NAMES,
    country_levels_spec,
    decomposition_panel_spec,
    sigma_spec,
    trend_spec,
    window_title,
)

REPO_URL = "https://github.com/GriffBerry/ai-labor-signal"


@dataclass(frozen=True)
class Script:
    src: str
    integrity: str


# Exact versions; hashes computed from the jsDelivr files on 2026-12-20.
SCRIPTS = (
    Script(
        "https://cdn.jsdelivr.net/npm/vega@6.4.3/build/vega.min.js",
        "sha384-/yjQPSJPwDPzA24VSWHl5qESFghuFj7+I9o74WrfdltHFzDtjE5KfFcr4jQqVE2T",
    ),
    Script(
        "https://cdn.jsdelivr.net/npm/vega-lite@6.4.3/build/vega-lite.min.js",
        "sha384-9/70gNCfOu6G7xXvkdreMfuqAEsoaGJVXV2BN/JLRXkSmcGvnMqtsRx8HZtUWAvI",
    ),
    Script(
        "https://cdn.jsdelivr.net/npm/vega-embed@7.5.0/build/vega-embed.min.js",
        "sha384-knIuhlv6KXKTVw5eBsPAWjsdij+tLDTNHnXafdPuZwVJBUhXfdBcwGasaN2IwkF7",
    ),
)

BASE_PAGES = (
    ("index.html", "Overview"),
    ("decomposition.html", "Decomposition"),
    ("countries.html", "Countries"),
    ("methodology.html", "Method & limits"),
)
TRENDS_PAGE = ("trends.html", "Trends")


@dataclass(frozen=True)
class TrendsInputs:
    text: dict[str, Any]
    summary: dict[str, Any]
    breaks: pd.DataFrame
    growth: pd.DataFrame
    curves: pd.DataFrame
    sigma: pd.DataFrame
    study: dict[str, Any] | None


def trends_context(t: TrendsInputs) -> dict[str, Any]:
    reference = t.summary["reference_date"]
    primary = t.breaks[t.breaks["sample"] == "primary"].set_index("country")
    sens = t.breaks[t.breaks["sample"] == "sensitivity"].set_index("country")
    growth = t.growth.set_index("country")
    both = t.curves[["share_pct", "trend_pct"]]
    y_domain = (float(both.min().min()) * 0.9, float(both.max().max()) * 1.1)
    rows, specs = [], []
    for code in sorted(primary.index):
        b, g = primary.loc[code], growth.loc[code]
        rows.append(
            {
                "name": COUNTRY_NAMES.get(code, code),
                "break_date": b["break_date"],
                "weeks": int(b["weeks_from_reference"]),
                "break_2019": sens.loc[code, "break_date"] if code in sens.index else "n/a",
                "slope_before": b["slope_before"],
                "slope_after": b["slope_after"],
                **{k: g[k] for k in ("before", "before_low", "before_high", "after",
                                     "after_low", "after_high", "change", "change_low",
                                     "change_high")},
            }
        )  # fmt: skip
        spec = trend_spec(t.curves, code, str(b["break_date"]), reference, y_domain)
        specs.append(({"code": code, "name": COUNTRY_NAMES.get(code, code)}, spec_json(spec)))
    anchors = list(t.summary["ranks"])
    rank_rows = [
        {
            "name": COUNTRY_NAMES.get(c, c),
            "cells": [(t.summary["ranks"][a][c], t.summary["shares_pct"][a][c]) for a in anchors],
        }
        for c in sorted(
            t.summary["ranks"][anchors[-1]], key=lambda c: t.summary["ranks"][anchors[-1]][c]
        )
    ]
    return {
        "trend_text": t.text,
        "trend_rows": rows,
        "trend_specs": specs,
        "sigma_spec": spec_json(sigma_spec(t.sigma, reference)),
        "sigma_points": t.summary["sigma"],
        "beta": t.summary["beta"],
        "rank_anchors": anchors,
        "rank_rows": rank_rows,
        "kendall": t.summary["kendall_tau"],
        "study": t.study,
        "reference": reference,
    }


def spec_json(spec: dict[str, Any]) -> str:
    """JSON safe to place inside a <script> element."""
    return json.dumps(spec, separators=(",", ":")).replace("</", "<\\/")


def _env() -> Environment:
    env = Environment(
        loader=PackageLoader("ai_labor_signal", "templates"),
        autoescape=select_autoescape(["html", "j2"]),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["lp"] = lambda x: f"{100 * float(x):+.0f}".replace("-", "\u2212")
    env.filters["pct2"] = lambda x: f"{float(x):.2f}%"
    return env


def table_rows(summary: pd.DataFrame) -> list[dict[str, Any]]:
    rows = []
    for _, r in summary.sort_values(["window", "country"]).iterrows():
        rows.append(
            {
                "window": window_title(r),
                "country": COUNTRY_NAMES.get(str(r["country"]), str(r["country"])),
                **{k: r[k] for k in summary.columns if k not in {"country", "window"}},
            }
        )
    return rows


def country_rows(levels: pd.DataFrame, summary: pd.DataFrame) -> list[dict[str, Any]]:
    latest = levels.sort_values("date").groupby("country").tail(1).set_index("country")
    yoy = summary[summary["window"] == "yoy"].set_index("country")
    out = []
    for code in sorted(latest.index):
        out.append(
            {
                "code": code,
                "name": COUNTRY_NAMES.get(code, code),
                "date": pd.Timestamp(latest.loc[code, "date"]).strftime("%Y-%m-%d"),
                "ai_index": float(latest.loc[code, "implied_ai_index"]),
                "total_index": float(latest.loc[code, "total_index_nsa"]),
                "share_end": float(yoy.loc[code, "share_end_pct"]) if code in yoy.index else None,
            }
        )
    return out


def build_site(
    report: dict[str, Any],
    summary: pd.DataFrame,
    levels: pd.DataFrame,
    reference_window: str,
    out_dir: Path,
    static_svg: Path | None = None,
    trends: TrendsInputs | None = None,
) -> list[Path]:
    env = _env()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    (out_dir / "assets").mkdir(parents=True)
    css = (Path(__file__).parent / "templates" / "site.css").read_text()
    (out_dir / "assets" / "site.css").write_text(css)
    if static_svg is not None and static_svg.exists():
        shutil.copy(static_svg, out_dir / "assets" / "decomposition.svg")

    specs = {
        "yoy": spec_json(decomposition_panel_spec(summary, "yoy")),
        "since": spec_json(decomposition_panel_spec(summary, reference_window)),
    }
    first = summary.iloc[0]
    titles = {
        "yoy": window_title(summary[summary["window"] == "yoy"].iloc[0]),
        "since": window_title(summary[summary["window"] == reference_window].iloc[0]),
    }
    countries = country_rows(levels, summary)
    both = levels[["implied_ai_index", "total_index_nsa"]]
    y_domain = (float(both.min().min()) * 0.9, float(both.max().max()) * 1.1)
    country_specs = [
        (c, spec_json(country_levels_spec(levels, c["code"], y_domain))) for c in countries
    ]
    pages = (*BASE_PAGES[:3], TRENDS_PAGE, BASE_PAGES[3]) if trends is not None else BASE_PAGES
    common = {
        "report": report,
        "health": report["health"],
        "pages": pages,
        "scripts": SCRIPTS,
        "repo_url": REPO_URL,
        "specs": specs,
        "titles": titles,
        "rows": table_rows(summary),
        "countries": countries,
        "country_specs": country_specs,
        "data_through": first["end_date"],
    }
    if trends is not None:
        common.update(trends_context(trends))
    written = []
    for filename, _ in pages:
        template = env.get_template(filename + ".j2")
        html = template.render(current=filename, **common)
        path = out_dir / filename
        path.write_text(html)
        written.append(path)
    (out_dir / ".nojekyll").write_text("")
    return written
