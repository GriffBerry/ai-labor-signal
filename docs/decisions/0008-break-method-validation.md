# ADR-0008: Report break dates without intervals, after validating the method

- Status: accepted
- Date: 2026-12-20

## Context
The brief asks when each country's AI-share trend changed, "with uncertainty intervals". The plan, pre-registered in config, was a one-hinge trend fitted by least squares, with a moving-block bootstrap (13-week blocks) for 90% intervals, calling a break "clear" when the slope-change interval excluded zero.

Before running it on real data, we tested it on synthetic series with known answers (`src/ai_labor_signal/validation.py`; results in `docs/validation/break_method.json`). Each series has a hinge, an annual season and persistent daily AR(1) noise, with 100 series per scenario:

| Check | Should be | Measured |
|---|---|---|
| "Break" claimed when there is none | 10% | 84% |
| 90% date interval covers the true date | 90% | 48% |
| Break-date error, one clean bend | small | median 2.1 weeks |

Exploratory runs also tried 26- and 52-week blocks and a bootstrap test under a no-break null. They still flagged 43–73% of no-break series.

## Decision
- Report the least-squares break date only as "when growth bent most", **without an interval or a significance claim**, and show the 2019-start sensitivity next to it.
- Carry the uncertainty with a pre-set comparison instead: growth in ln(share) over the 1 and 2 years before vs. after ChatGPT's release, with ranges across windows and endpoint smoothing (`[growth]`).
- Publish the validation study on the site and keep it rerunnable (`make validate-method`).

Analogy: a thermometer that reads 2° high is still useful once you know it, but you don't quote its "±0.1°" sticker.

## Alternatives rejected
- **Publish the intervals anyway:** they would claim breaks that aren't there.
- **Tune blocks or bootstraps until synthetic coverage reaches 90%:** that calibrates to our own assumed noise model, not Indeed's. It's tuning toward a method that looks right. Logged in `docs/ideas.md` as a principled follow-up: fit the noise model to real residuals first.
- **Drop trend breaks:** the bend dates are informative, and the honest version is cheap.

## Consequences
This decision was made after the synthetic study and before any real P5 result (see git history: `62399a6` precedes the first real run). The plan changed, and the CHANGELOG records why.
