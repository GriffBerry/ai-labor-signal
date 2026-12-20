# Data dictionary

All data come from Indeed Hiring Lab (CC BY 4.0). Upstream column names were read from the files themselves (docs/recon.md); none are guessed. Dates are calendar dates with no time zone (Hiring Lab publishes plain dates). Rebuild with `make all`.

## Upstream files (`raw` schema in DuckDB)

| Table | Upstream file | Grain | Notes |
|---|---|---|---|
| `raw.ai_share` | `hiring-lab/ai-tracker/AI_posting.csv` | date × country | from 2019-01-01, daily, 9 countries |
| `raw.postings_index` | `hiring-lab/data/{CC}/aggregate_job_postings_{CC}.csv` | date × country × variable | from 2020-02-01 |
| `raw.sector_index` | `hiring-lab/data/{CC}/job_postings_by_sector_{CC}.csv` | date × country × variable × sector | AU, CA, DE, FR, GB, US only |

Each raw table also has `upstream_sha`, the commit the file was downloaded at.

## Marts (what the analysis and site read)

### `mart_country_daily`: the decomposition input
One row per (date, country) present in **both** the AI share and the total index (from 2020-02-01).

| Column | Type | Meaning |
|---|---|---|
| `date` | DATE | observation date (7-day trailing average ending that day) |
| `country` | VARCHAR | ISO 3166-1 alpha-2 (AU, CA, DE, FR, GB, IE, IT, NL, US) |
| `ai_share_pct` | DOUBLE | % of the country's Indeed postings containing AI keywords. **Percent, not a fraction.** Keywords include data-science terms ("Machine Learning", "Data Science", "Artificial Intelligence"). Probably not seasonally adjusted (inferred, unverified) |
| `total_index_nsa` | DOUBLE | total postings, not seasonally adjusted, 100 = 2020-02-01 |
| `total_index_sa` | DOUBLE | total postings, seasonally adjusted (Bundesbank daily method since Nov 2024), 100 = 2020-02-01 |
| `ai_share_sha` | VARCHAR | upstream commit of the AI share file used |
| `index_sha` | VARCHAR | upstream commit of the country index file used |

### `mart_ai_share_daily`
The full AI share history: (date, country) from 2019-01-01. Columns: `date`, `country`, `ai_share_pct`, `ai_share_sha`.

### `mart_sector_daily`
One row per (date, country, sector) for the focus sectors **Software Development** and **Data & Analytics** (total postings).

| Column | Type | Meaning |
|---|---|---|
| `date`, `country` | | as above |
| `sector` | VARCHAR | exact upstream `display_name` |
| `sector_index_sa` | DOUBLE | sector postings, seasonally adjusted, 100 = 2020-02-01. Hiring Lab publishes no NSA sector index |
| `ai_share_pct` | DOUBLE | the country's AI share that day (null if missing) |
| `sector_sha` | VARCHAR | upstream commit |

## Committed bookkeeping files

### `data/manifest.csv`: every upstream version ever snapshotted
| Column | Meaning |
|---|---|
| `source` | `ai_share`, `postings_index` or `sector_index` |
| `path`, `country`, `repo` | upstream file, its country (blank for the AI file) and repo |
| `upstream_sha`, `upstream_committed_at` | the commit downloaded, and when it was committed (UTC) |
| `sha256`, `bytes` | fingerprint and size of the downloaded file |
| `fetched_at` | when we downloaded it (UTC) |
| `snapshot` | local path under `data/` |

### `data/revision_log.csv`: one row per (file, old release → new release)
| Column | Meaning |
|---|---|
| `release_end` | last date in the new release |
| `rows_compared` | keys present in both releases |
| `rows_added`, `rows_removed` | keys only in the new release, or only in the old one |
| `rows_changed` | keys whose value moved by more than the noise floor (0.01 pp for the share, 0.005 points for indexes) |
| `max_abs_change`, `max_change_at` | the largest move and where it happened |
| `n_alerts` | moves above the alert threshold on data older than 60 days, plus old rows removed (ADR-0006) |
