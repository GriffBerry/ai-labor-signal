# ADR-0002: Commit-pinned downloads and immutable snapshots

- Status: accepted
- Date: 2026-12-20

## Context
- Upstream data live in git repos that change in place. `hiring-lab/data` is ~1.18 GB, and we need ~73 MB of it.
- Branch raw URLs move with each release and are cached for 5 minutes, so two pulls a minute apart can disagree with no record of why.
- We must be able to say exactly which upstream version produced every published number, and detect revisions between versions.

## Decision
1. **Resolve, then download.** For each file in `config/sources.toml`, ask the GitHub API for the latest commit touching that path (`GET /repos/{repo}/commits?path=...&per_page=1`). Then download `https://raw.githubusercontent.com/{repo}/{sha}/{path}`. A SHA-pinned URL never changes.
2. **Immutable snapshots.** Save each file to `data/snapshots/{source}/{upstream_sha}/{filename}`. If that path already exists, verify its hash and skip the download; never overwrite. The upstream SHA is the snapshot key, so re-pulling an unchanged release is a no-op.
3. **Manifest, committed.** Append one row per new snapshot to `data/manifest.csv`: source, path, upstream repo and SHA, upstream commit time, sha256, bytes, fetched_at (UTC). The manifest is small and committed, so git history records every version we ever used.
4. **Raw files are not committed to `main`.** `data/snapshots/` is gitignored. Each refresh that commits new versions also attaches those files to a GitHub Release (tag `data-YYYY-MM-DD-<run id>`, assets named `{source}--{sha10}--{file}`, with a notes table of upstream commits and hashes). A baseline release holds every version in the manifest as of 2026-12-20. CC BY 4.0 allows redistribution with attribution, and this keeps `main` small.
5. **Politeness:** a descriptive User-Agent, a pause between requests, retries with backoff, and a `GITHUB_TOKEN` in Actions to stay under rate limits.

Analogy: the manifest is a library's card catalogue. It records exactly which edition (SHA) of each book we read and its fingerprint (sha256). The books themselves sit on a shelf (Releases), not in the catalogue drawer.

## Alternatives rejected
- **Shallow or sparse clone:** a 1.18 GB repo for 73 MB of files; more moving parts in CI.
- **Branch raw URLs:** not reproducible, and cached.
- **Commit raw CSVs to `main`:** ~73 MB per weekly refresh would bloat the repo past usefulness within months.
- **A `data` branch:** keeps `main` small, but still grows the repo forever and is awkward to browse. Release assets are cheaper and easy to link.
- **Hiring Lab GraphQL API:** needs a key and terms acceptance, and the CSVs contain everything we need.
