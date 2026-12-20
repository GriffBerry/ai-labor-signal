# One command rebuilds everything from a fresh clone: `make all`.
#   all      install, lint/type/test, then rebuild the warehouse from the versions pinned in
#            data/manifest.csv (reproducible: same inputs every time)
#   refresh  pull the LATEST upstream versions, record revisions, rebuild
#   fixtures load + dbt build on committed test fixtures (no network; what CI runs)

CLI := uv run ai-labor-signal
FIXTURE_ARGS := --sources tests/fixtures/sources.toml --input-dir tests/fixtures/upstream \
                --data-dir build/fixtures --db build/fixtures/warehouse.duckdb

.PHONY: all setup lint format typecheck test check pipeline fetch load build analyze trends validate-method report site refresh fixtures docs clean

all: setup check pipeline

setup:
	uv sync --frozen

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff format .
	uv run ruff check --fix .

typecheck:
	uv run mypy

test:
	uv run pytest

check: lint typecheck test

pipeline: fetch load build analyze trends report site

fetch:
	$(CLI) fetch

load:
	$(CLI) load

build:
	$(CLI) build

analyze:
	$(CLI) analyze

trends:
	$(CLI) trends

validate-method:
	$(CLI) validate-method

report:
	$(CLI) report

site:
	$(CLI) site

refresh:
	$(CLI) refresh
	$(CLI) load
	$(CLI) build
	$(CLI) analyze
	$(CLI) trends
	$(CLI) report
	$(CLI) site

fixtures:
	$(CLI) load $(FIXTURE_ARGS)
	$(CLI) build $(FIXTURE_ARGS)

docs:
	$(CLI) docs

clean:
	rm -rf .venv .mypy_cache .ruff_cache .pytest_cache .coverage build dbt/target dbt/logs \
	       data/reports data/*.duckdb
	chmod -R u+w data/snapshots 2>/dev/null; rm -rf data/snapshots
