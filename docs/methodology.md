# Methodology

Every setting below lives in `config/analysis.toml` and was fixed before any result was computed. Later changes are logged in `CHANGELOG.md`.

## 1. The question as arithmetic
Indeed publishes the AI share of postings:

s = 100 × A / T

- A = postings containing AI keywords
- T = all postings
- s is in percent

Indeed doesn't publish A, but it does publish T as an index (100 on 2020-02-01).

## 2. Implied AI postings index
If s is a raw ratio (inferred, not documented; docs/recon.md §2), then s × T_index is proportional to A. Rescaled to the base date:

Â_t = 100 × (s_t × T^NSA_t) / (s_0 × T^NSA_0)

Â is an index of AI postings, 100 on 2020-02-01. We use the **not seasonally adjusted** total (ADR-0003), because the share also looks unadjusted. The unknown scale factor between Â and A cancels in every change below.

## 3. The exact split
Logs turn the ratio into a difference: ln s = ln A − ln T + const. So between two dates,

**Δ ln s = Δ ln A − Δ ln T**

| Term | Name | Reads as |
|---|---|---|
| Δ ln s | share change | how much the AI share moved |
| Δ ln A | **numerator effect** | AI postings themselves grew or shrank |
| −Δ ln T | **denominator effect** | the overall market shrank (positive) or grew (negative) |

The two effects add up to the share change **exactly**. There's no interaction term to split arbitrarily, which is why logs beat level differences here.

Units: results are shown in **log points** (100 × Δ ln). For small changes a log point is about 1%. For large ones it isn't (+69 log points is a doubling), so the site also shows start and end shares.

Analogy: a class's pass rate can rise because more students passed, or because fewer students sat the exam. Logs let you add those two causes up exactly.

## 4. Smoothing
Both series are already 7-day trailing averages. Each endpoint is the **mean of ln(value) over the trailing 28 days** (a geometric mean). Averaging logs is linear, so the identity in §3 still holds exactly after smoothing.

## 5. Comparison windows
- **Year over year:** latest date vs. 364 days earlier. 364 = 52 weeks, so both ends fall on the same weekday and in the same season. Seasonal factors cancel without our having to estimate them.
- **Since ChatGPT (released 2022-11-30):** latest date vs. the date a whole number of 364-day steps earlier that lands closest to 2022-11-30. This keeps the ends seasonally matched; the start may sit a few days off the release date. The window title shows the exact dates.

## 6. Ranges
The point estimate uses 28-day endpoints. The reported range is:

1. **Smoothing sensitivity:** the min and max of each effect across 14-, 28- and 56-day endpoints, **widened by**
2. **a revision allowance:** per country, the largest change any later release made to an earlier release's final 28-day endpoint, in ln(share). This is measured over every past `AI_posting.csv` release we hold (18 at the start). Revisions move the share, so the allowance widens the share change and numerator effect, not the denominator effect.

These ranges are a stress test, not a confidence interval. Indeed's postings are close to a census of its own site, so sampling error isn't the main uncertainty; smoothing and revisions are.

## 7. Daily series
For charts over time, the same year-over-year split is computed for every day with enough history (from 2021-02-26 onward: 364 + 28 days after the base date).

## 8. What can bias this
- **Denominator mismatch (unverified):** the split assumes the share's denominator is the same posting universe as the "total postings" index.
- **Smoothing order:** the share is a 7-day average of a ratio (or a ratio of 7-day sums; Indeed doesn't say). A product of two 7-day averages isn't exactly the 7-day average of the product. The error is second-order for slowly moving series.
- **Seasonal-treatment assumption:** if the share turns out to be seasonally adjusted, year-over-year windows still cancel most of the mismatch.
- **Keyword drift:** if Indeed's AI keyword list changes, the numerator changes with it. This is a definition change, not demand. Canada's rise to ~20% is a candidate to watch.
- **Revisions to the total index** aren't in the range yet: only one version of each index file is snapshotted. Future refreshes add history.
