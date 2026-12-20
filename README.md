# ai-labor-signal

[![CI](https://github.com/YOUR-USERNAME/ai-labor-signal/actions/workflows/ci.yml/badge.svg)](https://github.com/YOUR-USERNAME/ai-labor-signal/actions/workflows/ci.yml)

> **Status: in progress (phases P1–P2 of Tier 1 done: pipeline and decomposition).** Findings go into this memo in P3. This memo fills in as the analysis lands. Every number here will trace to a tested function or dbt model.

**The question.** Indeed's AI share of job postings has risen across rich economies. A share has two moving parts: AI postings (the numerator) and all postings (the denominator). Tech hiring fell sharply from 2022, so a rising share could mean employers want more AI work, or just that everything else shrank. This project splits each country's change in AI share into those two effects.

## 1. The answer
*Pending (phase P2).*

## 2. One chart
*Pending (phase P2).*

## 3. Three findings, each with a range
*Pending (phase P2).*

## 4. What this can't tell you
- **It's Indeed postings, not jobs or hires.** Postings are a demand signal from one job site.
- **"AI" includes data-science terms.** Hiring Lab counts postings with keywords such as "Machine Learning", "Data Science" and "Artificial Intelligence", so the metric mixes AI roles with data roles.
- **No causal claims.** Timing that lines up with ChatGPT's release (Nov 30, 2022) is described, not attributed.
- **Generative AI can't be separated out.** Hiring Lab removed its GenAI series in Aug 2025 (last data: June 28, 2025).
- **One untested assumption:** the share's denominator is the same posting universe as Hiring Lab's "total postings" index. Public files can't confirm it. See [docs/recon.md](docs/recon.md).
- **Numbers get revised.** Hiring Lab revises recent months in most releases, sometimes by about 1 percentage point. "Live" means refreshed when Indeed publishes (roughly monthly for the AI share), not real-time.

## 5. How it works
```
ingest -> immutable snapshots -> validate -> transform (staging -> marts) -> analysis -> static site
                                    |
                          revision detection
```
The data are small: ~26k rows of AI share, ~45k rows of country indexes, and ~1.4M rows of sector indexes, of which only 2 sectors are used. That's under 100 MB in all, so the stack is DuckDB and Python on a laptop. No orchestrator or cloud warehouse. See [ADR-0001](docs/decisions/0001-scope-and-stack.md).

## 6. Run it
```bash
make all
```
Requires [uv](https://docs.astral.sh/uv/). uv installs Python 3.12 and every dependency from `uv.lock`. `make all` runs lint, types and tests, then rebuilds the warehouse from the exact upstream versions pinned in [`data/manifest.csv`](data/manifest.csv), so the same inputs come back every time. `make refresh` pulls the latest releases instead. Data definitions: [docs/data-dictionary.md](docs/data-dictionary.md).

## 7. Key decisions
| ADR | Decision |
|---|---|
| [0001](docs/decisions/0001-scope-and-stack.md) | Right-sized scope and stack |
| [0002](docs/decisions/0002-ingestion-and-snapshots.md) | Commit-pinned downloads and immutable snapshots |
| [0003](docs/decisions/0003-seasonal-treatment.md) | Raw share × non-seasonally-adjusted index, compared year over year |
| [0004](docs/decisions/0004-dbt-duckdb.md) | dbt-duckdb for transforms |
| [0005](docs/decisions/0005-static-site.md) | Plain HTML + pinned Vega-Lite site |
| [0006](docs/decisions/0006-revision-alerting.md) | Revision alert thresholds |

## 8. Attribution
Data: **Indeed Hiring Lab**, [AI Tracker](https://github.com/hiring-lab/ai-tracker) and [Job Postings Index](https://github.com/hiring-lab/data), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). This project is independent and not affiliated with or endorsed by Indeed. Code: MIT (see [LICENSE](LICENSE)).
