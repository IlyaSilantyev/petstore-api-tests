ENV ?= local
WORKERS ?= 4
PYTEST = uv run pytest --env $(ENV) -n $(WORKERS) --alluredir=allure-results --junitxml=reports/junit.xml

.PHONY: install verify lint typecheck unit models up down smoke regression contract coverage clean

install:
	uv sync
	uv run pre-commit install

verify: lint typecheck unit

lint:
	uv run ruff check .
	uv run ruff format --check .

typecheck:
	uv run mypy

unit:
	PETSTORE_COVERAGE=0 uv run pytest tests/unit -m unit -q

models:
	uv run python scripts/generate_models.py

up:
	docker compose up -d petstore && ./scripts/wait-for-health.sh

down:
	docker compose down -v

smoke:
	$(PYTEST) -m smoke

regression:
	$(PYTEST) -m "regression or smoke"

contract:
	$(PYTEST) -m contract

# Report from reports/coverage/raw-*.jsonl (written by any suite run). Exit 2 when there are no records.
coverage:
	uv run python scripts/coverage_report.py

clean:
	rm -rf allure-results reports .pytest_cache .mypy_cache .ruff_cache
