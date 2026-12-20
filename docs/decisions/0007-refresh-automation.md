# ADR-0007: Weekly refresh automation

- Status: accepted
- Date: 2026-12-20

## Context
Hiring Lab updates its country indexes about weekly and the AI share about monthly. The site should follow without anyone touching it. It should never publish data that failed validation, and a person should hear about real problems without being spammed.

## Decision
- **Schedule:** GitHub Actions cron, Mondays 14:23 UTC, plus a manual trigger. Weekly is often enough for monthly AI-share releases and polite to GitHub's servers.
- **One tested command decides; the YAML only acts.** `ai-labor-signal refresh-all` runs refresh → validate → revisions → load → dbt build → analyze → report → site. It writes `data/reports/outcome.json` (`ok` / `alert` / `failed`) and a ready-made issue body. The outcome logic is unit-tested end to end, with a fake GitHub serving synthetic upstream files.
- **Validate before diffing.** Revisions are computed only after the new files pass their schemas, so a reshaped upstream file produces a clean "failed at validate" and not a crash.
- **Failure keeps the last good state.** On `failed`, nothing is committed or deployed: the site keeps serving the last validated data, and the run is marked red.
- **Issues, deduplicated:** `failed` and `alert` open a `data-health` issue. If an open issue already has the same title (the same failure stage, or the same upstream release), the workflow comments on it rather than opening a new one.
- **Commits:** the refresh commits only `data/manifest.csv`, `data/revision_log.csv`, `README.md` and the README figure, authored as the repo owner, with message `chore(data): weekly refresh YYYY-MM-DD`. Raw data never enters git (ADR-0002).
- **Deploy:** pushes made with `GITHUB_TOKEN` don't trigger other workflows, so the refresh calls the Pages workflow directly (`workflow_call`) after it commits.
- **Testing the alarm:** a manual run with `simulate_failure` takes the failure path without touching data and opens an issue marked `[test]`. That proves permissions and issue creation work in the real environment.

Analogy: the refresh is a night-shift worker with a checklist. If any check fails, they leave the shop as it was and leave a note on the door. They don't rearrange the shelves with stock they couldn't verify.

## Alternatives rejected
- **Logic in YAML/bash:** untestable, and the most likely place for silent mistakes.
- **Commit on failure with a "broken" flag:** a fresh clone would then fail `make all`, and the site would show unvalidated numbers.
- **One issue per alert row,** or a new issue every week for the same failure: alert fatigue (see ADR-0006).
- **A personal access token** so the push triggers Pages by itself: a long-lived secret with broad scope, just to save one `workflow_call`.

## Known limits
- GitHub disables scheduled workflows in public repos after 60 days without repository activity. The refresh's own commits count as activity only in weeks when upstream changes.
- The first scheduled run is the real proof. Manual runs exercise the same code.
