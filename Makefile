ENV ?= local
# One xdist worker by default: the local Petstore answers 500 on collection reads while other workers write
# (DEV-27, https://github.com/IlyaSilantyev/petstore-api-tests/issues/35). Parallel runs return once each worker
# gets its own container. Tests stay parallel-safe; override with e.g. `WORKERS=4 make smoke`.
WORKERS ?= 1
PYTEST = uv run pytest --env $(ENV) -n $(WORKERS) --alluredir=allure-results --junitxml=reports/junit.xml

.PHONY: install verify lint typecheck unit models up down smoke regression contract contract-explore coverage clean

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

# Contract stage (CON-01, M4.1): Schemathesis on all 20 operations, local only (allow_fuzzing; rule 2).
# One process (-n 0: DEV-27, and the findings report is written in-process) in spec order (no pytest-randomly).
# `contract` is the gating fixed-seed stage; `contract-explore` uses CONTRACT_SEED or a random seed (printed),
# writes reports/contract/findings.md and never fails the build on findings (exit 1); errors still fail it.
CONTRACT_PYTEST = $(PYTEST) -n 0 -p no:randomly -m contract

contract:
	CONTRACT_MODE=fixed $(CONTRACT_PYTEST)

contract-explore:
	CONTRACT_MODE=explore $(CONTRACT_PYTEST); status=$$?; \
	if [ $$status -le 1 ]; then echo "contract-explore: exit $$status (findings never fail this stage)"; \
	else exit $$status; fi

# Report from reports/coverage/raw-*.jsonl (written by any suite run). Exit 2 when there are no records.
coverage:
	uv run python scripts/coverage_report.py

clean:
	rm -rf allure-results reports .pytest_cache .mypy_cache .ruff_cache
