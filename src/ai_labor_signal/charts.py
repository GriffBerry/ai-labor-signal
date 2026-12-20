"""Vega-Lite chart specs built in Python (ADR-0005), rendered to static SVG with vl-convert.

Colors follow the validated reference palette: categorical slot 1 (blue) for AI postings,
slot 2 (orange) for all postings, primary ink for the total. Orange sits just under 3:1
contrast on white, so every chart ships with a table twin (the summary CSV; a table view on
the site).
"""

from __future__ import annotations

from typing import Any

import pandas as pd

NUMERATOR = "AI postings (numerator)"
DENOMINATOR = "All postings (denominator)"
TOTAL = "AI share (total)"
BLUE, ORANGE = "#257de0", "#f47230"
INK, INK_2, GRID, BASELINE, SURFACE = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#ffffff"
FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'
VEGA_LITE_SCHEMA = "https://vega.github.io/schema/vega-lite/v5.json"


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


def decomposition_spec(summary: pd.DataFrame) -> dict[str, Any]:
    rows = decomposition_rows(summary)
    windows = list(dict.fromkeys(r["window_title"] for r in rows))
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
        "title": "Change, log points (100 × Δ ln)",  # noqa: RUF001 - intended symbol
        "axis": {"grid": True, "tickCount": 6},
        # Pixel padding so markers at the domain edge are never clipped.
        "scale": {"zero": True, "nice": True, "padding": 14},
    }
    bars = {"filter": f"datum.component != '{TOTAL}'"}
    return {
        "$schema": VEGA_LITE_SCHEMA,
        "title": {
            "text": "What moved the AI share of job postings: AI postings or all postings?",
            "subtitle": [
                "Bars add up to the diamond (change in AI share). Whiskers: range across "
                "smoothing windows and past data revisions.",
                "Source: Indeed Hiring Lab (CC BY 4.0). Share of Indeed postings, not jobs; "
                "AI keywords include data-science terms.",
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
            "layer": [
                {
                    "transform": [bars],
                    "mark": {"type": "bar", "height": 10, "cornerRadiusEnd": 4},
                    "encoding": {
                        "y": y,
                        "yOffset": {"field": "component", "sort": [NUMERATOR, DENOMINATOR]},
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
                        "yOffset": {"field": "component", "sort": [NUMERATOR, DENOMINATOR]},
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
            ],
        },
        "resolve": {"scale": {"x": "independent"}},
        "config": {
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
        },
    }


def render_svg(spec: dict[str, Any]) -> str:
    import vl_convert as vlc  # imported lazily: only needed when rendering

    svg: str = vlc.vegalite_to_svg(spec, vl_version="5.21")
    return svg
