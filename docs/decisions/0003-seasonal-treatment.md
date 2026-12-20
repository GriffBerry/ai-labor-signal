# ADR-0003: Raw share × non-seasonally-adjusted index, compared year over year

- Status: accepted
- Date: 2026-12-20

## Context
The AI share is s = A / T × 100: AI postings over all postings, in percent. We want to know how much of a change in s comes from A (AI demand) and how much from T (the market).

Hiring Lab publishes T as an index (100 on 2020-02-01), both seasonally adjusted (SA) and not (NSA). It does not say whether s is adjusted. Recon found that s has a seasonal swing that mirrors the NSA total (docs/recon.md §2), which points to s being **unadjusted** (unverified).

## Decision
- **Implied AI postings index:** Â_t = 100 · (s_t · T^NSA_t) / (s_0 · T^NSA_0), with base t₀ = 2020-02-01. If s is a raw ratio, then s·T^NSA is proportional to raw AI postings. Multiplying a raw ratio by a seasonally adjusted total would mix two treatments.
- **Exact log split:** ln s = ln A − ln T, so over any window
  `Δln s = Δln Â (numerator effect) − Δln T^NSA (denominator effect)`.
  The split adds up exactly; nothing is left over to allocate.
- **Year-over-year windows:** compare t with t − 364 days (same weekday), plus the window since 2022-11-30. Seasonal factors roughly cancel over a full year, so we don't need to estimate them.
- **Endpoints:** 28-day means. The range reported is the spread over 14-, 28- and 56-day endpoint windows, and across past upstream releases (revision vintages).
- All settings are in `config/analysis.toml`, fixed before any result was computed.

Analogy: comparing this December with last December is like comparing two students' scores on the same exam. Seasonal "difficulty" is the same on both sides, so you don't need to grade on a curve.

## Alternatives rejected
- **SA total × raw share:** mixes treatments, which biases the numerator by the seasonal factor.
- **Seasonally adjust s ourselves (X-13, STL):** more machinery, more tuning choices, and the result would be our model rather than Indeed's data. Year-over-year windows avoid the problem.
- **Additive split in levels (Δs = …):** needs an arbitrary rule to allocate the interaction term. The log split is exact.

## Known limits
- If s turns out to be seasonally adjusted after all, year-over-year windows still cancel most of the mismatch. We'd revisit this ADR.
- It assumes s's denominator is the same posting universe as the "total postings" index (unverified).
- The product of two 7-day averages isn't exactly the 7-day average of the product. The error is small and documented in `docs/methodology.md` (P2).
