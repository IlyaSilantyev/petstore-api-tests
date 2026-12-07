# petstore-api-tests

API tests for the Swagger Petstore v2 API. Python, pytest, Schemathesis and Allure, run in GitHub Actions.

- Plan and roadmap: https://claude.ai/artifact/WL8G4CYMbQXRhaH8M5x9wB
- Conventions for people and agents: [CLAUDE.md](CLAUDE.md)

## Quick start
```bash
make install   # uv sync --locked + pre-commit hooks
make verify    # lint, type check, framework unit tests
```
Running the suites against the system under test (`make up`, `make smoke`, `make down`) needs Docker.
Run `make contract` last, or restart the container (`make down && make up`) before the other suites: contract
fuzzing overwrites the container's seed data, which STO-07 reads (CI runs contract on its own runner).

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
