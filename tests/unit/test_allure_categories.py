"""Allure categories (brief M4.3 item 1): every failure kind lands in exactly one category.

The proof runs a real pytest session (the root conftest, allure-pytest, the real client on a mock transport)
that produces each failure kind, then matches the result files against the ``categories.json`` the session
copied into the results directory, with Allure's rule (:func:`petstore.utils.allure_report.categorize`)."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import petstore.data
import petstore.utils.schema  # noqa: F401  (imports every ContractError subclass)
from petstore.errors import ContractError, PreconditionFailed
from petstore.utils.allure_report import (
    CATEGORIES_PATH,
    XPASS_HINT,
    categorize,
    categorize_result,
    copy_categories,
    describe_strict_xpass,
    load_categories,
    strict_xpass_message,
)

pytestmark = pytest.mark.unit
pytest_plugins = ["pytester"]

ROOT_CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"

KNOWN = "Known issue (documented deviation)"
XPASS = "Known issue passed: deviation fixed?"
INFRA = "Infrastructure"
PRODUCT = "Product defect (5xx)"
CONTRACT = "Contract violation (schema)"
UNDOCUMENTED = "Undocumented response"
PRECONDITION = "Precondition failed"
NFR = "Soft NFR breach (does not fail the run)"
TEST_DEFECT = "Test defect"

KINDS_MODULE = """
import allure
import httpx
import pytest

from petstore.client import PetstoreClient
from petstore.data import CleanupRegistry, ResourceFactory
from petstore.utils.known_issues import known_issue
from petstore.utils.polling import poll_until


def client(settings, *answers, **changes):
    script = list(answers)

    def handler(request):
        answer = script.pop(0) if len(script) > 1 else script[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    return PetstoreClient(settings.model_copy(update=changes), transport=httpx.MockTransport(handler))


def response(status, body=None):
    return httpx.Response(status, json={} if body is None else body)


@known_issue("DEV-15")
def test_known_issue(settings):
    result = client(settings, response(200)).pet.get_pet_by_id(1)
    assert result.status == 404, result


@known_issue("DEV-15")
def test_known_issue_xpass(settings):
    result = client(settings, response(404)).pet.get_pet_by_id(1)
    assert result.status == 404, result


def test_product_defect_status(settings):
    result = client(settings, response(500)).pet.get_pet_by_id(1)
    assert result.status == 200, result


def test_product_defect_status_without_message(settings):
    result = client(settings, response(501)).store.get_inventory()
    assert result.status == 200


def test_product_defect_undocumented_500(settings):
    client(settings, response(500)).pet.get_pet_by_id(1).validate()


def test_contract_violation(settings):
    client(settings, response(200, {"name": 5, "photoUrls": []})).pet.get_pet_by_id(1).validate()


def test_undocumented_response(settings):
    client(settings, response(418)).pet.get_pet_by_id(1).validate()


@known_issue("DEV-15")
def test_undocumented_response_in_known_issue(settings):
    client(settings, response(418)).pet.get_pet_by_id(1).validate()


def test_precondition_create_failed(settings):
    api = client(settings, response(500))
    ResourceFactory(api, CleanupRegistry.for_client(api)).pet()


def test_precondition_read_only(settings):
    api = client(settings, response(200), read_only=True)
    ResourceFactory(api, CleanupRegistry.for_client(api)).pet()


def test_precondition_read_only_http_layer(settings):
    client(settings, response(200), read_only=True).user.logout_user()
    client(settings, response(200), read_only=True).store.delete_order(1)


def test_infrastructure_connect_error(settings):
    client(settings, httpx.ConnectError("connection refused")).pet.get_pet_by_id(1)


def test_infrastructure_read_timeout(settings):
    client(settings, httpx.ReadTimeout("timed out")).pet.get_pet_by_id(1)


def test_infrastructure_503_after_retries(settings):
    result = client(settings, response(503)).pet.get_pet_by_id(1)
    assert result.status == 200, result


def test_infrastructure_poll_timeout(settings):
    poll_until(lambda: None, timeout=0, description="pet readable")


def test_test_defect_assertion(settings):
    result = client(settings, response(404)).pet.get_pet_by_id(1)
    assert result.status == 200, result


def test_test_defect_error():
    {}["missing"]


@pytest.fixture
def broken_fixture():
    raise KeyError("fixture bug")


def test_test_defect_fixture_error(broken_fixture):
    pass


def test_passes():
    pass


def test_skipped():
    pytest.skip("not here")
"""

EXPECTED: dict[str, list[str]] = {
    "test_known_issue": [KNOWN],
    "test_known_issue_xpass": [XPASS],
    "test_product_defect_status": [PRODUCT],
    "test_product_defect_status_without_message": [PRODUCT],
    "test_product_defect_undocumented_500": [PRODUCT],
    "test_contract_violation": [CONTRACT],
    "test_undocumented_response": [UNDOCUMENTED],
    "test_undocumented_response_in_known_issue": [UNDOCUMENTED],
    "test_precondition_create_failed": [PRECONDITION],
    "test_precondition_read_only": [PRECONDITION],
    "test_precondition_read_only_http_layer": [PRECONDITION],
    "test_infrastructure_connect_error": [INFRA],
    "test_infrastructure_read_timeout": [INFRA],
    "test_infrastructure_503_after_retries": [INFRA],
    "test_infrastructure_poll_timeout": [INFRA],
    "test_test_defect_assertion": [TEST_DEFECT],
    "test_test_defect_error": [TEST_DEFECT],
    "test_test_defect_fixture_error": [TEST_DEFECT],
    "test_passes": [],
    "test_skipped": [],
}


@pytest.fixture(scope="module")
def results(pytester_module: Path) -> dict[str, dict[str, Any]]:
    by_name: dict[str, dict[str, Any]] = {}
    for path in (pytester_module / "allure").glob("*-result.json"):
        data = json.loads(path.read_text())
        by_name[data["name"]] = data
    return by_name


@pytest.fixture(scope="module")
def pytester_module(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One subprocess session for the whole module (it is the slow part)."""
    import subprocess
    import sys

    root = tmp_path_factory.mktemp("kinds")
    (root / "conftest.py").write_text(ROOT_CONFTEST.read_text())
    (root / "unit").mkdir()  # the root conftest's rule-3 check skips unit/
    (root / "unit" / "test_kinds.py").write_text(textwrap.dedent(KINDS_MODULE))
    (root / "pytest.ini").write_text("[pytest]\n")
    env = {**__import__("os").environ, "PETSTORE_COVERAGE": "0"}
    env.pop("PETSTORE_BASE_URL", None)
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            "-p",
            "no:randomly",
            "-p",
            "no:xdist",
            f"--alluredir={root / 'allure'}",
            "unit",
        ],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 1, completed.stdout + completed.stderr  # failures expected
    return root


