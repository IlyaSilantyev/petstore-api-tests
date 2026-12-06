# petstore-api-tests

API tests for the Swagger Petstore v2 API. Python, pytest, Schemathesis and Allure, run in GitHub Actions.

- Plan and roadmap: https://claude.ai/artifact/WL8G4CYMbQXRhaH8M5x9wB
- Conventions for people and agents: [CLAUDE.md](CLAUDE.md)

## Quick start
```bash
make install   # uv sync + pre-commit hooks
make verify    # lint, type check, framework unit tests
```
Running the suites against the system under test (`make up`, `make smoke`, `make down`) needs Docker.

## CI
`.github/workflows/tests.yml` runs on every pull request to `main`, on every push to `main`, and on demand.
Each job runs the same `make` targets as a local run, on `ubuntu-latest`, with `WORKERS=1` (DEV-27) and
`PYTEST_ARGS="-W error::petstore.data.cleanup.CleanupWarning --clean-alluredir"`, so a failed cleanup fails the job.
Pass or fail comes from the exit codes of make and pytest; `known_issue` xfails are not failures.

| Job | What it runs | Gating |
| --- | --- | --- |
| `verify` | Checks the dispatch inputs, then `make verify` (no SUT) | yes |
| `api` | `make up`, `make smoke`, `make regression`, the coverage gate (`scripts/coverage_report.py --fail-under-operations 100 --fail-under-responses 90`), `make drift`, `make down` | yes |
| `contract` | `make up` on its own runner (fuzzing overwrites seed data), `make contract` (fixed seed), `make down` | yes |
| `load` | `make up`, k6 via `grafana/setup-k6-action`, `make load` (NFR-02) | no (`continue-on-error`) |
| `ci-ok` | Fails unless `verify`, `api` and `contract` succeeded (a job the run did not ask for counts as success) | yes |

`ci-ok` is the single required status check on `main`. Each test job uploads `allure-results/` and `reports/`
(JUnit XML, coverage, contract findings, per-stage logs under `reports/ci/`) as an artifact kept for 14 days, and
writes its results to the run's job summary. The `load` job publishes `reports/k6/summary.md` there and uploads
`reports/k6/summary.json`.

Start a run by hand (inputs `target`: `local` or `public`; `suite`: `smoke`, `regression`, `contract` or `full`):
```bash
gh workflow run tests.yml -f target=public -f suite=smoke   # read-only smoke against the public site
gh workflow run tests.yml -f target=local -f suite=full     # what a pull request runs
```
On `public` only the read-only smoke suite runs (`suite=full` runs smoke); `contract` and `regression` are refused
there (CLAUDE.md rule 2). Contract and load run against the local container only.
