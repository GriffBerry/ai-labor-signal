"""Vega-Lite chart specs built in Python (ADR-0005).

The same builders produce the static README figure (rendered to SVG by vl-convert) and the
interactive site charts (rendered in the browser by vega-embed), pinned to the same
Vega-Lite version so the two never drift.

Colors follow the validated reference palette: categorical slot 1 (blue) for AI postings,
slot 2 (orange) for all postings, primary ink for the total. Orange sits just under 3:1
contrast on white, so every chart ships with a table twin.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

NUMERATOR = "AI postings (numerator)"
DENOMINATOR = "All postings (denominator)"
TOTAL = "AI share (total)"
AI_INDEX = "AI postings (implied)"
ALL_INDEX = "All postings"
BLUE, ORANGE = "#257de0", "#f47230"
INK, INK_2, GRID, BASELINE, SURFACE = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#ffffff"
FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'
VEGA_LITE_VERSION = "6.4"
VEGA_LITE_SCHEMA = "https://vega.github.io/schema/vega-lite/v6.json"
SOURCE_LINE = (
    "Source: Indeed Hiring Lab (CC BY 4.0). Share of Indeed postings, not jobs; "
    "AI keywords include data-science terms."
)
X_TITLE = "Change, log points (100 × Δ ln)"  # noqa: RUF001 - intended symbol

COUNTRY_NAMES = {
    "AU": "Australia",
    "CA": "Canada",
    "DE": "Germany",
    "FR": "France",
    "GB": "United Kingdom",
    "IE": "Ireland",
    "IT": "Italy",
    "NL": "Netherlands",
    "US": "United States",
}


def window_title(row: pd.Series) -> str:
    if row["window"] == "yoy":
        return f"Year over year (to {row['end_date']})"
    ref = str(row["window"]).removeprefix("since_")
    title = "Since ChatGPT" if ref == "2022-11-30" else f"Since {ref}"
    return f"{title} ({row['start_date']} to {row['end_date']})"


def decomposition_rows(summary: pd.DataFrame) -> list[dict[str, Any]]:
    """Long-form rows for the chart, values in log points (100 x change in ln)."""
    yoy = summary[summary["window"] == "yoy"].sort_values("share_change", ascending=False)
    order = {c: i for i, c in enumerate(yoy["country"])}
    rows: list[dict[str, Any]] = []
    for _, r in summary.iterrows():
        title = window_title(r)
        for component, mid, lo, hi in (
            (NUMERATOR, "numerator_effect", "numerator_low", "numerator_high"),
            (DENOMINATOR, "denominator_effect", "denominator_low", "denominator_high"),
            (TOTAL, "share_change", "share_change_low", "share_change_high"),
        ):
            rows.append(
                {
                    "country": r["country"],
                    "order": order.get(r["country"], len(order)),
                    "window_title": title,
                    "window": r["window"],
                    "component": component,
                    "value": round(100 * float(r[mid]), 2),
                    "low": round(100 * float(r[lo]), 2),
                    "high": round(100 * float(r[hi]), 2),
                }
            )
    return rows


def _config() -> dict[str, Any]:
    return {
        "font": FONT,
        "background": SURFACE,
        "view": {"stroke": None},
        "axis": {
            "labelColor": INK_2,
            "titleColor": INK_2,
            "gridColor": GRID,
            "gridWidth": 1,
            "domainColor": BASELINE,
            "tickColor": BASELINE,
            "labelFontSize": 11,
            "titleFontSize": 11,
            "titleFontWeight": "normal",
        },
        "axisY": {"labelColor": INK, "labelFontSize": 12},
        "legend": {"labelColor": INK_2, "labelFontSize": 11},
    }


def _panel_layers() -> list[dict[str, Any]]:
    y = {
        "field": "country",
        "type": "nominal",
        "sort": {"field": "order", "op": "min"},
        "title": None,
        "axis": {"domain": False, "ticks": False, "labelPadding": 8},
    }
    x = {
        "field": "value",
        "type": "quantitative",
        "title": X_TITLE,
        "axis": {"grid": True, "tickCount": 6},
        # Pixel padding so markers at the domain edge are never clipped.
        "scale": {"zero": True, "nice": True, "padding": 14},
    }
    bars = {"filter": f"datum.component != '{TOTAL}'"}
    offset = {"field": "component", "sort": [NUMERATOR, DENOMINATOR]}
    return [
        {
            "transform": [bars],
            "mark": {"type": "bar", "height": 10, "cornerRadiusEnd": 4},
            "encoding": {
                "y": y,
                "yOffset": offset,
                "x": x,
                "color": {
                    "field": "component",
                    "type": "nominal",
                    "scale": {"domain": [NUMERATOR, DENOMINATOR], "range": [BLUE, ORANGE]},
                    "legend": {"orient": "top", "title": None, "symbolType": "square"},
                },
                "tooltip": [
                    {"field": "country"},
                    {"field": "component"},
                    {"field": "value", "title": "log points"},
                    {"field": "low"},
                    {"field": "high"},
                ],
            },
        },
        {
            "transform": [bars],
            "mark": {"type": "rule", "color": INK_2, "strokeWidth": 1},
            "encoding": {
                "y": y,
                "yOffset": offset,
                "x": {"field": "low", "type": "quantitative"},
                "x2": {"field": "high"},
            },
        },
        {
            "mark": {"type": "rule", "color": BASELINE, "strokeWidth": 1},
            "encoding": {"x": {"datum": 0}},
        },
        {
            "transform": [{"filter": f"datum.component == '{TOTAL}'"}],
            "mark": {
                "type": "point",
                "shape": "diamond",
                "filled": True,
                "size": 90,
                "color": INK,
                "stroke": SURFACE,
                "strokeWidth": 2,
            },
            "encoding": {
                "y": y,
                "x": x,
                "tooltip": [
                    {"field": "country"},
                    {"field": "component"},
                    {"field": "value", "title": "log points"},
                ],
            },
        },
    ]


def decomposition_spec(summary: pd.DataFrame) -> dict[str, Any]:
    """Static figure: both windows side by side (README)."""
    rows = decomposition_rows(summary)
    windows = list(dict.fromkeys(r["window_title"] for r in rows))
    return {
        "$schema": VEGA_LITE_SCHEMA,
        "title": {
            "text": "What moved the AI share of job postings: AI postings or all postings?",
            "subtitle": [
                "Bars add up to the diamond (change in AI share). Whiskers: range across "
                "smoothing windows and past data revisions.",
                SOURCE_LINE,
            ],
            "anchor": "start",
            "color": INK,
            "subtitleColor": INK_2,
            "fontSize": 15,
            "subtitleFontSize": 11,
        },
        "data": {"values": rows},
        "facet": {
            "column": {
                "field": "window_title",
                "type": "nominal",
                "sort": windows,
                "title": None,
                "header": {"labelFontSize": 12, "labelColor": INK, "labelAnchor": "start"},
            }
        },
        "spec": {
            "width": 320,
            "height": 46 * len({r["country"] for r in rows}),
            "layer": _panel_layers(),
        },
        "resolve": {"scale": {"x": "independent"}},
        "config": _config(),
    }


def decomposition_panel_spec(summary: pd.DataFrame, window: str) -> dict[str, Any]:
    """One window at full container width (site; panels stack on phones)."""
    rows = [r for r in decomposition_rows(summary) if r["window"] == window]
    if not rows:
        raise ValueError(f"no rows for window {window!r}")
    return {
        "$schema": VEGA_LITE_SCHEMA,
        "data": {"values": rows},
        "width": "container",
        "height": 40 * len({r["country"] for r in rows}),
        "autosize": {"type": "fit-x", "contains": "padding"},
        "layer": _panel_layers(),
        "config": _config(),
    }


def country_levels_spec(
    levels: pd.DataFrame, country: str, y_domain: tuple[float, float] | None = None
) -> dict[str, Any]:
    """Implied AI postings index vs. all postings index (both 100 = 2020-02-01) on a log
    axis, for one country. On a log axis the gap between the lines tracks the AI share."""
    c = levels[levels["country"] == country]
    if c.empty:
        raise ValueError(f"no rows for country {country!r}")
    # Wide rows (one per date) folded into long form in the browser: half the bytes.
    values = [
        {
            "date": pd.Timestamp(r["date"]).strftime("%Y-%m-%d"),
            "ai": round(float(r["implied_ai_index"]), 1),
            "all": round(float(r["total_index_nsa"]), 1),
        }
        for _, r in c.iterrows()
    ]
    return {
        "$schema": VEGA_LITE_SCHEMA,
        "title": {
            "text": COUNTRY_NAMES.get(country, country),
            "anchor": "start",
            "color": INK,
            "fontSize": 13,
        },
        "data": {"values": values},
        "transform": [
            {"fold": ["ai", "all"], "as": ["key", "index"]},
            {
                "calculate": f"datum.key == 'ai' ? '{AI_INDEX}' : '{ALL_INDEX}'",
                "as": "series",
            },
        ],
        "width": "container",
        "height": 170,
        "autosize": {"type": "fit-x", "contains": "padding"},
        "mark": {"type": "line", "strokeWidth": 2, "strokeCap": "round", "strokeJoin": "round"},
        "encoding": {
            "x": {
                "field": "date",
                "type": "temporal",
                "title": None,
                "axis": {"grid": False, "tickCount": 4},
            },
            "y": {
                "field": "index",
                "type": "quantitative",
                # Small multiples share one y-scale so panels compare honestly.
                "scale": {"type": "log", **({"domain": list(y_domain)} if y_domain else {})},
                "title": "Index, 100 = Feb 1, 2020 (log)",
                "axis": {"grid": True, "tickCount": 4},
            },
            "color": {
                "field": "series",
                "type": "nominal",
                "scale": {"domain": [AI_INDEX, ALL_INDEX], "range": [BLUE, ORANGE]},
                "legend": {"orient": "top", "title": None, "symbolType": "stroke"},
            },
            "tooltip": [
                {"field": "date", "type": "temporal"},
                {"field": "series"},
                {"field": "index", "type": "quantitative"},
            ],
        },
        "config": _config(),
    }


def render_svg(spec: dict[str, Any]) -> str:
    import vl_convert as vlc  # imported lazily: only needed when rendering

    svg: str = vlc.vegalite_to_svg(spec, vl_version=VEGA_LITE_VERSION)
    return svg


def _reference_rule(reference: str, label: str) -> dict[str, Any]:
    """Dashed 1.5px reference line in secondary ink, labelled (dataviz reference-line spec)."""
    return {
        "data": {"values": [{"date": reference, "label": label}]},
        "layer": [
            {
                "mark": {"type": "rule", "color": INK_2, "strokeWidth": 1.5, "strokeDash": [6, 4]},
                "encoding": {"x": {"field": "date", "type": "temporal"}},
            },
            {
                "mark": {
                    "type": "text",
                    "align": "left",
                    "baseline": "top",
                    "dx": 4,
                    "dy": 2,
                    "color": INK_2,
                    "fontSize": 10,
                },
                "encoding": {
                    "x": {"field": "date", "type": "temporal"},
                    "y": {"value": 0},
                    "text": {"field": "label"},
                },
            },
        ],
    }


def trend_spec(
    curves: pd.DataFrame,
    country: str,
    break_date: str,
    reference: str,
    y_domain: tuple[float, float],
) -> dict[str, Any]:
    """Weekly AI share (log axis) with the fitted hinge trend, its bend date and ChatGPT."""
    c = curves[curves["country"] == country]
    if c.empty:
        raise ValueError(f"no rows for country {country!r}")
    values = [
        {
            "date": pd.Timestamp(r["date"]).strftime("%Y-%m-%d"),
            "share": round(float(r["share_pct"]), 3),
            "trend": round(float(r["trend_pct"]), 3),
        }
        for _, r in c.iterrows()
    ]
    y = {
        "type": "quantitative",
        "scale": {"type": "log", "domain": list(y_domain)},
        "title": "AI share, % (log)",
        "axis": {"grid": True, "tickCount": 4},
    }
    x = {
        "field": "date",
        "type": "temporal",
        "title": None,
        "axis": {"grid": False, "tickCount": 4},
    }
    return {
        "$schema": VEGA_LITE_SCHEMA,
        "title": {
            "text": f"{COUNTRY_NAMES.get(country, country)} · bent most {break_date}",
            "anchor": "start",
            "color": INK,
            "fontSize": 13,
        },
        "data": {"values": values},  # shared by both line layers
        "width": "container",
        "height": 170,
        "autosize": {"type": "fit-x", "contains": "padding"},
        "layer": [
            {
                "mark": {"type": "line", "strokeWidth": 2, "color": BLUE, "strokeCap": "round"},
                "encoding": {
                    "x": x,
                    "y": {"field": "share", **y},
                    "tooltip": [
                        {"field": "date", "type": "temporal"},
                        {"field": "share", "title": "AI share, %"},
                    ],
                },
            },
            {
                "mark": {"type": "line", "strokeWidth": 1.5, "color": INK},
                "encoding": {"x": x, "y": {"field": "trend", **y}},
            },
            {
                "data": {"values": [{"date": break_date}]},
                "mark": {"type": "rule", "color": INK, "strokeWidth": 1},
                "encoding": {"x": {"field": "date", "type": "temporal"}},
            },
            _reference_rule(reference, "ChatGPT"),
        ],
        "config": _config(),
    }


def sigma_spec(sigma: pd.DataFrame, reference: str) -> dict[str, Any]:
    """Cross-country spread of ln(share) over time (one series, no legend)."""
    values = [
        {"date": pd.Timestamp(r["date"]).strftime("%Y-%m-%d"), "sigma": round(float(r["sigma"]), 4)}
        for _, r in sigma.iterrows()
    ]
    return {
        "$schema": VEGA_LITE_SCHEMA,
        "width": "container",
        "height": 220,
        "autosize": {"type": "fit-x", "contains": "padding"},
        "layer": [
            {
                "data": {"values": values},
                "mark": {"type": "line", "strokeWidth": 2, "color": BLUE, "strokeCap": "round"},
                "encoding": {
                    "x": {
                        "field": "date",
                        "type": "temporal",
                        "title": None,
                        "axis": {"grid": False},
                    },
                    "y": {
                        "field": "sigma",
                        "type": "quantitative",
                        "title": "Spread across countries (SD of ln share)",
                        "scale": {"zero": True},
                        "axis": {"grid": True, "tickCount": 5},
                    },
                    "tooltip": [
                        {"field": "date", "type": "temporal"},
                        {"field": "sigma", "title": "spread"},
                    ],
                },
            },
            _reference_rule(reference, "ChatGPT"),
        ],
        "config": _config(),
    }
