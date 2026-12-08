# Runbook

For whoever is on duty when something in this repository turns red. Setup and commands are in the
[README](../README.md); the rules every fix must respect are in [CLAUDE.md](../CLAUDE.md). Never fix a red run
by retrying assertions, adding sleeps, loosening a schema check, or asserting the buggy behaviour.

Quick links:
- CI runs: https://github.com/IlyaSilantyev/petstore-api-tests/actions
- Reports: https://ilyasilantyev.github.io/petstore-api-tests/
- Open alerts: issues labelled `ci-failure` and `public-monitor`
- Deviations: [known-deviations.md](known-deviations.md)

## 1. `ci-ok` is red on a pull request
`ci-ok` only summarises; open the job it names (`verify`, `api` or `contract`).

1. **Read the job summary.** The `api` and `contract` jobs write a stage table (stage, result, outcome line), the
   coverage table and the drift result. Logs per stage are in the artifact `results-<job>-…-attempt<n>` under
   `reports/ci/<stage>.log`, JUnit XML in `reports/ci/junit-<stage>.xml`.
2. **Reproduce locally with CI's flags**, on a fresh container:
   ```bash
   make down; make up
   export WORKERS=1 PYTEST_ARGS="-W error::petstore.data.cleanup.CleanupWarning"
   make smoke && make regression
   uv run python scripts/coverage_report.py --fail-under-operations 100 --fail-under-responses 90
   make drift
   make down; make up; make contract     # contract last, on a fresh container
   ```
   Use the pytest-randomly seed from the CI log (`Using --randomly-seed=<n>`) via `PYTEST_ARGS` if the failure
   looks order-dependent.
3. **Typical causes:**

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `verify` red | ruff, format, mypy or a unit test | Run `make verify` locally; `uv run ruff format .` fixes formatting |
| `uv sync --locked` fails | `uv.lock` out of date with `pyproject.toml` | `uv lock`, commit the lock file |
| An `XPASS(strict)` | A known issue stopped reproducing | See section 4 |
| `UndocumentedResponse` / `ContractError` | The server returned a status the spec does not document | A new deviation: confirm with evidence, add a DEV entry and an override row or `known_issue`; never widen the schema silently |
| `CleanupWarning` turned into an error | A fixture could not delete its data | Check the SUT log and the test's data; the cleanup must succeed |
| STO-07 fails locally | `make contract` ran earlier on the same container | Restart the container (`make down && make up`) |
| 500s on collection reads | Several workers on one container (DEV-27) | Keep `WORKERS=1` |
| Coverage gate below target | A test stopped calling an operation, or a matrix row changed | `make coverage`; compare with `docs/traceability-matrix.md` section 1 |
| `make up` never healthy | Docker not running, or first start under emulation | `docker compose logs petstore`; wait up to 120 s (`HEALTH_TIMEOUT`) |

4. A red `load (non-gating)` job never blocks a merge. Look at `reports/k6/summary.md` in the job summary; a
   threshold breach on a shared runner is usually noise. Rerun before acting.

## 2. A nightly alert issue
The scheduled nightly (02:47 UTC) opens one issue per label and comments on it on later failures while it stays
open. Dispatched runs never open issues.

- **`ci-failure`** (a gating nightly job or the nightly publish failed): open the run from the issue, find the
  failed job, and handle it as in section 1 (`local`), section 5 (`contract-explore` errors) or section 7
  (`publish report`). Close the issue once a nightly run is green again, with a comment naming the fix.
- **`public-monitor`** (the public site check failed; never gating): open the `public monitor` job summary.
  - Smoke failed: rerun once (`gh workflow run nightly.yml -f target=public -f suite=smoke`). The public site is
    shared and its data changes; a repeat failure that also fails on `local` is ours, otherwise record what
    changed on the public site and close.
  - Drift reported (`make drift DRIFT_ARGS=--public`): see section 6.
- No scheduled run at all for a day: check the workflow is enabled (`gh workflow list --all`). GitHub may delay or
  skip scheduled runs under load (the 02:30 slot started 9–11 hours late on 2026-12-07 and 2026-12-08, so the cron
  moved to `47 2 * * *` in M6.6). If two nights in a row are missed or many hours late, move the cron in
  `nightly.yml` to another off-peak minute, away from :00 and :30.

## 3. A flaky test
A test that passes and fails on the same code is a defect in the test, the framework or the SUT.

1. Reproduce it: the seed from the failing log, then a loop on a fresh container:
   `for i in $(seq 20); do make regression PYTEST_ARGS="--randomly-seed=<n>" || break; done`.
2. Classify: order dependence, shared-data interference, SUT instability (DEV-27-like), a timing assumption, or a
   framework bug.