def test_the_session_copies_categories_json(pytester_module: Path) -> None:
    copied = pytester_module / "allure" / "categories.json"
    assert copied.read_bytes() == CATEGORIES_PATH.read_bytes()


def test_every_failure_kind_lands_in_exactly_its_category(
    results: dict[str, dict[str, Any]], pytester_module: Path
) -> None:
    categories = load_categories(pytester_module / "allure" / "categories.json")
    assert set(results) == set(EXPECTED)
    actual = {name: categorize_result(result, categories) for name, result in results.items()}
    assert actual == EXPECTED
    for name, result in results.items():  # every failed or broken result has a category
        if result["status"] in ("failed", "broken"):
            assert actual[name], name


def test_the_strict_xpass_gets_a_message(results: dict[str, dict[str, Any]]) -> None:
    xpass = results["test_known_issue_xpass"]
    assert xpass["status"] == "failed"
    message = xpass["statusDetails"]["message"]
    assert message.startswith("[XPASS(strict)] DEV-15: ")
    assert XPASS_HINT in message


def test_known_issue_results_carry_the_dev_tag(results: dict[str, dict[str, Any]]) -> None:
    labels = {(label["name"], label["value"]) for label in results["test_known_issue"]["labels"]}
    assert ("tag", "known_issue") not in labels  # unit/ items get no catalogue labels
    links = results["test_known_issue"]["links"]
    assert any(link["type"] == "issue" for link in links)


# The categories on their own: exclusive, and complete for every framework error type

