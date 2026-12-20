# ADR-0005: Plain HTML + pinned Vega-Lite site

- Status: accepted
- Date: 2026-12-20

## Context
The site has ~5 pages: home (headline), decomposition, countries, track record (Tier 2) and methodology. It must load fast on a phone, deploy to GitHub Pages, and show headline text from deterministic templates.

## Decision
- **Pages:** plain HTML rendered by Python + Jinja2 at build time.
- **Charts:** Vega-Lite specs, built in Python and rendered in the browser by **vega-embed loaded from a CDN with exact pinned versions** and Subresource Integrity hashes.
- **Data:** small JSON files emitted from marts.
- **Headline sentences:** fixed Jinja templates filled with tested numbers. No LLM anywhere in the build.
- **Deploy:** the GitHub Actions Pages workflow.

Why: one language (Python) for the whole build, no Node toolchain, tiny pages, and every chart spec can be unit-tested as a dict.

## Alternatives rejected
- **Observable Framework:** polished, but it adds Node, npm and a second lockfile to a Python repo. That's two toolchains for five pages.
- **Streamlit / Dash:** they need a running server, which Pages can't host, and they're slow on phones.
- **matplotlib PNGs only:** simple, but not responsive and not interactive.

## Implementation notes (P3, 2026-12-20)
- **Pinned versions:** vega 6.4.3, vega-lite 6.4.3 and vega-embed 7.5.0 from jsDelivr, each with a sha384 Subresource Integrity hash computed from the served file. The static README figure is rendered by vl-convert at Vega-Lite 6.4, so static and interactive charts come from the same version.
- **Specs are embedded in each page**, not fetched. Pages then work from any host, and each page is one request plus three cached scripts. Country data are weekly points folded in the browser (~160 KB uncompressed for nine charts).
- **Every chart has a table twin** on the same page. If the scripts fail to load, each chart shows a message pointing to the table instead of an empty box.
- **Deploy:** `.github/workflows/pages.yml` rebuilds everything from the manifest-pinned versions and fails if the committed README's numbers differ from what the code produces.
