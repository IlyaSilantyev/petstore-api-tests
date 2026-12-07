"""The contract stage (M4.1, CON-01): guard, profile, cleanup extraction, checks, findings. No network calls.

The last tests run the real ``tests/contract`` collection in a subprocess (``--env public``, and a public base
URL on ``local``) with every proxy variable pointing at a closed port, so an accidental request fails loudly.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from types import SimpleNamespace
from typing import Any, cast

import pytest

from petstore.config import REPO_ROOT, Settings, load_settings
from petstore.contract import checks, created, findings, guard, known, profile, runner
from petstore.contract.findings import NEW, Finding

pytestmark = pytest.mark.unit


def settings_for(base_url: str, *, allow_fuzzing: bool = True, name: str = "local") -> Settings:
    return Settings(
        name=name, base_url=base_url, spec_url=f"{base_url}/swagger.json", allow_fuzzing=allow_fuzzing
    )


# --- guard (rule 2, G2 F18) ---


@pytest.mark.parametrize(
    "url",
    [
        "https://petstore.swagger.io/v2",
        "http://PETSTORE.SWAGGER.IO/v2",
        "https://petstore.swagger.io./v2",
        "https://eu.petstore.swagger.io/v2",
        "https://petstore.swagger.io:443/v2",
    ],
)
def test_public_hosts_are_refused_whatever_the_config_says(url: str) -> None:
    assert guard.is_public_host(url)
    with pytest.raises(guard.FuzzingRefused, match="refusing to fuzz"):
        guard.ensure_fuzzing_target(settings_for(url, allow_fuzzing=True))


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8080/api",
        "http://petstore:8080/api",
        "http://127.0.0.1:18091/api",
        "http://swagger.io",
    ],
)
def test_local_hosts_are_allowed(url: str) -> None:
    assert not guard.is_public_host(url)
    guard.ensure_fuzzing_target(settings_for(url))


def test_fuzzing_refused_is_not_an_assertion() -> None:
    assert not issubclass(guard.FuzzingRefused, AssertionError)  # a strict xfail can never absorb it


def contract_item(*marker_names: str) -> pytest.Item:
    marks: list[pytest.Mark] = [getattr(pytest.mark, name).mark for name in marker_names]

    def add_marker(mark: pytest.MarkDecorator) -> None:
        marks.append(mark.mark)

    item = SimpleNamespace(
        get_closest_marker=lambda name: next((m for m in marks if m.name == name), None),
        add_marker=add_marker,
        marks=marks,
    )
    return cast(pytest.Item, item)


def test_contract_items_are_skipped_when_fuzzing_is_not_allowed() -> None:
    public = load_settings("public")
    assert public.allow_fuzzing is False
    items = [contract_item("contract"), contract_item("smoke"), contract_item("contract", "writes")]
    assert guard.skip_contract(items, public) == 2
    skips = [[m for m in cast(Any, item).marks if m.name == "skip"] for item in items]
    assert [len(s) for s in skips] == [1, 0, 1]
    assert "allow_fuzzing: false" in skips[0][0].kwargs["reason"]


def test_contract_items_run_when_fuzzing_is_allowed() -> None:
    local = load_settings("local")
    assert local.allow_fuzzing is True
    assert guard.skip_contract([contract_item("contract")], local) == 0


# --- profile ---


def test_fixed_profile_is_pinned_and_derandomized() -> None:
    fixed = profile.load_profile({"CONTRACT_SEED": "7"})
    assert (fixed.mode, fixed.seed, fixed.max_examples) == (
        "fixed",
        profile.FIXED_SEED,
        profile.FIXED_MAX_EXAMPLES,
    )
    assert fixed.gating
    hypothesis = fixed.hypothesis_settings()
    assert hypothesis.derandomize is True
    assert hypothesis.database is None
    assert hypothesis.max_examples == profile.FIXED_MAX_EXAMPLES


def test_explore_profile_uses_the_given_seed(tmp_path: Any) -> None:
    explore = profile.load_profile(
        {"CONTRACT_MODE": "Explore", "CONTRACT_SEED": "42", "CONTRACT_MAX_EXAMPLES": "9"}
    )
    assert (explore.mode, explore.seed, explore.max_examples, explore.gating) == ("explore", 42, 9, False)
    assert "CONTRACT_SEED=42" in explore.describe()
    hypothesis = explore.hypothesis_settings(tmp_path)
    assert hypothesis.derandomize is False
    assert hypothesis.database is not None


def test_explore_profile_draws_and_exports_a_random_seed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONTRACT_MODE", "explore")
    monkeypatch.delenv("CONTRACT_SEED", raising=False)
    first = profile.load_profile()
    assert os.environ["CONTRACT_SEED"] == str(first.seed)
    assert profile.load_profile().seed == first.seed  # every later reader agrees


@pytest.mark.parametrize(
    "env",
    [
        {"CONTRACT_MODE": "random"},
        {"CONTRACT_MAX_EXAMPLES": "0"},
        {"CONTRACT_MAX_EXAMPLES": "many"},
        {"CONTRACT_MODE": "explore", "CONTRACT_SEED": "-1"},
    ],
)
def test_invalid_profile_variables(env: dict[str, str]) -> None:
    with pytest.raises(profile.ContractConfigError):
        profile.load_profile(env)


# --- what a call created (rule 5) ---


def test_pets_and_orders_come_from_the_response_then_the_request() -> None:
    assert created.created_resources("addPet", 200, request_body={"id": 1}, response_body={"id": 2}) == [
        ("pet", 2)
    ]
    assert created.created_resources("updatePet", 200, request_body={"id": 3}, response_body=None) == [
        ("pet", 3)
    ]
    assert created.created_resources("placeOrder", 200, response_body={"id": 4}) == [("order", 4)]
    assert created.created_resources("addPet", 200, request_body={"id": True}) == []
    assert created.created_resources("addPet", 400, request_body={"id": 1}, response_body={"id": 1}) == []
    assert created.created_resources("getPetById", 200, response_body={"id": 1}) == []


def test_users_come_from_the_request_and_the_path() -> None:
    bodies = [{"username": "a"}, {"username": "a"}, {"firstName": "x"}, "junk", {"username": " "}]
    assert created.created_resources("createUsersWithArrayInput", 200, request_body=bodies) == [("user", "a")]
    assert created.created_resources("createUser", 200, request_body={"username": "b"}) == [("user", "b")]
    upsert = created.created_resources(
        "updateUser", 200, request_body={"username": "c"}, path_parameters={"username": "d"}
    )
    assert upsert == [("user", "d"), ("user", "c")]


@pytest.mark.parametrize(
    ("username", "deletable"),
    [
        ("qa_user", True),
        ("a/b", True),
        (None, False),
        (7, False),
        ("", False),
        ("  \t", False),
        (".", False),
        ("..", False),
        ("x\x00y", False),
        ("a" * 8000, True),
        ("a" * 8001, False),
        ("é" * 1400, False),  # 6 encoded characters each
    ],
)
def test_deletable_usernames(username: object, deletable: bool) -> None:
    assert created.is_deletable_username(username) is deletable


# --- checks ---


def fake_exchange(
    method: str,
    path: str,
    operation_id: str,
    status: int,
    body: Any = None,
    content_type: str = "application/json",
) -> tuple[Any, Any]:
    content = b"" if body is None else json.dumps(body).encode()
    headers = {"content-type": [content_type]} if content else {}
    case = SimpleNamespace(
        method=method,
        operation=SimpleNamespace(
            definition=SimpleNamespace(raw={"operationId": operation_id}), path=path, label=f"{method} {path}"
        ),
    )
    request = SimpleNamespace(method=method, url=f"http://sut.test/api{path}")
    response = SimpleNamespace(status_code=status, headers=headers, content=content, request=request)
    return case, response


def test_to_result_keeps_the_exchange() -> None:
    case, response = fake_exchange("GET", "/pet/{petId}", "getPetById", 404, {"code": 1, "type": "error"})
    result = checks.to_result(case, response)
    assert (result.status, result.operation_id, result.path_template) == (404, "getPetById", "/pet/{petId}")
    assert result.raw.request.method == "GET"
    assert result.json() == {"code": 1, "type": "error"}


@pytest.mark.parametrize(
    ("method", "path", "operation_id", "status", "body"),
    [
        ("POST", "/pet", "addPet", 200, {"id": 1, "name": "n", "photoUrls": []}),  # DEV-01 override
        ("DELETE", "/pet/{petId}", "deletePet", 404, None),  # DEV-09: an empty 4xx body
        (
            "GET",
            "/user/logout",
            "logoutUser",
            200,
            {"code": 200, "type": "unknown", "message": "ok"},
        ),  # DEV-08
        (
            "POST",
            "/pet/{petId}/uploadImage",
            "uploadFile",
            400,
            {
                "code": 400,
                "type": "unknown",
                "message": "org.jvnet.mimepull.MIMEParsingException: Missing start boundary",
            },
        ),  # G4 (M4.5): NEW-1 is DEV-09; the body from docs/evidence/M4.5/uploadImage-zero-parts-local.txt
    ],
)
def test_spec_and_overrides_accepts_the_approved_responses(
    method: str, path: str, operation_id: str, status: int, body: Any
) -> None:
    case, response = fake_exchange(method, path, operation_id, status, body)
    assert checks.spec_and_overrides(cast(Any, None), response, case) is None


def test_spec_and_overrides_reports_undocumented_statuses_as_assertions() -> None:
    case, response = fake_exchange("POST", "/pet/{petId}/uploadImage", "uploadFile", 404, {"code": 404})
    with pytest.raises(AssertionError, match=r"^undocumented response: .*uploadImage -> 404"):
        checks.spec_and_overrides(cast(Any, None), response, case)


def test_spec_and_overrides_reports_schema_violations_as_assertions() -> None:
    case, response = fake_exchange("GET", "/user/login", "loginUser", 200, {"code": 200})
    with pytest.raises(AssertionError, match=r"^schema violation: loginUser"):
        checks.spec_and_overrides(cast(Any, None), response, case)


def test_content_type_is_not_required_on_an_empty_body() -> None:
    case, response = fake_exchange("DELETE", "/user/{username}", "deleteUser", 404, None)
    assert checks.content_type_when_body(cast(Any, None), response, case) is None


def test_the_check_list() -> None:
    names = [check.__name__ for check in checks.CHECKS]
    assert names == [
        "not_a_server_error",
        "spec_and_overrides",
        "content_type_when_body",
        "response_headers_conformance",
    ]


# --- findings, classification, known issues ---


def finding(operation_id: str, status: int, check: str = "ST901 Custom check failed", **kw: str) -> Finding:
    return Finding(
        operation=kw.get("operation", f"X /{operation_id}"),
        operation_id=operation_id,
        check=check,
        status=status,
        detail=kw.get("detail", ""),
        curl=kw.get("curl", "curl -X GET http://localhost/x"),
        body=kw.get("body", ""),
    )


@pytest.mark.parametrize(
    ("item", "dev_id"),
    [
        (finding("loginUser", 200, "ST108 Response header does not conform to the schema"), "DEV-23"),
        (finding("loginUser", 200, detail="schema violation: ... is not of type 'string'"), "DEV-23"),
        (finding("createUsersWithListInput", 500, "ST101 Server error"), "DEV-28"),
        (finding("placeOrder", 500, "ST101 Server error"), "DEV-16"),
        (finding("getInventory", 500, "ST101 Server error"), "DEV-27"),
        (finding("deleteOrder", 404, body="java.lang.NumberFormatException: For input"), "DEV-14"),
        (finding("uploadFile", 400, detail="undocumented response"), NEW),
        (finding("loginUser", 500, "ST101 Server error"), NEW),
        (finding("getUserByName", 400, "ST105 Undocumented Content-Type"), NEW),
    ],
)
def test_classification_by_description(item: Finding, dev_id: str) -> None:
    assert item.classification == dev_id
    assert findings.classify(item).note


def test_every_rule_names_a_real_deviation() -> None:
    from petstore.utils.known_issues import load_deviations

    deviations = load_deviations()
    assert {rule.dev_id for rule in findings.RULES} <= set(deviations)
    assert set(known.FIXED_KNOWN_ISSUES.values()) <= set(deviations)


def test_finding_round_trips_through_json() -> None:
    item = finding("uploadFile", 400, body="x")
    assert Finding.from_dict(json.loads(json.dumps(item.to_dict()))) == item


def test_render_markdown_groups_and_dedupes() -> None:
    a = finding("uploadFile", 400, operation="POST /pet/{petId}/uploadImage", curl="curl a")
    b = finding("loginUser", 200, "ST108 Response header | x", operation="GET /user/login", curl="curl b")
    text = findings.render_markdown([a, b, a], header="seed 1", operations_run=["o"] * 20)
    assert "Operations fuzzed: 20." in text
    assert "Findings: 2 " in text
    assert text.index("## GET /user/login") < text.index("## POST /pet/{petId}/uploadImage")
    assert "| `POST /pet/{petId}/uploadImage` | ST901 Custom check failed | 400 | NEW |" in text
    assert "ST108 Response header \\| x" in text
    assert "```\ncurl a\n```" in text


def test_render_markdown_without_findings() -> None:
    assert "No findings" in findings.render_markdown([], header="h")


def test_operation_label() -> None:
    assert known.operation_label("test_operation_conforms[GET /user/login]") == "GET /user/login"
    assert known.operation_label("test_other") is None


def test_raise_findings_by_expectation() -> None:
    login = finding("loginUser", 200, "ST108 Response header does not conform to the schema")
    upload = finding("uploadFile", 400)
    with pytest.raises(runner.ContractViolation) as plain:
        runner.raise_findings("m", [upload], None)
    assert isinstance(plain.value, AssertionError)
    with pytest.raises(runner.KnownDeviationReproduced) as known_dev:
        runner.raise_findings("m", [login], "DEV-23")
    assert isinstance(known_dev.value, AssertionError)
    with pytest.raises(
        runner.UnexpectedFinding, match="also found: ST901 Custom check failed -> NEW"
    ) as other:
        runner.raise_findings("m", [login, upload], "DEV-23")
    assert not isinstance(other.value, AssertionError)  # the strict xfail must not absorb it
    group = ExceptionGroup("hypothesis", [plain.value, known_dev.value, ValueError("x")])
    assert runner.findings_of(group) == [upload, login]


def test_explored_known_issue_only_for_all_known_findings() -> None:
    login = finding("loginUser", 200, "ST108 Response header does not conform to the schema")
    order = finding("placeOrder", 500, "ST101 Server error")
    upload = finding("uploadFile", 400)
    known_only = runner.ContractViolation("m", [login, order])
    reason = runner.explored_known_issue(known_only)
    assert reason is not None
    assert reason.startswith("DEV-16: ")
    assert "; DEV-23: " in reason
    assert "https://" in reason
    grouped = ExceptionGroup("hypothesis", [known_only, runner.ContractViolation("m", [login])])
    assert runner.explored_known_issue(grouped) == reason
    # A NEW finding, an exception without findings, or an empty finding list keeps the item failed.
    assert runner.explored_known_issue(runner.ContractViolation("m", [login, upload])) is None
    assert runner.explored_known_issue(ExceptionGroup("h", [known_only, ValueError("x")])) is None
    assert runner.explored_known_issue(ValueError("x")) is None
    assert runner.explored_known_issue(runner.ContractViolation("m", [])) is None


def test_explored_known_issue_reason_lands_in_the_known_issue_category() -> None:
    from petstore.utils.allure_report import categorize

    reason = runner.explored_known_issue(
        runner.ContractViolation(
            "m", [finding("loginUser", 200, "ST108 Response header does not conform to the schema")]
        )
    )
    message = f"XFAIL {reason}\n\npetstore.contract.runner.ContractViolation: m"  # allure-pytest's form
    assert categorize("skipped", message) == ["Known issue (documented deviation)"]


def test_the_schema_is_the_pinned_file_with_20_operations() -> None:
    labels = [result.ok().label for result in runner.SCHEMA.get_all_operations()]
    assert len(labels) == 20
    assert "GET /user/login" in labels
    assert set(known.FIXED_KNOWN_ISSUES) <= set(labels)


# --- the real collection, in a subprocess (no network: proxies point at a closed port) ---


def run_contract_collection(*args: str, **env: str) -> subprocess.CompletedProcess[str]:
    closed = "http://127.0.0.1:9"
    environ = {k: v for k, v in os.environ.items() if not k.startswith(("PETSTORE_", "CONTRACT_"))}
    environ.update(
        PETSTORE_COVERAGE="0", HTTP_PROXY=closed, HTTPS_PROXY=closed, ALL_PROXY=closed, NO_PROXY="", **env
    )
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-m",
        "contract",
        "-p",
        "no:randomly",
        "-p",
        "no:cacheprovider",
    ]
    return subprocess.run(
        [*command, "-n", "0", "-q", "-rs", *args],
        cwd=REPO_ROOT,
        env=environ,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def test_public_env_skips_every_contract_item() -> None:
    result = run_contract_collection("--env", "public", "tests/contract")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "20 skipped" in result.stdout
    assert "no fuzzing on environment 'public'" in result.stdout


def test_a_public_base_url_stops_the_session_even_on_local() -> None:
    result = run_contract_collection(
        "--env", "local", "tests/contract", PETSTORE_BASE_URL="https://petstore.swagger.io/v2"
    )
    assert result.returncode == pytest.ExitCode.USAGE_ERROR, result.stdout + result.stderr
    assert "refusing to fuzz https://petstore.swagger.io/v2" in result.stdout + result.stderr