MESSAGES: list[tuple[str, str | None, list[str]]] = [
    ("skipped", "XFAIL DEV-16: Wrong-typed JSON fields return 500 (url)\n\nAssertionError: x", [KNOWN]),
    ("skipped", "XFAIL DEV-16: t\n\npetstore.utils.schema.SchemaViolation: op -> 200", [KNOWN]),
    ("skipped", "Skipped: local_only", []),
    ("skipped", "XFAIL plain reason", []),
    ("failed", "[XPASS(strict)] DEV-16: title (url)", [XPASS]),
    ("failed", None, []),  # Allure's own fallback; describe_strict_xpass prevents this for XPASS
    ("broken", "httpx.ConnectError: [Errno 61] Connection refused", [INFRA]),
    ("broken", "httpx.ConnectTimeout: timed out", [INFRA]),
    ("broken", "httpx.RemoteProtocolError: Server disconnected", [INFRA]),
    ("broken", "httpcore.ReadError: x", [INFRA]),
    ("broken", "TimeoutError: x", [INFRA]),
    ("failed", "petstore.utils.polling.PollTimeoutError: pet readable after create: timed out", [INFRA]),
    ("failed", "AssertionError: Result(getPetById GET /pet/{petId} -> 502)\nassert 502 == 200", [INFRA]),
    ("failed", "AssertionError: assert 504 == 200\n +  where 504 = Result(x GET /p -> 504).status", [INFRA]),
    (
        "broken",
        "petstore.utils.schema.UndocumentedResponse: GET /pet/{petId} -> 503 is not documented",
        [INFRA],
    ),
    ("failed", "AssertionError: Result(updatePet PUT /pet -> 500)\nassert 500 == 200", [PRODUCT]),
    ("failed", "AssertionError: Result(x POST /store/order -> 599)\nassert 599 == 400", [PRODUCT]),
    ("broken", "petstore.utils.schema.UndocumentedResponse: PUT /pet -> 500 is not documented", [PRODUCT]),
    ("broken", "petstore.errors.ContractError: PUT /pet -> 500 changed", [PRODUCT]),
    ("failed", "petstore.utils.schema.SchemaViolation: getPetById GET /pet/{petId} -> 200: bad", [CONTRACT]),
    (
        "broken",
        "petstore.utils.schema.UndocumentedResponse: GET /store/inventory -> 406 is not",
        [UNDOCUMENTED],
    ),
    ("broken", "petstore.errors.ContractError: something new", [UNDOCUMENTED]),
    ("broken", "petstore.errors.PreconditionFailed: factory precondition: x", [PRECONDITION]),
    ("broken", "petstore.errors.ReadOnlyEnvironmentError: POST /pet refused", [PRECONDITION]),
    (
        "broken",
        "petstore.data.factories.CreateFailed: Result(addPet POST /pet -> 500): expected 200",
        [PRECONDITION],
    ),
    ("failed", "NFR-01 soft breach: p95 912 ms >= 800 ms over 25 samples", [NFR]),
    (
        "failed",
        "AssertionError: Result(getPetById GET /pet/{petId} -> 404)\nassert 404 == 200",
        [TEST_DEFECT],
    ),
    ("failed", "AssertionError: assert [1] == [2]", [TEST_DEFECT]),
    ("failed", "Failed: DID NOT RAISE <class 'ValueError'>", [TEST_DEFECT]),
    ("broken", "pydantic_core._pydantic_core.ValidationError: 1 validation error", [TEST_DEFECT]),
    ("broken", "KeyError: 'x'", [TEST_DEFECT]),
    ("broken", "TypeError: multi\nline\n-> 500 later in the text", [TEST_DEFECT]),
    ("passed", None, []),
    ("passed", "XPASS DEV-1: non-strict", []),
]


@pytest.mark.parametrize(("status", "message", "expected"), MESSAGES)
def test_message_table(status: str, message: str | None, expected: list[str]) -> None:
    assert categorize(status, message) == expected


@pytest.mark.parametrize("status", ["failed", "broken"])
def test_every_framework_error_type_has_its_category(status: str) -> None:
    def subclasses(base: type) -> set[type]:
        found = {base}
        for sub in base.__subclasses__():
            found |= subclasses(sub)
        return found

    for kind in subclasses(PreconditionFailed):
        assert categorize(status, f"{kind.__module__}.{kind.__qualname__}: x") == [PRECONDITION], kind
    for kind in subclasses(ContractError):
        assert categorize(status, f"{kind.__module__}.{kind.__qualname__}: x") == [UNDOCUMENTED], kind


def test_categories_file_is_valid_allure_format() -> None:
    entries = json.loads(CATEGORIES_PATH.read_text())
    names = [entry["name"] for entry in entries]
    assert len(names) == len(set(names)) == 9
    for entry in entries:
        assert set(entry) <= {"name", "description", "matchedStatuses", "messageRegex", "traceRegex"}
        assert set(entry["matchedStatuses"]) <= {"failed", "broken", "skipped", "passed", "unknown"}
        assert entry["messageRegex"].startswith("(?s)")  # same result with or without Java's DOTALL


def test_copy_categories(tmp_path: Path) -> None:
    target = copy_categories(tmp_path / "new")
    assert target.name == "categories.json"
    assert target.read_bytes() == CATEGORIES_PATH.read_bytes()


def test_strict_xpass_message_only_for_strict_xpass() -> None:
    assert strict_xpass_message("[XPASS(strict)] DEV-1: t") == f"[XPASS(strict)] DEV-1: t\n\n{XPASS_HINT}"
    assert strict_xpass_message("AssertionError") is None
    assert strict_xpass_message(None) is None


def test_describe_strict_xpass_ignores_other_reports_and_missing_listener() -> None:
    passed = SimpleNamespace(when="call", failed=False, longrepr=None)
    setup = SimpleNamespace(when="setup", failed=True, longrepr="[XPASS(strict)] x")
    xpass = SimpleNamespace(when="call", failed=True, longrepr="[XPASS(strict)] DEV-1: t")
    no_allure = SimpleNamespace(
        nodeid="t", config=SimpleNamespace(pluginmanager=SimpleNamespace(get_plugin=lambda name: None))
    )
    assert not describe_strict_xpass(no_allure, passed)
    assert not describe_strict_xpass(no_allure, setup)
    assert not describe_strict_xpass(no_allure, xpass)
