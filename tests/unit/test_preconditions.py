"""``expect_status`` (M6.2 MAJ-2): a precondition failure in a ``known_issue`` test fails, never xfails."""

from __future__ import annotations

import httpx
import pytest
from mock_sut import MockSut

from petstore.client import PetstoreClient
from petstore.errors import PreconditionFailed
from petstore.utils.preconditions import expect_status

pytestmark = pytest.mark.unit
pytest_plugins = ["pytester"]


def test_matching_status_returns_the_same_result(api: PetstoreClient, sut: MockSut) -> None:
    sut.script.append(httpx.Response(200, json={"code": 200, "type": "unknown", "message": "ok"}))
    result = api.user.logout_user()
    assert expect_status(result, 200) is result
    assert result.validated is False  # no validation unless asked


def test_other_status_raises_precondition_failed_with_the_result(api: PetstoreClient, sut: MockSut) -> None:
    sut.script.append(httpx.Response(500, json={"message": "boom", "password": "s3cret"}))
    result = api.user.login_user("qa_x_1", "pw")
    with pytest.raises(PreconditionFailed) as raised:
        expect_status(result, 200)
    assert not isinstance(raised.value, AssertionError)
    message = str(raised.value)
    assert "Result(loginUser GET /user/login -> 500)" in message
    assert "expected status 200" in message
    assert "boom" in message
    assert "s3cret" not in message  # the body is masked


def test_validate_passes_a_valid_body(api: PetstoreClient, sut: MockSut) -> None:
    sut.script.append(httpx.Response(200, json=[{"id": 1, "name": "d", "photoUrls": []}]))
    result = expect_status(api.pet.find_pets_by_status("available"), 200, validate=True)
    assert result.validated is True


def test_validate_turns_a_schema_violation_into_precondition_failed(
    api: PetstoreClient, sut: MockSut
) -> None:
    sut.script.append(httpx.Response(200, json=[{"id": "not-an-int"}]))
    result = api.pet.find_pets_by_status("available")
    with pytest.raises(PreconditionFailed, match=r"findPetsByStatus GET /pet/findByStatus -> 200"):
        expect_status(result, 200, validate=True)


def test_status_is_checked_before_validation(api: PetstoreClient, sut: MockSut) -> None:
    sut.script.append(httpx.Response(404, json=[{"id": "not-an-int"}]))
    with pytest.raises(PreconditionFailed, match="expected status 200"):
        expect_status(api.pet.find_pets_by_status("available"), 200, validate=True)


KNOWN_ISSUE_MODULE = """
import pytest

from petstore.errors import PreconditionFailed
from petstore.utils.known_issues import known_issue


@known_issue("DEV-23")
def test_precondition_breaks():
    raise PreconditionFailed("precondition: login answered 500")


@known_issue("DEV-23")
def test_plain_assert_precondition_breaks():
    assert 500 == 200, "precondition written as a plain assert"


@known_issue("DEV-23")
def test_deviation_step_fails():
    assert False, "the deviation"
"""


def test_a_precondition_failure_fails_the_strict_xfail(pytester: pytest.Pytester) -> None:
    """The MAJ-2 bug and its fix side by side: a plain-assert precondition is absorbed as the known issue,
    ``PreconditionFailed`` fails the test."""
    pytester.makepyfile(test_known=KNOWN_ISSUE_MODULE)
    outcome = pytester.runpytest_inprocess("-p", "no:randomly", "-p", "no:xdist", "-p", "no:cacheprovider")
    outcome.assert_outcomes(failed=1, xfailed=2)
    outcome.stdout.fnmatch_lines(["FAILED test_known.py::test_precondition_breaks - *"])
