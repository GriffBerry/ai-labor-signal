# Ideas (not in the build)

Parked ideas. Nothing here gets built without Griff's OK.

- **Tier 3:** revision analysis from upstream git history ("how much do Indeed's numbers change after publication?"). Recon shows it's viable: 30 AI-share releases, 304 index releases.
- **Tier 3:** FRED macro context.
- **Tier 3:** ambient-mode page.
- **Dropped:** GenAI vs. classic AI split. `GenAI_posting.csv` was removed upstream on 2025-08-15.
- **Question for Hiring Lab, unverified:** is the AI share's denominator the same posting universe as the "total postings" index? Is the share seasonally adjusted? A direct answer would turn two assumptions into facts.
- **Break-method follow-up (from ADR-0008):** fit the residual noise model on Indeed's actual series, rerun the synthetic validation with that noise, and only then consider calibrated break-date intervals.