3. **Quarantine policy:** within one day, either fix it or mark it `known_issue("DEV-xx")` with a ticket (a new DEV
   entry if needed). Never add a retry to an assertion (rule 4) or a sleep (rule 1).

## 4. A known-issue test XPASSes
`known_issue` is a strict xfail, so an XPASS fails the run: the deviation no longer reproduces.

1. Confirm by hand against a fresh container (curl, or the test alone) and save the evidence under
   `docs/evidence/<step>/`.
2. If the server now follows the spec: remove the `known_issue` marker, update the DEV entry in
   `known-deviations.md` (resolved, date, evidence), close its GitHub issue, and update the traceability matrix if
   the test's targeted response changed.
3. If it XPASSes for another reason (the test no longer reaches the deviation), fix the test. Preconditions must
   use `expect_status()`, never a bare `assert`.
4. `scripts/deviation_marks.py --check` must still pass (`make verify`).

## 5. Contract findings
- **`make contract` red** (fixed seed, gating): the failure message names the operation, the check and a curl
  command that replays the request. Run `make contract` again on a fresh container; a reproducible failure is
  either a new deviation (confirm, add a DEV and an override row in `src/petstore/utils/schema_overrides.py` or a
  `known_issue`) or a framework bug.
- **`contract-explore` findings** (nightly, random seed, never failing): read `reports/contract/findings.md` from the
  run (job summary or artifact `contract-findings-attempt<n>`). Replay locally with the printed seed:
  `CONTRACT_SEED=<seed> make contract-explore`. Known DEVs are classified automatically: an operation whose
  findings are all known DEVs shows as xfailed in the report (category "Known issue"), while a `NEW` finding shows
  as failed and gets the same treatment as above.
- `contract-explore` red means an error, not a finding: handle it like a framework failure.

## 6. Spec drift
`make drift` exits 1 when the served spec differs from `openapi/swagger.json` or a checksum does not match.

1. Read `reports/drift/summary.md`: what changed (info.version, paths, schemas).
2. Decide with the owner: if the new spec is the one to test against, re-pin it in a PR: replace the file, then
   `cd openapi && shasum -a 256 swagger.json > swagger.json.sha256`, run `make models`, and update anything the
   change affects (tests, matrix, deviations). Otherwise record it as a deviation.
3. A checksum mismatch with no served change means the pinned file was edited: restore it from git.

## 7. Reports on Pages not updating
1. Open the `publish report` job of the run. It only runs on `main` (push, dispatch, schedule), never on pull
   requests.
2. `no Allure results in the artifacts; nothing published`: a producing job failed before uploading. Fix that job.
3. Push rejected 3 times: other publishes were running (concurrency group `pages-publish`). Rerun the job.
4. The site did not refresh: check the `pages-build-deployment` workflow, and Settings → Pages (source `gh-pages`,
   `/`).
5. Size: each report keeps 5 full run folders (`KEEP_FOLDERS`) and a 20-run trend (`KEEP_RUNS`). The `gh-pages`
   git history grows; resetting it needs a force-push of `gh-pages`, which only the owner may approve (rule 9).

## 8. Quarterly deviation review
Every DEV in `known-deviations.md` has a review date (quarterly; the first is 2027-03-03).

1. Pull the current pinned image (and, read-only, the public site) and run `make regression`: any XPASS is handled
   as in section 4.
2. For each DEV whose test still xfails, recheck the evidence, set the next review date, and comment on its issue.
3. Update the review dates in one PR.

## 9. Upgrades
| What | Where | How |
| --- | --- | --- |
| Petstore image | `docker-compose.yml` (digest) | Pin the new digest, run every suite and `make drift`; a changed spec goes through section 6, changed behaviour through sections 4 and 5 |
| Python dependencies | `pyproject.toml`, `uv.lock` | `uv lock --upgrade-package <name>`, `make verify`, the suites |
| uv | `.github/actions/setup-project/action.yml`, `docker/tests.Dockerfile` (digest) | Same version in both |
| Allure CLI | `.github/actions/setup-allure/action.yml` (`ALLURE_VERSION` and its SHA-256) | Take the zip's digest from the GitHub release, confirm with `sha256sum` |
| k6 | `tests.yml` and `nightly.yml` (`k6-version`) | Run `make load` locally first |
| GitHub actions | `uses:` lines (full commit SHA with the tag in a comment) | `gh api repos/<owner>/<repo>/git/ref/tags/<tag>`; dereference annotated tags; `tests/unit/test_workflows.py` checks the pins |
| pre-commit hooks | `.pre-commit-config.yaml` (commit SHAs) | `uv run pre-commit autoupdate --freeze` |

Every upgrade goes through a `feat/<step>-<slug>` branch and a pull request with `ci-ok` green (rule 9).
