"""Regression and negative: POST /user/createWithArray (USR-03) and /user/createWithList (USR-04).

Specs: ``docs/test-cases/user.md``. Both operations document only ``default``; the server answers exactly
200 + ApiResponse (DEV-08 override rows).
"""

from collections.abc import Callable

import allure
import pytest

from petstore.client import JSON, PetstoreClient, Result
from petstore.data import CleanupRegistry, build_user, new_username
from petstore.models import ApiResponse
from petstore.utils.known_issues import deviation_link, known_issue

pytestmark = [allure.feature("User")]


def _truncated_json(username: str) -> str:
    return f'[{{"username": "{username}"'


def _object_not_array(username: str) -> str:
    return f'{{"username": "{username}"}}'


def _not_json(username: str) -> str:
    return "not json"


def _array(username: str) -> str:
    return f'[{{"username": "{username}"}}]'


def _invalid_rows() -> list[object]:
    """T2 rows shared by USR-03 and USR-04: (body maker, Content-Type, status; ``None`` = any 4xx)."""
    return [
        pytest.param(_truncated_json, JSON, None, id="truncated-json", marks=known_issue("DEV-28").marks),
        pytest.param(_object_not_array, JSON, None, id="object-not-array", marks=known_issue("DEV-28").marks),
        pytest.param(_not_json, JSON, 400, id="not-json", marks=deviation_link("DEV-09")),
        pytest.param(_array, "text/plain", 415, id="text-plain", marks=deviation_link("DEV-09")),
    ]


def _assert_status(result: Result[ApiResponse], expected: int | None) -> None:
    """C3: ``None`` means any 4xx (``400 <= status <= 499``), else the exact status."""
    if expected is None:
        assert 400 <= result.status <= 499, result
    else:
        assert result.status == expected, result


@allure.id("USR-03")
@pytest.mark.regression
@pytest.mark.writes
@allure.story("createUsersWithArrayInput")
@allure.title("POST /user/createWithArray with 1 and 5 users, and invalid bodies")
@deviation_link("DEV-08")
@pytest.mark.parametrize("count", [pytest.param(1, id="one"), pytest.param(5, id="five")])
def test_create_users_with_array(api: PetstoreClient, cleanup: CleanupRegistry, count: int) -> None:
    users = [build_user() for _ in range(count)]
    for user in users:
        assert user.username is not None
        cleanup.register_user(user.username)

    result = api.user.create_users_with_array_input(users)

    assert result.status == 200, result
    result.validate()
    for user in users:
        assert user.username is not None
        got = api.user.get_user_by_name(user.username)
        assert got.status == 200, got
        assert got.validate().parse() == user


@allure.id("USR-03")
@pytest.mark.negative
@pytest.mark.writes
@allure.story("createUsersWithArrayInput")
@allure.title("POST /user/createWithArray with 1 and 5 users, and invalid bodies")
@pytest.mark.parametrize(("make_body", "content_type", "expected"), _invalid_rows())
def test_create_users_with_array_invalid_body(
    api: PetstoreClient,
    cleanup: CleanupRegistry,
    make_body: Callable[[str], str],
    content_type: str,
    expected: int | None,
) -> None:
    username = new_username()
    cleanup.register_user(username)  # C9: a rejected create could still store the user

    result = api.user.create_users_with_array_input(make_body(username), content_type=content_type)

    _assert_status(result, expected)
    result.validate()
    gone = api.user.get_user_by_name(username)
    assert gone.status == 404, gone  # nothing stored
    gone.validate()


@allure.id("USR-04")
@pytest.mark.regression
@pytest.mark.writes
@allure.story("createUsersWithListInput")
@allure.title("POST /user/createWithList with 1 and 5 users, an empty list, and invalid bodies")
@deviation_link("DEV-08")
@pytest.mark.parametrize(
    "count", [pytest.param(0, id="empty"), pytest.param(1, id="one"), pytest.param(5, id="five")]
)
def test_create_users_with_list(api: PetstoreClient, cleanup: CleanupRegistry, count: int) -> None:
    users = [build_user() for _ in range(count)]
    for user in users:
        assert user.username is not None
        cleanup.register_user(user.username)

    result = api.user.create_users_with_list_input(users)

    assert result.status == 200, result
    result.validate()
    for user in users:
        assert user.username is not None
        got = api.user.get_user_by_name(user.username)
        assert got.status == 200, got
        assert got.validate().parse() == user


@allure.id("USR-04")
@pytest.mark.negative
@pytest.mark.writes
@allure.story("createUsersWithListInput")
@allure.title("POST /user/createWithList with 1 and 5 users, an empty list, and invalid bodies")
@pytest.mark.parametrize(("make_body", "content_type", "expected"), _invalid_rows())
def test_create_users_with_list_invalid_body(
    api: PetstoreClient,
    cleanup: CleanupRegistry,
    make_body: Callable[[str], str],
    content_type: str,
    expected: int | None,
) -> None:
    username = new_username()
    cleanup.register_user(username)  # C9: a rejected create could still store the user

    result = api.user.create_users_with_list_input(make_body(username), content_type=content_type)

    _assert_status(result, expected)
    result.validate()
    gone = api.user.get_user_by_name(username)
    assert gone.status == 404, gone  # nothing stored
    gone.validate()
