# Test fixtures

`upstream/` holds small trimmed slices of real Indeed Hiring Lab data, so tests and CI never touch the network:
- countries: US and GB
- dates: 2020-02-01 to 2020-03-31
- sectors: Software Development, Data & Analytics and Accounting

They're built by `scripts/make_fixtures.py` from files pinned to these commits:
- `hiring-lab/ai-tracker` @ `b4c8b821c786ff2b2f567a96651da83ec8f549aa` (2026-12-16)
- `hiring-lab/data` @ `f3af731060673a4f4f4647e371dda8da31c2abdf` (2026-12-11)

Source: Indeed Hiring Lab, licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
