"""Static checks of the GitHub Actions workflows (M5.1, M5.2). Parses the YAML; runs only the plan scripts.

No network, no GitHub. actionlint (with shellcheck) checks the syntax; these tests pin the project's own
rules: SHA pins, least privilege, rule 2 on the public monitor, and the plan for every dispatch input.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
SETUP_ACTION = ROOT / ".github" / "actions" / "setup-project" / "action.yml"
ALLURE_ACTION = ROOT / ".github" / "actions" / "setup-allure" / "action.yml"
LOCAL_ACTIONS = sorted((ROOT / ".github" / "actions").glob("*/action.yml"))
PIN = re.compile(r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$")


def load(path: Path) -> dict[str, Any]:
    return cast("dict[str, Any]", yaml.safe_load(path.read_text(encoding="utf-8")))


@pytest.fixture(scope="module")
def tests_yml() -> dict[str, Any]:
    return load(WORKFLOWS / "tests.yml")


@pytest.fixture(scope="module")
def nightly() -> dict[str, Any]:
    return load(WORKFLOWS / "nightly.yml")


def all_steps(doc: dict[str, Any]) -> list[dict[str, Any]]:
    if "jobs" in doc:
        return [step for job in doc["jobs"].values() for step in job.get("steps", [])]
    return list(doc["runs"]["steps"])


def triggers(doc: dict[str, Any]) -> dict[str, Any]:
    return cast("dict[str, Any]", doc.get("on", doc.get(True)))  # PyYAML reads the key `on` as True


def test_third_party_actions_are_pinned_to_the_same_sha_everywhere() -> None:
    files = [*sorted(WORKFLOWS.glob("*.yml")), *LOCAL_ACTIONS]
    pins: dict[str, set[str]] = {}
    for path in files:
        text = path.read_text(encoding="utf-8")
        for step in all_steps(load(path)):
            uses = step.get("uses")
            if uses is None or uses.startswith("./"):
                continue
            assert PIN.match(uses), f"{path.name}: {uses} is not pinned to a full commit SHA"
            assert re.search(re.escape(uses) + r" # v\d+\.\d+\.\d+$", text, re.M), (
                f"{uses}: no version comment"
            )
            action, sha = uses.split("@")
            pins.setdefault(action, set()).add(sha)
    assert {a: len(s) for a, s in pins.items() if len(s) > 1} == {}
    assert set(pins) == {
        "actions/checkout",
        "actions/download-artifact",
        "actions/setup-java",
        "actions/upload-artifact",
        "astral-sh/setup-uv",
        "grafana/setup-k6-action",
    }


def test_setup_is_shared_and_uses_uv_sync_locked() -> None:
    setup = SETUP_ACTION.read_text(encoding="utf-8")
    assert "uv sync --locked" in setup
    for path in WORKFLOWS.glob("*.yml"):
        text = path.read_text(encoding="utf-8")
        assert "--frozen" not in text
        assert "astral-sh/setup-uv" not in text, f"{path.name}: use ./.github/actions/setup-project"
        assert not [s["run"] for s in all_steps(load(path)) if "uv sync" in s.get("run", "")]


def test_least_privilege(tests_yml: dict[str, Any], nightly: dict[str, Any]) -> None:
    for doc in (tests_yml, nightly):
        assert doc["permissions"] == {"contents": "read"}
    job_permissions = {
        name: job["permissions"]
        for doc in (tests_yml, nightly)
        for name, job in doc["jobs"].items()
        if "permissions" in job
    }
    assert job_permissions == {
        "notify": {"contents": "read", "issues": "write"},
        "publish": {"contents": "write"},
    }
    assert tests_yml["jobs"]["publish"]["permissions"] == nightly["jobs"]["publish"]["permissions"]
    for path in WORKFLOWS.glob("*.yml"):
        assert "secrets." not in path.read_text(encoding="utf-8")


# The publish jobs (M5.3)


@pytest.mark.parametrize("workflow", ["tests.yml", "nightly.yml"])
def test_publish_job_writes_gh_pages_one_at_a_time_and_only_from_main(workflow: str) -> None:
    doc = load(WORKFLOWS / workflow)
    publish = doc["jobs"]["publish"]
    assert publish["concurrency"] == {"group": "pages-publish", "cancel-in-progress": False}
    assert "!cancelled()" in publish["if"]
    assert "github.ref == 'refs/heads/main'" in publish["if"]
    uses = [step.get("uses", "") for step in publish["steps"]]
    assert uses[1] == "./.github/actions/setup-allure"
    assert uses[2].startswith("actions/download-artifact@")
    checkout = publish["steps"][0]["with"]
    assert checkout["persist-credentials"] is False
    assert set(checkout["sparse-checkout"].split()) == {
        ".github/actions/setup-allure",
        "scripts/ci-publish-allure.sh",
        "config/allure-categories.json",
    }
    runs = [step for step in publish["steps"] if "run" in step]
    assert runs
    for step in runs:
        assert step["run"].startswith("scripts/ci-publish-allure.sh publish ")
        # The token reaches only the publish steps, never a third-party action.
        assert step["env"]["PUBLISH_TOKEN"] == "${{ github.token }}"
    assert "PUBLISH_TOKEN" not in str(publish.get("env", {}))
    assert "--force" not in str(publish)


def test_publish_never_runs_on_pull_requests_and_never_gates(tests_yml: dict[str, Any]) -> None:
    publish = tests_yml["jobs"]["publish"]
    assert "github.event_name != 'pull_request'" in publish["if"]
    assert publish["needs"] == ["verify", "api", "contract"]
    assert tests_yml["jobs"]["ci-ok"]["needs"] == ["verify", "api", "contract"]
    assert "continue-on-error" not in publish
    step = next(s for s in publish["steps"] if "run" in s)
    assert step["run"] == 'scripts/ci-publish-allure.sh publish "$REPORT" artifacts/results-*'
    assert step["env"]["REPORT"] == "${{ needs.verify.outputs.env == 'public' && 'tests-public' || 'tests' }}"
    downloads = [s for s in publish["steps"] if s.get("uses", "").startswith("actions/download-artifact@")]
    assert [d["with"]["name"] for d in downloads] == [
        "results-api-${{ needs.verify.outputs.env }}-attempt${{ github.run_attempt }}",
        "results-contract-attempt${{ github.run_attempt }}",
    ]


@pytest.mark.parametrize("workflow", ["tests.yml", "nightly.yml"])
def test_publish_downloads_each_artifact_by_name_into_its_own_folder(workflow: str) -> None:
    # A pattern download matching one artifact unpacks it into the path itself (run 47707550570).
    publish = load(WORKFLOWS / workflow)["jobs"]["publish"]
    downloads = [s for s in publish["steps"] if s.get("uses", "").startswith("actions/download-artifact@")]
    assert downloads
    for d in downloads:
        assert "pattern" not in d["with"]
        assert d["with"]["path"] == f"artifacts/{d['with']['name']}"
        assert d["continue-on-error"] is True
        assert d["if"].endswith(".result != 'skipped'")


def test_nightly_publishes_local_and_public_into_separate_reports(nightly: dict[str, Any]) -> None:
    publish = nightly["jobs"]["publish"]
    assert publish["needs"] == ["plan", "local", "contract-explore", "public"]
    notify = nightly["jobs"]["notify"]
    assert notify["needs"][-1] == "publish"
    # A failed publish (failure only, not cancelled) opens or updates the ci-failure issue.
    assert "needs.publish.result == 'failure'" in notify["if"]
    assert "needs.publish.result == 'failure'" in notify["steps"][1]["if"]
    assert "ci-failure" in notify["steps"][1]["run"]
    assert "cancelled\"]'), needs.publish" not in str(notify)
    runs = [s["run"] for s in publish["steps"] if "run" in s]
    assert [r.split()[2] for r in runs] == ["nightly", "nightly-public"]
    assert "nightly-local-attempt" in runs[0]
    assert "nightly-contract-explore-attempt" in runs[0]
    assert "nightly-public" not in runs[0].split("publish nightly", 1)[1]
    assert "nightly-public-attempt" in runs[1]


def test_allure_cli_is_pinned_with_a_checksum() -> None:
    action = load(ALLURE_ACTION)
    install = next(step for step in action["runs"]["steps"] if "run" in step)
    env = install["env"]
    assert re.fullmatch(r"2\.\d+\.\d+", env["ALLURE_VERSION"])
    assert re.fullmatch(r"[0-9a-f]{64}", env["ALLURE_SHA256"])
    assert env["ALLURE_VERSION"] in install["name"]
    assert "scripts/ci-publish-allure.sh install" in install["run"]
    java = next(step for step in action["runs"]["steps"] if "uses" in step)
    assert java["uses"].startswith("actions/setup-java@")
    assert java["with"] == {"distribution": "temurin", "java-version": "21"}


def test_concurrency_never_cancels_main_or_nightly(
    tests_yml: dict[str, Any], nightly: dict[str, Any]
) -> None:
    assert tests_yml["concurrency"] == {
        "group": "tests-${{ github.event_name }}-${{ github.ref }}",
        "cancel-in-progress": "${{ github.event_name == 'pull_request' }}",
    }
    assert nightly["concurrency"] == {
        "group": "nightly-${{ github.event_name }}-${{ github.ref }}",
        "cancel-in-progress": False,
    }


def test_nightly_triggers_match_tests_yml(tests_yml: dict[str, Any], nightly: dict[str, Any]) -> None:
    on = triggers(nightly)
    assert on["schedule"] == [{"cron": "30 2 * * *"}]
    assert set(on) == {"schedule", "workflow_dispatch"}
    for name in ("target", "suite"):
        mine = on["workflow_dispatch"]["inputs"][name]
        theirs = triggers(tests_yml)["workflow_dispatch"]["inputs"][name]
        assert (mine["options"], mine["default"]) == (theirs["options"], theirs["default"])


def test_public_monitor_runs_only_read_only_smoke_and_one_spec_get(nightly: dict[str, Any]) -> None:
    public = nightly["jobs"]["public"]
    assert public["continue-on-error"] is True
    assert public["env"] == {"ENV": "public"}
    runs = [step["run"] for step in public["steps"] if "run" in step]
    make_calls = [re.findall(r"\bmake\b[^\n;&|]*", run) for run in runs]
    assert [call for calls in make_calls for call in calls] == [
        "make smoke",
        "make drift DRIFT_ARGS=--public",
    ]
    assert "PETSTORE_BASE_URL" not in str(public)
    # No other job targets the public site.
    for name, job in nightly["jobs"].items():
        if name != "public":
            assert "public" not in str(job.get("env", {})), name


def test_gating_and_non_gating_jobs(nightly: dict[str, Any]) -> None:
    jobs = nightly["jobs"]
    assert {n for n, j in jobs.items() if j.get("continue-on-error")} == {"public", "load"}
    assert "make contract-explore" in str(jobs["contract-explore"]["steps"])
    assert "make contract\n" not in str(jobs["contract-explore"]["steps"])
    local_runs = " ".join(step.get("run", "") for step in jobs["local"]["steps"])
    for stage in ("make smoke", "make regression", "--fail-under-operations 100", "make drift"):
        assert stage in local_runs
    notify = jobs["notify"]
    assert notify["needs"] == ["plan", "local", "contract-explore", "public", "publish"]
    assert "github.event_name == 'schedule'" in notify["if"]
    labels = [step["run"].split()[1] for step in notify["steps"] if "run" in step]
    assert labels == ["ci-failure", "public-monitor"]
    assert all(step["run"].startswith("scripts/ci-notify.sh ") for step in notify["steps"] if "run" in step)


def plan_script(doc: dict[str, Any], job: str) -> str:
    return next(step["run"] for step in doc["jobs"][job]["steps"] if step.get("id") == "plan")


def run_plan(script: str, tmp_path: Path, **env: str) -> tuple[int, dict[str, str], str]:
    output = tmp_path / "output"
    output.write_text("", encoding="utf-8")
    proc = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", script],
        env={
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "GITHUB_OUTPUT": str(output),
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
            **env,
        },
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    lines = output.read_text(encoding="utf-8").splitlines()
    return proc.returncode, dict(line.split("=", 1) for line in lines), proc.stdout


NIGHTLY_PLANS = {
    # (event, target, suite): (local, smoke, regression, explore, load, public)
    ("schedule", "local", "full"): "local smoke regression explore load public",
    ("workflow_dispatch", "local", "smoke"): "local smoke",
    ("workflow_dispatch", "local", "regression"): "local regression",
    ("workflow_dispatch", "local", "contract"): "explore",
    ("workflow_dispatch", "local", "full"): "local smoke regression explore load",
    ("workflow_dispatch", "public", "smoke"): "public",
    ("workflow_dispatch", "public", "full"): "public",
}


@pytest.mark.parametrize(("key", "expected"), NIGHTLY_PLANS.items(), ids=["-".join(k) for k in NIGHTLY_PLANS])
def test_nightly_plan(
    nightly: dict[str, Any], tmp_path: Path, key: tuple[str, str, str], expected: str
) -> None:
    event, target, suite = key
    code, outputs, _ = run_plan(
        plan_script(nightly, "plan"), tmp_path, EVENT=event, TARGET=target, SUITE=suite
    )
    assert code == 0
    names = ("local", "smoke", "regression", "explore", "load", "public")
    assert outputs == {n: str(n in expected.split()).lower() for n in names}


@pytest.mark.parametrize("job", ["nightly:plan", "tests:verify"])
@pytest.mark.parametrize("suite", ["contract", "regression"])
def test_public_contract_and_regression_fail_fast(
    tests_yml: dict[str, Any], nightly: dict[str, Any], tmp_path: Path, job: str, suite: str
) -> None:
    doc, name = (nightly, "plan") if job == "nightly:plan" else (tests_yml, "verify")
    code, outputs, stdout = run_plan(
        plan_script(doc, name), tmp_path, EVENT="workflow_dispatch", TARGET="public", SUITE=suite
    )
    assert code == 1
    assert outputs == {}
    assert f"::error::suite={suite} cannot run against target=public" in stdout
    assert "CLAUDE.md rule 2" in stdout


TESTS_PLANS = {
    ("local", "smoke"): "api smoke",
    ("local", "regression"): "api regression",
    ("local", "contract"): "contract",
    ("local", "full"): "api smoke regression contract load",
    ("public", "smoke"): "api smoke",
    ("public", "full"): "api smoke",
}


@pytest.mark.parametrize(("key", "expected"), TESTS_PLANS.items(), ids=["-".join(k) for k in TESTS_PLANS])
def test_tests_yml_plan(
    tests_yml: dict[str, Any], tmp_path: Path, key: tuple[str, str], expected: str
) -> None:
    target, suite = key
    code, outputs, _ = run_plan(plan_script(tests_yml, "verify"), tmp_path, TARGET=target, SUITE=suite)
    assert code == 0
    names = ("api", "smoke", "regression", "contract", "load")
    assert outputs == {"env": target, **{n: str(n in expected.split()).lower() for n in names}}


# One allure-results/ per job (M6.2 MAJ-1)

PYTEST_STAGE = re.compile(r"\bmake (smoke|regression|contract|contract-explore)\b")


@pytest.mark.parametrize("workflow", ["tests.yml", "nightly.yml"])
def test_no_stage_wipes_the_allure_results_of_an_earlier_stage(workflow: str) -> None:
    # --clean-alluredir in a later stage (regression) wiped NFR-01's session result written by smoke.
    path = WORKFLOWS / workflow
    doc = load(path)
    assert doc["env"]["PYTEST_ARGS"] == "-W error::petstore.data.cleanup.CleanupWarning"
    assert "--clean-alluredir" not in path.read_text(encoding="utf-8")
    pytest_jobs = 0
    for name, job in doc["jobs"].items():
        runs = [step.get("run", "") for step in job.get("steps", [])]
        stages = [i for i, run in enumerate(runs) if PYTEST_STAGE.search(run)]
        clears = [i for i, run in enumerate(runs) if run == "rm -rf allure-results"]
        if not stages:
            assert clears == [], f"{name}: clears allure-results/ but runs no pytest stage"
            continue
        pytest_jobs += 1
        # Exactly one clear, before the first pytest stage, and unconditional (default success()).
        assert len(clears) == 1, f"{name}: {len(clears)} clear steps"
        assert clears[0] < stages[0], f"{name}: allure-results/ is cleared after a pytest stage"
        assert "if" not in job["steps"][clears[0]]
    assert pytest_jobs == (2 if workflow == "tests.yml" else 3)


# Token exposure to third-party actions (M6.2 MIN-5, accepted and recorded)

WRITE_SCOPES = {"contents", "issues"}


@pytest.mark.parametrize("workflow", ["tests.yml", "nightly.yml"])
def test_setup_project_never_runs_in_a_job_with_write_permissions(workflow: str) -> None:
    # setup-uv gets github.token through its default `github-token` input; it must only ever be a read token.
    doc = load(WORKFLOWS / workflow)
    assert doc["permissions"] == {"contents": "read"}
    users = 0
    for name, job in doc["jobs"].items():
        if not any(step.get("uses") == "./.github/actions/setup-project" for step in job.get("steps", [])):
            continue
        users += 1
        permissions = job.get("permissions", {})
        assert permissions != "write-all", name
        writes = {scope for scope in WRITE_SCOPES if permissions.get(scope) == "write"}
        assert writes == set(), f"{name}: uses setup-project with {sorted(writes)}: write"
    assert users >= 3


# Supply-chain pins outside the workflows (M6.2 MIN-6, NIT-5)


def test_runner_image_precommit_and_compose_are_pinned_and_locked() -> None:
    uv_version = load(SETUP_ACTION)["runs"]["steps"][0]["with"]["version"]
    dockerfile = (ROOT / "docker" / "tests.Dockerfile").read_text(encoding="utf-8")
    froms = re.findall(r"^FROM (\S+)", dockerfile, re.M)
    assert len(froms) == 1
    assert re.fullmatch(
        rf"ghcr\.io/astral-sh/uv:{re.escape(uv_version)}-python3\.12-[\w-]+@sha256:[0-9a-f]{{64}}", froms[0]
    ), froms[0]
    precommit = yaml.safe_load((ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8"))
    remote = [repo for repo in precommit["repos"] if repo["repo"] != "local"]
    assert remote
    for repo in remote:
        assert re.fullmatch(r"[0-9a-f]{40}", repo["rev"]), (
            f"{repo['repo']}: rev {repo['rev']} is not a commit SHA"
        )
    assert re.search(
        r"rev: [0-9a-f]{40}  # frozen: v\d+\.\d+\.\d+$", (ROOT / ".pre-commit-config.yaml").read_text(), re.M
    )
    compose = load(ROOT / "docker-compose.yml")
    assert "uv sync --locked" in compose["services"]["tests"]["command"][-1]
    assert "--frozen" not in (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert re.search(r"^install:\n\tuv sync --locked$", makefile, re.M)
