# ADR-0006: Revision alert thresholds

- Status: accepted
- Date: 2026-12-20

## Context
Hiring Lab revises its data. Recon (docs/recon.md §6) compared consecutive releases of `AI_posting.csv`:
- Nearly every row moves by a tiny amount in every release (median 0.001 pp): reprocessing noise.
- Recent months move materially, often 0.3–1.0 pp. The Feb 2026 release moved one CA value by +1.83 pp.

An alert on "any change" would open a GitHub issue every month, and people learn to ignore it.

**Honesty note:** these thresholds were set *after* seeing the recon revision table. They are fixed now, before any analysis result, and won't be tuned later without a CHANGELOG entry.

## Decision
Every refresh records all revisions in a revision report (site data-health badge + `revisions` mart). It **opens a GitHub issue** only when:
1. **Validation fails** (schema, duplicates, gaps, out-of-range values), or
2. **An old value moves a lot:** any AI share value dated more than **60 days** before the release's last date moves by more than **0.25 pp**, or any total index value that old moves by more than **3.0 index points**.

Changes under **0.01 pp** count as noise and are excluded from revision counts. Recent-month revisions are expected, so they're reported but don't raise issues.

Values live in `config/analysis.toml` → `[revisions]`.

Analogy: a smoke detector that goes off whenever you make toast gets its battery pulled. We alarm on smoke in rooms nobody is cooking in (old data), and just log the kitchen.

## Alternatives rejected
- **Alert on any change:** fires every month.
- **Never alert, only report:** misses a wholesale rewrite of history. The Nov 2024 seasonal-adjustment change revised all past index values; it was announced in the upstream README, but that's easy to miss.
- **Relative (%) thresholds:** shares range from 1.5% to 20%, so a fixed percentage-point threshold is easier to explain and defend.

## Measured after adoption (P1 backfill, 2026-12-20; thresholds unchanged)
Applying these thresholds to the last 17 release-to-release changes of `AI_posting.csv`:
- **4 of 17 releases would have opened an issue**: Nov 2025 (552 alert rows), Feb 2026 (157), May 2026 (50) and Dec 2026 (830). That's roughly one issue a quarter.
- Every one is a real back-revision of 0.25–1.8 pp on data more than 60 days old. Hiring Lab revises up to ~4 months back, more than this ADR assumed.
- **Kept as is:** one issue per refresh (not per row), and each issue is a real event worth a look. Revisit only if issues start getting ignored, and log any change here.
