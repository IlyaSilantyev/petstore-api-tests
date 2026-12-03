ENV ?= local
WORKERS ?= 4
PYTEST = uv run pytest --env $(ENV) -n $(WORKERS) --alluredir=allure-results --junitxml=reports/junit.xml

.PHONY: install verify lint typecheck unit models up down smoke regression contract clean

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
	uv run pytest tests/unit -m unit -q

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

clean:
	rm -rf allure-results reports .pytest_cache .mypy_cache .ruff_cache
