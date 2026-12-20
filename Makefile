# One command rebuilds everything: `make all`.
# P0: tooling only. Later phases add ingest, validate, build, analyze and site targets to `all`.

.PHONY: all setup lint format typecheck test check clean

all: setup check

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

clean:
	rm -rf .venv .mypy_cache .ruff_cache .pytest_cache .coverage data/snapshots data/*.duckdb
