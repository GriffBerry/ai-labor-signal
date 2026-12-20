# P0 recon: what the sources actually contain

Checked **2026-12-20** by opening each file and its git history. These are the facts the README and pipeline rely on. Anything inferred or unchecked is marked **unverified**.

## Sources and versions examined

| Source | Branch | Commit examined | Committed (UTC) | License |
|---|---|---|---|---|
| [hiring-lab/ai-tracker](https://github.com/hiring-lab/ai-tracker) | `main` | [`b4c8b82`](https://github.com/hiring-lab/ai-tracker/commit/b4c8b821c786ff2b2f567a96651da83ec8f549aa) | 2026-12-16 21:58 | CC BY 4.0 |
| [hiring-lab/data](https://github.com/hiring-lab/data) | `master` | [`f3af731`](https://github.com/hiring-lab/data/commit/f3af731060673a4f4f4647e371dda8da31c2abdf) | 2026-12-11 20:29 | CC BY 4.0 |

`AI_posting.csv` at `b4c8b82`: 803,547 bytes, sha256 `36b74436d77e8efbc4c86707c8834a295d3156bc4b93ce41ad33449d584194bc`.

## 1. Does `GenAI_posting.csv` exist?
**No.** The raw URL returns HTTP 404, and the README still lists the file. It existed in 12 commits and was removed on 2025-08-15 in [`8b82f9c`](https://github.com/hiring-lab/ai-tracker/commit/8b82f9c3679310cd9e440b47381cdad1973a64f0) ("remove csv file"). Its last version has `date, jobcountry, GenAI_share_postings` for the same 9 countries, 2019-01-01 to 2025-06-28. **Decision:** the GenAI stretch is dropped, since a frozen series can't be refreshed.

## 2. Is `AI_share_postings` seasonally adjusted?
**The README doesn't say. Inferred (unverified): not seasonally adjusted.**

Test: the ratio of each daily value to its centered 365-day mean, averaged by calendar month over 2021–2025.

| Series | Seasonal swing (max − min monthly factor) | Shape |
|---|---|---|
| US AI share | 8.5% | high Jan–Mar, low May–Aug |
| GB AI share | 12.9% | high Dec–Mar, low Jul–Oct |
| DE AI share | 7.1% | high Feb–Apr, low Oct–Dec |
| US total index, NSA | 7.4% | low Dec–Feb, high Apr–May |
| US total index, SA | 2.7% | close to flat |

The US share's swing is the mirror image of the NSA total: the share rises when the denominator's seasonal dip arrives. That's what an unadjusted ratio would do. This test is crude, though: it runs on trending, post-COVID series. → ADR-0003 multiplies the raw share by the **NSA** total index and compares year over year, so seasonal factors cancel without our having to model them.

## 3. Percent or fraction?
**Percent.** The README says "% share of AI/GenAI job postings". US = 8.076 on 2026-11-30.

## 4. Countries, overlap and "EA"
- `AI_posting.csv`: **9 countries**: AU, CA, DE, FR, GB, IE, IT, NL, US. Each runs daily from 2019-01-01 to 2026-11-30 (2,891 rows; 26,019 in total). No missing values, no date gaps, no duplicate (date, country) pairs.
- `hiring-lab/data` folders: those 9 plus **EA** and **ES**. Neither has AI data, so both are out of scope.
- **EA is not defined** anywhere in the data README. It's probably the euro area (Eurostat uses that code), but that's **unverified**. ISO 3166-1 has no EA code.
- **Country index files start 2020-02-01** (the index base date), not 2019. So the decomposition starts in Feb 2020. The AI share alone goes back to 2019-01-01.
- `aggregate_job_postings_{CC}.csv` columns, as read: `date, jobcountry, indeed_job_postings_index_SA, indeed_job_postings_index_NSA, variable`. `variable` ∈ {`total postings`, `new postings`}. US: 2,499 days × 2 variables, 2020-02-01 to 2026-12-04, no blanks.

## 5. Sector names and splits
- `job_postings_by_sector_{CC}.csv` columns, as read: `date, jobcountry, indeed_job_postings_index, variable, display_name`. `variable` splits **total vs. new postings**. Only an SA index is published at sector level.
- **Sector files exist only for AU, CA, DE, FR, GB, US.** The brief assumed more: there are none for IE (the README says so), IT, NL, ES or EA.
- The US file has 47 `display_name` values. **"Software Development" and "Data & Analytics" both exist exactly as written.**
- `sector-job-title-examples.csv` is **stale**. It lacks 6 names that are in the data (Aviation, Data & Analytics, IT Infrastructure Operations & Support, IT Systems & Solutions, Mechanical Engineering, Social Science), and it lists 6 that are not (Beauty & Wellness, IT Operations & Helpdesk, Information Design & Documentation, Mathematics, Sports, Veterinary). Use the data files, not the examples file, as the source of truth.
- Only the US sector names were checked. The other 5 countries get checked in P1 validation (**unverified**).

## 6. Free history of past releases
**Yes.** Every release is a git commit:
- `AI_posting.csv`: 30 commits, from [`b8ea627`](https://github.com/hiring-lab/ai-tracker/commit/b8ea627b18130e2729d2e34fcb105c3eacc8aeed) (2024-10-15) to `b4c8b82` (2026-12-16)
- `US/aggregate_job_postings_US.csv`: 304 commits (since 2021-02)
- `US/job_postings_by_sector_US.csv`: 273 commits (since 2021-05)

Release-to-release revisions of the AI share (consecutive commits, overlapping dates only):

| Release | Data through | Rows moved > 0.1 pp | Largest move (pp) |
|---|---|---|---|
| 2025-11-10 | 2025-10-31 | 2,259 | +0.62 (IE, 2025-09-18) |
| 2026-02-17 | 2026-01-31 | 448 | +1.83 (CA, 2025-11-30) |
| 2026-05-11 | 2026-04-30 | 480 | −0.67 (IE, 2026-02-28) |
| 2026-09-09 | 2026-08-31 | 239 | +0.24 (IE, 2026-07-31) |
| 2026-11-17 | 2026-10-31 | 86 | +0.21 (CA, 2026-09-30) |
| 2026-12-16 | 2026-11-30 | 1,469 | −1.03 (IE, 2026-08-12) |

(Selected rows from 17 consecutive comparisons, Sep 2025 to Dec 2026.)

- Nearly every row changes by a tiny amount in every release (median |change| 0.001 pp), which looks like reprocessing noise.
- Material revisions hit recent months. In the Dec 2026 release, Oct-2026 values fell on average by CA −0.65, IE −0.54, IT −0.52 and GB −0.48 pp.
- Releases are roughly monthly but irregular: none in April 2026, two in June.
- The US index was revised too: between the last two data-repo releases, 387 NSA rows moved, by up to 2.55 index points.

→ Revision analysis (Tier 3) is viable. Revision *alerts* need a threshold, or they fire every month (ADR-0006).

## 7. Raw URLs or a clone?
- `hiring-lab/data` is **~1.18 GB** on GitHub. `US/metro_job_postings_us.csv` alone is 64 MB, and we need none of the regional files. A clone, even a shallow one, downloads far more than we use.
- Branch raw URLs (`.../master/...`) are served with `cache-control: max-age=300` and move with each release.
- Raw URLs **pinned to a commit SHA** (`raw.githubusercontent.com/hiring-lab/<repo>/<sha>/<path>`) never change.

→ Resolve the latest commit SHA per file through the GitHub API, then download the pinned URL (ADR-0002).

## Things that look odd (watch in P1–P2)
- **Canada's AI share is 20.1%** (2026-11-30), up from 3.4% (2024-11-30) and 8.2% (2025-11-30). That's a smooth climb, not a one-day jump. IE is at 15.5% and GB at 10.7%; the US is at 8.1%. This could be real, a keyword-matching artifact (French-language postings? new AI terms?) or a definition change. **Unverified.**
- **Core assumption, unverified:** the share's denominator is the same posting universe as the index's "total postings". The decomposition depends on it, and public files can't test it.
- **Smoothing:** the share is described as a 7-day trailing average. Whether that means an average of daily ratios or a ratio of 7-day sums isn't stated. The product of two 7-day averages isn't exactly the 7-day average of the product. Expected error: small. Documented in the methodology.

## Found by P1 validation on the full files (2026-12-20)
- **France publishes no "Data & Analytics" sector.** It has 34 sectors (others have 45–49), and "Software Development" is present. This is recorded in `config/analysis.toml` → `sectors.not_published`, so validation and dbt tests expect the gap, and any other missing sector still fails.
- **Negative sector index values** (an index where 100 = the Feb 2020 level), all in *new postings*, all in spring 2020, none in the focus sectors:
  - AU: Sports (6 days, min −2.61)
  - FR: Food Preparation & Service (30 days, min −9.43), Human Resources (3 days)
  - GB: Food Prep (45 days), Hospitality & Tourism (43 days, min −8.64), Sports, Architecture, Customer Service
  - CA, DE, US: none
  - Likely a seasonal-adjustment artifact on near-zero lockdown series (unverified). Validation now range-checks only the focus sectors; other sectors must be finite numbers.
- Sector names were confirmed for all 6 countries with sector data (US was checked in P0; GB, AU, CA, DE and FR now).
