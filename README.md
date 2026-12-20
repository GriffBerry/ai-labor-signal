# ai-labor-signal

[![CI](https://github.com/YOUR-USERNAME/ai-labor-signal/actions/workflows/ci.yml/badge.svg)](https://github.com/YOUR-USERNAME/ai-labor-signal/actions/workflows/ci.yml)

**Is the rising AI share of job postings employers wanting more AI work, or the rest of the job market shrinking?** Indeed publishes the share of postings that mention AI. A share has two moving parts, and tech hiring fell sharply from 2022, so this project splits each country's change into the two.

**Site:** <https://griffberry.github.io/ai-labor-signal/>

<!-- report:status -->
> Data through **2026-11-30** · last refreshed 2026-12-20 · Data checks passed (16/16 files). Latest AI-share release (2026-12-16) revised 3,998 values; 830 values older than 60 days moved by more than 0.25 pp.
<!-- /report:status -->

## 1. The answer
<!-- report:answer -->
**Since ChatGPT's release, the AI share of Indeed job postings has risen in all 9 countries tracked. In 3 of them (France, Italy, and the Netherlands), a shrinking job market explains at least half of that rise; in the United States it explains about 25%.**
<!-- /report:answer -->

## 2. One chart
![Decomposition of the change in the AI share of Indeed job postings, by country: AI postings (numerator) vs. all postings (denominator), year over year and since ChatGPT](docs/img/decomposition.svg)

## 3. Three findings, each with a range
<!-- report:findings -->
1. Over the past year (to 2026-11-30), growth in AI postings did more than the job market to move the AI share in all 9 countries. In the United States, implied AI postings changed by +68 log points (range +58 to +79).
2. The job market shrank most in the United Kingdom: all postings fell 52% between 2022-12-05 and 2026-11-30, which explains about 48% of the rise in its AI share (range 46% to 52%).
3. In Italy, the data can't tell whether AI postings grew at all since ChatGPT's release: the range runs from −6 to +18 log points.
<!-- /report:findings -->

**Tier 2:** when each country's trend bent, growth before vs. after ChatGPT, convergence and rank stability are on the [Trends page](https://griffberry.github.io/ai-labor-signal/trends.html). That page also shows how we tested our own break method on data with known answers, and why we don't report break-date intervals ([ADR-0008](docs/decisions/0008-break-method-validation.md)).

Values are log points (100 × change in the natural log). Ranges span 14-, 28- and 56-day smoothing, widened by the largest revision Indeed has made to a release's final month ([methodology](docs/methodology.md)).

## 4. What this can't tell you
- **It's Indeed postings, not jobs or hires.** Postings are a demand signal from one job site.
- **"AI" includes data-science terms.** Hiring Lab counts postings with keywords such as "Machine Learning", "Data Science" and "Artificial Intelligence", so the metric mixes AI roles with data roles.
- **No causal claims.** Timing that lines up with ChatGPT's release (Nov 30, 2022) is described, not attributed.
- **AI postings are implied, not counted.** Indeed doesn't publish them. The split assumes the share's denominator is the same set of postings as Hiring Lab's "total postings" index, which public files can't confirm. See [docs/recon.md](docs/recon.md).
- **Keyword definitions can drift.** If Indeed changes which keywords count as AI, the numerator moves with no change in demand. Canada's share has risen far faster than any other country's, and we can't rule this out there.
- **Generative AI can't be separated out.** Hiring Lab removed its GenAI series in Aug 2025 (last data: June 28, 2025).
- **Numbers get revised.** Hiring Lab revises recent months in most releases, sometimes by more than a percentage point. "Live" means refreshed when Indeed publishes (about monthly for the AI share), not real-time.

## 5. How it works
```
GitHub API (latest commit per file)
   -> download pinned to that commit -> immutable snapshot + sha256 (data/manifest.csv)
   -> validate (pandera; fails loudly) -> revision diff vs. previous release (data/revision_log.csv)
   -> DuckDB raw -> dbt staging -> intermediate -> marts (39 dbt tests)
   -> decomposition in Python (exact log split, ranges) -> templated text + charts
   -> README blocks + static site (GitHub Pages)

Every Monday a GitHub Actions job runs all of the above. If anything fails validation it
publishes nothing and opens an issue; if old data was revised past the ADR-0006 thresholds
it publishes and opens an issue.
```
The data are small: ~26k rows of AI share, ~45k rows of country indexes, and ~1.4M rows of sector indexes, of which only 2 sectors are used. That's under 100 MB in all, so the stack is DuckDB and Python on a laptop, with no orchestrator or cloud warehouse ([ADR-0001](docs/decisions/0001-scope-and-stack.md)). Every number in this README is written by `ai-labor-signal report` from tested code. The headline and findings come from fixed templates, never from a language model.

## 6. Run it
```bash
make all
```
Requires [uv](https://docs.astral.sh/uv/). uv installs Python 3.12 and every dependency from `uv.lock`. `make all` runs lint, types and tests, then rebuilds everything from the exact upstream versions pinned in [`data/manifest.csv`](data/manifest.csv): the warehouse, the analysis, this README's numbers and the site (in `build/site/`). The same inputs come back every time. `make refresh` pulls the latest releases instead. Data definitions: [docs/data-dictionary.md](docs/data-dictionary.md).

## 7. Key decisions
| ADR | Decision |
|---|---|
| [0001](docs/decisions/0001-scope-and-stack.md) | Right-sized scope and stack |
| [0002](docs/decisions/0002-ingestion-and-snapshots.md) | Commit-pinned downloads and immutable snapshots |
| [0003](docs/decisions/0003-seasonal-treatment.md) | Raw share × non-seasonally-adjusted index, compared year over year |
| [0004](docs/decisions/0004-dbt-duckdb.md) | dbt-duckdb for transforms |
| [0005](docs/decisions/0005-static-site.md) | Plain HTML + pinned Vega-Lite site |
| [0006](docs/decisions/0006-revision-alerting.md) | Revision alert thresholds |
| [0007](docs/decisions/0007-refresh-automation.md) | Weekly refresh: validate before publishing, auto-issues |
| [0008](docs/decisions/0008-break-method-validation.md) | Break dates without intervals, after a synthetic validation |

## 8. Attribution
Data: **Indeed Hiring Lab**, [AI Tracker](https://github.com/hiring-lab/ai-tracker) and [Job Postings Index](https://github.com/hiring-lab/data), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). This project is independent and not affiliated with or endorsed by Indeed. Code: MIT (see [LICENSE](LICENSE)).
