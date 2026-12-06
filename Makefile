ENV ?= local
# One xdist worker by default: the local Petstore answers 500 on collection reads while other workers write
# (DEV-27, https://github.com/IlyaSilantyev/petstore-api-tests/issues/35). Parallel runs return once each worker
# gets its own container. Tests stay parallel-safe; override with e.g. `WORKERS=4 make smoke`.
WORKERS ?= 1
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
	$(PYTEST) -m "not unit and not contract"

contract:
	$(PYTEST) -m contract

# Report from reports/coverage/raw-*.jsonl (written by any suite run). Exit 2 when there are no records.
coverage:
	uv run python scripts/coverage_report.py

# NFR-02 k6 load smoke, local only (perf/k6/run.sh refuses other targets). Non-gating in CI until M5.
.PHONY: load
load:
	ENV=$(ENV) ./perf/k6/run.sh

clean:
	rm -rf allure-results reports .pytest_cache .mypy_cache .ruff_cache
