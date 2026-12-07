# Petstore API test framework

Automated API tests for the Swagger Petstore v2 API (https://petstore.swagger.io/v2).
Plan, scenario catalogue and roadmap: https://claude.ai/artifact/WL8G4CYMbQXRhaH8M5x9wB
(tabs "Test Plan" and "Agentic Roadmap"). Progress checkpoints are in `docs/progress/<step>.md`.

## Stack
Python 3.12+, uv, pytest, pytest-xdist, httpx, pydantic v2, jsonschema (response validation; openapi-core cannot validate Swagger 2.0 responses), Schemathesis, allure-pytest,
ruff, mypy --strict. The system under test runs as a local `swaggerapi/petstore` container (Docker Compose).
CI runs in GitHub Actions (`.github/workflows/`); Allure reports publish to GitHub Pages.

## Commands (people, agents and CI all use these)
- `make install`: `uv sync` with dev dependencies, plus the pre-commit hooks
- `make verify`: ruff check, ruff format --check, mypy, unit tests (fast; no SUT needed)
- `make up` / `make down`: start or stop the local Petstore container
- `make smoke` / `make regression` / `make contract`: test suites against `ENV` (default `local`)

## Layout
- `src/petstore/client/`: API client layer. Tests never build URLs or call httpx directly.
- `src/petstore/models/`: pydantic models generated from `openapi/swagger.json`. Never edit them by hand.
- `src/petstore/data/`: factories that produce data unique to each run.
- `src/petstore/utils/`: polling, schema validation, Allure attachments, coverage recorder.
- `src/petstore/contract/`: the Schemathesis contract stage (guard, checks, runner, findings).
- `tests/<suite>/`: pytest tests. `tests/unit/` tests the framework itself.
- `docs/`: traceability matrix, known deviations, test-case specs, briefs, progress.

## Hard rules
1. Never `time.sleep` in tests or helpers. Use `poll_until(condition, timeout=...)` (shell scripts under `scripts/` that wait for infrastructure are exempt).
2. Never fuzz or load-test the public site. Schemathesis and k6 run against `local` only.
3. Every test carries its catalogue ID, e.g. `@allure.id("PET-01")`, and a suite marker:
   `smoke`, `regression`, `negative`, `contract`, `e2e`, `known_issue`.
4. Retries happen only at the HTTP layer: on connection errors and 502, 503, 504 for every method, and on read errors for idempotent methods only. Never retry assertions.
5. Each test creates the data it needs through fixtures and cleans it up, even on failure.
   IDs are random 64-bit values; usernames are `qa_<RUN_ID>_<uuid8>`.
6. Validate every response body against the spec schema.
7. A spec deviation is marked `known_issue` with a ticket link and is listed in `docs/known-deviations.md`.
   Never silently assert the buggy behaviour.
8. Never read or commit secrets (`.env*`). CI secrets live in GitHub Actions secrets and are referenced by name only.
9. Never push to `main` or force-push. Work on `feat/<step-id>-<slug>` branches and merge through PRs.

## How work is done
Each roadmap step starts from a brief in `docs/briefs/<ID>.md`. It ends with `docs/progress/<ID>.md`
(what changed, the verification command and its output, open issues) and `make verify` passing.
Agent definitions are in `.claude/agents/`; the owner of each step is listed in the roadmap tracker.
