"""``petstore.contract.runner``: ``call_and_check``, ``to_finding``, ``created_by`` (M6.2 MIN-9).

Real Schemathesis cases from the pinned spec; ``case.call`` is replaced by a scripted response, so there is no
network call.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest
import requests
from schemathesis import Response
from schemathesis.core.failures import FailureGroup

from petstore.config import Settings
from petstore.contract import runner
from petstore.contract.guard import FuzzingRefused

pytestmark = pytest.mark.unit

TARGET = Settings(
    name="unit",
    base_url="http://localhost:18999/api",
    spec_url="http://localhost:18999/api/swagger.json",
    allow_fuzzing=True,
)
PET = {"id": 7, "name": "doggie", "photoUrls": ["u"], "tags": [], "status": "available"}


def respond(case: Any, status: int, body: Any = None, content_type: str = "application/json") -> Response:
    content = b"" if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
    request = requests.Request(case.method, f"{TARGET.base_url}{case.formatted_path}").prepare()
    headers = {"content-type": [content_type]} if content else {}
    return Response(
        status_code=status, headers=headers, content=content, request=request, elapsed=0.01, verify=True
    )


_SCRIPT: dict[int, tuple[int, Any, list[dict[str, Any]] | None]] = {}


@pytest.fixture(autouse=True)
def _scripted_calls(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """``Case.call`` answers from :data:`_SCRIPT` (``Case`` has slots, so the class is patched)."""

    def call(case: Any, **kwargs: Any) -> Response:
        status, body, calls = _SCRIPT[id(case)]
        if calls is not None:
            calls.append(kwargs)
        return respond(case, status, body)

    case_type = type(runner.SCHEMA["/pet/{petId}"]["GET"].Case(path_parameters={"petId": 1}))
    monkeypatch.setattr(case_type, "call", call)
    yield
    _SCRIPT.clear()


def scripted(case: Any, status: int, body: Any = None, calls: list[dict[str, Any]] | None = None) -> Any:
    """``case``, whose ``call`` answers ``status`` / ``body`` and records its keyword arguments."""
    _SCRIPT[id(case)] = (status, body, calls)
    return case


def get_pet(pet_id: int = 7) -> Any:
    return runner.SCHEMA["/pet/{petId}"]["GET"].Case(path_parameters={"petId": pet_id})


def add_pet(body: Any) -> Any:
    return runner.SCHEMA["/pet"]["POST"].Case(body=body, media_type="application/json")


# call_and_check


def test_a_conforming_response_is_returned_and_creates_nothing() -> None:
    calls: list[dict[str, Any]] = []
    registered: list[tuple[str, object]] = []
    case = scripted(get_pet(), 200, PET, calls)
    response = runner.call_and_check(case, TARGET, register=lambda *a: registered.append(a))
    assert response.status_code == 200
    assert calls == [{"base_url": TARGET.base_url, "timeout": TARGET.timeout_s}]
    assert registered == []


def test_the_guard_runs_before_any_request() -> None:
    calls: list[dict[str, Any]] = []
    public = TARGET.model_copy(update={"base_url": "https://petstore.swagger.io/v2"})
    with pytest.raises(FuzzingRefused):
        runner.call_and_check(scripted(get_pet(), 200, PET, calls), public, register=lambda *a: None)
    assert calls == []


def test_what_a_failing_example_created_is_registered_before_the_checks_raise() -> None:
    registered: list[tuple[str, object]] = []
    case = scripted(add_pet({"name": "doggie", "photoUrls": []}), 200, {"id": 42, "photoUrls": "not-a-list"})
    with pytest.raises(runner.ContractViolation) as raised:
        runner.call_and_check(case, TARGET, register=lambda *a: registered.append(a))
    assert registered == [("pet", 42)]
    assert isinstance(raised.value, AssertionError)
    assert raised.value.findings
    assert {f.operation for f in raised.value.findings} == {"POST /pet"}


def test_a_server_error_with_an_expected_dev_elsewhere_is_unexpected() -> None:
    case = scripted(get_pet(), 500, {"code": 500, "type": "unknown", "message": "boom"})
    with pytest.raises(runner.UnexpectedFinding) as raised:
        runner.call_and_check(case, TARGET, register=lambda *a: None, expected_dev="DEV-23")
    assert not isinstance(raised.value, AssertionError)  # a strict xfail must not absorb it
    assert all(f.status == 500 for f in raised.value.findings)


# to_finding


def failures_of(case: Any, response: Response) -> list[Any]:
    with pytest.raises(FailureGroup) as group:
        case.validate_response(response, checks=list(runner.CHECKS))
    return list(group.value.exceptions)


def test_to_finding_keeps_the_evidence_masked_and_short() -> None:
    case = get_pet(9)
    body = {"message": "x " * 400, "password": "s3cret"}
    response = respond(case, 500, body)
    failure = failures_of(case, response)[0]
    found = runner.to_finding(case, response, failure, TARGET.base_url)
    assert (found.operation, found.operation_id, found.status) == ("GET /pet/{petId}", "getPetById", 500)
    assert found.check == f"{failure.code} {failure.title}"
    assert found.detail
    assert "\n" not in found.detail
    assert found.curl.startswith("curl")
    assert f"{TARGET.base_url}/pet/9" in found.curl
    assert "s3cret" not in found.body
    assert len(found.body) <= 300
    assert "  " not in found.body  # whitespace collapsed


def test_to_finding_with_an_empty_body() -> None:
    case = get_pet()
    response = respond(case, 503)
    found = runner.to_finding(case, response, failures_of(case, response)[0], TARGET.base_url)
    assert (found.status, found.body) == (503, "")


# created_by


def test_created_by_reads_the_response_then_the_request() -> None:
    case = add_pet({"id": 5, "name": "n", "photoUrls": []})
    assert runner.created_by(case, respond(case, 200, {"id": 6, "name": "n", "photoUrls": []})) == [
        ("pet", 6)
    ]
    assert runner.created_by(case, respond(case, 200, b"not json", "text/plain")) == [("pet", 5)]
    assert runner.created_by(case, respond(case, 405)) == []
    assert runner.created_by(get_pet(), respond(get_pet(), 200, PET)) == []


def test_created_by_users_come_from_the_request_and_the_path() -> None:
    create = runner.SCHEMA["/user"]["POST"].Case(body={"username": "qa_x_1"}, media_type="application/json")
    assert runner.created_by(create, respond(create, 200, {"code": 200, "message": "1"})) == [
        ("user", "qa_x_1")
    ]
    update = runner.SCHEMA["/user/{username}"]["PUT"].Case(
        path_parameters={"username": "qa_x_2"}, body={"username": "qa_x_2"}, media_type="application/json"
    )
    assert ("user", "qa_x_2") in runner.created_by(update, respond(update, 200))
