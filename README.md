# petstore-api-tests

Automated API tests for the [Swagger Petstore v2 API](https://petstore.swagger.io): Python, pytest, httpx,
pydantic, Schemathesis and Allure, run in GitHub Actions. The suites gate against a local `swaggerapi/petstore`
container (pinned by digest); the public site is only monitored, read-only.

- Plan, scenario catalogue and roadmap: https://claude.ai/artifact/WL8G4CYMbQXRhaH8M5x9wB (mirrored in
  [docs/test-plan-catalogue.md](docs/test-plan-catalogue.md))
- Rules for people and agents: [CLAUDE.md](CLAUDE.md) (the 9 hard rules)
- When something is red: [docs/runbook.md](docs/runbook.md)
- Reports: https://ilyasilantyev.github.io/petstore-api-tests/

## Prerequisites
| Tool | Version | Needed for |
| --- | --- | --- |
| Python | 3.12 (`.python-version`; uv installs it if missing) | everything |
| [uv](https://docs.astral.sh/uv/) | 0.11 or newer (CI pins 0.11.32) | everything |
| GNU Make | any | the commands below |
| Docker with Compose v2 | Engine 25+ | the suites (`make up`). On macOS, Docker Desktop or Colima (`colima start`). The image is `linux/amd64` only; the very first `make up` pulls it, and on Apple silicon (emulation) that first start can take 60–90 s. Later starts take a few seconds |
| [k6](https://grafana.com/docs/k6/) | 2.x (optional) | `make load` only |
| [gh](https://cli.github.com/) | optional | starting CI runs by hand |

## Quick start
```bash
git clone https://github.com/IlyaSilantyev/petstore-api-tests.git && cd petstore-api-tests
make install      # uv sync --locked (creates .venv) + pre-commit hooks; about 40 s the first time
make verify       # ruff, ruff format --check, mypy --strict, 775 framework unit tests; about 40 s, no Docker
make up           # start the Petstore container on http://localhost:8080/api and wait until it is healthy
make smoke        # 10 tests, about 2 s
make regression   # everything except unit and contract: 111 passed, 64 xfailed, about 3 s
make down         # stop the container and remove its data
# optional, always last (it overwrites seed data): make up && make contract && make down   # about 20 s
```
If every `uv run` prints `VIRTUAL_ENV=… does not match the project environment path .venv and will be ignored`,
another project's virtualenv is active in your shell: it is harmless; `deactivate` silences it.
A green run looks like `111 passed, 64 xfailed`. The xfails are **known issues**: documented spec deviations whose
tests are expected to fail (see [Known issues](#known-issues)). They are not failures.

Run `make contract` **last**, or restart the container (`make down && make up`) before the other suites: contract
fuzzing overwrites the container's seed data, which STO-07 reads (CI runs contract on its own runner).

The Compose project is always named `petstore-api-tests` (`docker-compose.yml`), so every checkout or worktree on
one machine shares the same container on port 8080, and `make down` in one stops it for all. Run the suites from
one checkout at a time, or start a second container on another port and point the suites at it with
`PETSTORE_BASE_URL` (see Variables below).

## Commands
Every command reads `ENV` (default `local`). People, agents and CI use the same targets.

| Command | What it does |
| --- | --- |
| `make install` | `uv sync --locked` and the pre-commit hooks (ruff, mypy, gitleaks) |
| `make verify` | Static checks and `tests/unit` (no SUT) |
| `make up` / `make down` | Start (and wait for) / stop the local container (`docker-compose.yml`) |
| `make smoke` | `-m smoke`; also writes the NFR-01 latency report (`reports/nfr/nfr-01.json`, soft) |
| `make regression` | `-m "not unit and not contract"`: smoke, regression, negative, e2e and known-issue tests |
| `make contract` | Schemathesis on all 20 operations, fixed seed, local only (CON-01) |
| `make contract-explore` | Same with a random seed (or `CONTRACT_SEED=<n>` to replay); writes `reports/contract/findings.md`; findings never fail it |
| `make coverage` | Coverage report from the last suite run (`reports/coverage/`); CI gates with `--fail-under-operations 100 --fail-under-responses 90` |
| `make drift` | Compares the served spec with the pinned `openapi/swagger.json` and its checksums. `DRIFT_ARGS=--public` checks the public spec (one GET) |
| `make load` | k6 load smoke (NFR-02): 5 users for 60 s, read-only, local only |
| `make models` | Regenerate `src/petstore/models/` from the pinned spec (never edit them by hand) |
| `make clean` | Remove `allure-results/`, `reports/` and caches |

Variables:

| Variable | Default | Meaning |
| --- | --- | --- |
| `ENV` | `local` | `local` or `public` (`config/<env>.yaml`) |
| `WORKERS` | `1` | pytest-xdist workers. Keep 1 on one container: it answers 500 under parallel writes (DEV-27) |
| `PYTEST_ARGS` | empty | Extra pytest options. CI uses `-W error::petstore.data.cleanup.CleanupWarning` |
| `PETSTORE_BASE_URL` | from the config | Point the suites at another container, e.g. `http://localhost:18080/api` |
| `PETSTORE_SPEC_URL` | `<base>/swagger.json` | Spec URL for `make drift` (`SPEC_URL=` overrides both) |
| `RUN_ID` | random per run | Prefix for test data (`qa_<RUN_ID>_…`) |
| `CONTRACT_SEED`, `CONTRACT_MAX_EXAMPLES` | random, 1000 | `make contract-explore` replay and size |
| `PETSTORE_COVERAGE` | `1` | `0` turns the coverage recorder off |

To run one file or test: `uv run pytest --env local -n 1 tests/store/test_store_inventory.py` (add
`-k <part of the test name>` to narrow it). pytest-randomly shuffles the order and prints the seed:
`--randomly-seed=<n>` reproduces an order, `-p no:randomly` turns shuffling off. Open a local Allure report with `allure serve allure-results` if
you have the Allure CLI.

## Environments
| `ENV` | Target | What runs |
| --- | --- | --- |
| `local` | The container from `make up` (`config/local.yaml`) | Every suite. The only gating target |
| `public` | https://petstore.swagger.io/v2 (`config/public.yaml`) | **Read-only smoke only.** Factories refuse to write and `writes` tests are skipped |

Never fuzz or load-test the public site (CLAUDE.md rule 2): `make contract` and `make load` refuse any target
other than a local host, and CI refuses `contract` or `regression` with `target=public`.

## Layout
| Path | Contents |
| --- | --- |
| `src/petstore/client/` | API client layer. Tests never build URLs or call httpx directly |
| `src/petstore/models/` | pydantic models generated from `openapi/swagger.json` |
| `src/petstore/data/` | Factories and builders for unique data, constants, cleanup |
| `src/petstore/utils/` | Polling, schema validation, known issues, preconditions, Allure, coverage, NFR |
| `src/petstore/contract/` | The Schemathesis contract stage |
| `tests/smoke`, `pet`, `store`, `user`, `e2e`, `contract` | The suites; `tests/unit/` tests the framework itself |
| `config/` | Environment configs, Allure categories |
| `openapi/` | The pinned spec and its checksums |
| `perf/k6/` | NFR-02 load smoke |
| `scripts/` | Coverage, spec drift, CI helpers, model generation |
| `docs/` | Catalogue mirror, test-case specs, known deviations, traceability matrix, briefs, progress |

## Writing a test
1. Find the scenario in [docs/test-plan-catalogue.md](docs/test-plan-catalogue.md) and its spec in
   [docs/test-cases/](docs/test-cases/). Every test carries its catalogue ID and a suite marker:
   `@allure.id("PET-01")`, `@pytest.mark.regression` (or `smoke`, `negative`, `contract`, `e2e`).
2. Create data through fixtures and factories (`pet_factory`, `user_factory`, …); they clean up even on failure.
   Never use fixed IDs or `time.sleep` (use `poll_until`).
3. Call the API only through the `api` fixture, and validate every response body: `result.validate()`.
4. Follow [docs/test-writing-guide.md](docs/test-writing-guide.md) and the hard rules in [CLAUDE.md](CLAUDE.md).
   `make verify` enforces most of them (ruff bans `time.sleep` and direct httpx use in tests).

## Known issues
The Petstore deviates from its own spec in 28 documented ways, listed in
[docs/known-deviations.md](docs/known-deviations.md) (each with a GitHub issue and a quarterly review date).

- A test that hits a deviation is marked `@known_issue("DEV-xx")`: a **strict** xfail. It fails as expected today;
  if the server starts behaving per spec, it XPASSes and the run fails, so the deviation gets rechecked.
- `@deviation_link("DEV-xx")` only links a test to a deviation it works around.
- Only the deviation assertion may raise `AssertionError`. Preconditions use `expect_status()`, so an unrelated
  failure is not absorbed by the known issue.
- An unstable test is fixed or moved to `known_issue` with a ticket within one day (quarantine policy). Never assert
  the buggy behaviour as if it were correct.
- `scripts/deviation_marks.py --check` (run by a unit test in `make verify`) keeps the deviations doc in step with the marks.

## CI
`.github/workflows/tests.yml` runs on every pull request to `main`, on every push to `main`, and on demand.
Each job runs the same `make` targets as a local run, on `ubuntu-latest`, with `WORKERS=1` (DEV-27) and
`PYTEST_ARGS="-W error::petstore.data.cleanup.CleanupWarning"`, so a failed cleanup fails the job. Each job clears
`allure-results/` once, before its first pytest stage; its stages then add to it (smoke's NFR-01 session result
reaches the report).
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

Both workflows share their setup (uv 0.11.32, Python 3.12, `uv sync --locked`, so a stale `uv.lock` fails) in
`.github/actions/setup-project`.

### Nightly
`.github/workflows/nightly.yml` runs every day at 02:30 UTC and on demand (same `target`/`suite` inputs). It is
not a required check.

| Job | What it runs | Gating |
| --- | --- | --- |
| `local` | `make up`, `make smoke`, `make regression`, the coverage gate, `make drift`, `make down` | yes |
| `contract-explore` | `make contract-explore` on its own runner: random seed (printed in the job summary), `reports/contract/findings.md` in the summary and as an artifact. Findings never fail the job; errors do | yes |
| `load` | `make load` (NFR-02), as in `tests.yml` | no |
| `public` | `ENV=public make smoke` (read-only; `writes` tests are skipped) and `make drift DRIFT_ARGS=--public` (one GET of the public spec). Nothing else touches the public site | no |
| `notify` | Scheduled runs only: a failed gating job opens an issue labelled `ci-failure`, a failed public monitor one labelled `public-monitor`, or comments on the open one (`scripts/ci-notify.sh`, `GITHUB_TOKEN` with `issues: write` on this job only) | - |

```bash
gh workflow run nightly.yml -f target=local -f suite=full    # local, contract-explore and load
gh workflow run nightly.yml -f target=public -f suite=smoke  # the public monitor
```
`suite=contract` on `local` runs `contract-explore`. Dispatched runs never open issues.

## Reports
Allure reports are published to GitHub Pages: **https://ilyasilantyev.github.io/petstore-api-tests/**

| Report | Source | Latest |
| --- | --- | --- |
| `tests` | `tests.yml` on push to `main` and dispatch with `target=local` | [reports/tests/latest/](https://ilyasilantyev.github.io/petstore-api-tests/reports/tests/latest/) |
| `tests-public` | `tests.yml` dispatch with `target=public` | [reports/tests-public/latest/](https://ilyasilantyev.github.io/petstore-api-tests/reports/tests-public/latest/) |
| `nightly` | `nightly.yml`: `local` and `contract-explore` | [reports/nightly/latest/](https://ilyasilantyev.github.io/petstore-api-tests/reports/nightly/latest/) |
| `nightly-public` | `nightly.yml`: the public monitor | [reports/nightly-public/latest/](https://ilyasilantyev.github.io/petstore-api-tests/reports/nightly-public/latest/) |

- The `publish` job of each workflow merges the run's `allure-results` artifacts, generates the report with the
  Allure 2 CLI (version and SHA-256 pinned in `.github/actions/setup-allure`) and pushes it to the `gh-pages`
  branch as `reports/<report>/<run_number>/` and `reports/<report>/latest/` (`scripts/ci-publish-allure.sh`).
  The job summary links the run's report. Publishing runs on `main` only.
- History (trend charts, per-test history) covers the last 20 runs of each report (`KEEP_RUNS`): it is read from
  `reports/<report>/latest/history`. Only the 5 newest run folders are kept as full reports (`KEEP_FOLDERS`, about
  13 MB each); older runs are visible in the trend only. The `gh-pages` git history keeps growing (no squash: it
  would need a force-push).
- On a scheduled nightly run, a failed publish opens or updates the `ci-failure` issue.
- Pull requests do not publish; their results stay in the run's artifacts (14 days).
- Only the `publish` jobs can write (`contents: write`), one at a time (concurrency group `pages-publish`); a
  rejected push is fetched, rebased and retried (3 attempts, never forced). A publish failure never blocks a pull
  request (`ci-ok` does not depend on it).
