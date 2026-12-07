"""Regression and negative: POST /user (USR-01, USR-02). Specs: ``docs/test-cases/user.md``.

USR-01 ``all-fields-json`` is covered by ``tests/smoke/test_smoke_user.py`` (C14) and is not repeated here.
"""

from collections.abc import Callable
from typing import Any

import allure
import pytest

from petstore.client import JSON, XML, PetstoreClient
from petstore.client.user import UserBody
from petstore.data import CleanupRegistry, build_user, new_username
from petstore.models import User
from petstore.utils.known_issues import deviation_link, known_issue

pytestmark = [allure.feature("User"), allure.story("createUser")]


@allure.id("USR-01")
@pytest.mark.regression
@pytest.mark.writes
@allure.title("Create a user with all fields, then GET it")
@deviation_link("DEV-08")
@pytest.mark.parametrize(
    ("make_user", "accept", "compare_whole_user"),
    [
        pytest.param(build_user, XML, True, id="all-fields-xml"),
        # Q-12: no id and no other field; the server fills defaults, which are not asserted.
        pytest.param(lambda: User(username=new_username()), JSON, False, id="username-only"),
    ],
)
def test_create_user_round_trip(
    api: PetstoreClient,
    cleanup: CleanupRegistry,
    make_user: Callable[[], User],
    accept: str,
    compare_whole_user: bool,
) -> None:
    user = make_user()
    assert user.username is not None
    cleanup.register_user(user.username)

    created = api.user.create_user(user, accept=accept)
    assert created.status == 200, created
    created.validate()

    got = api.user.get_user_by_name(user.username, accept=accept)
    assert got.status == 200, got
    assert got.headers.get("content-type", "").startswith(accept), got.headers
    parsed = got.validate().parse()
    if compare_whole_user:
        assert parsed == user  # password included: the server returns it as stored
    else:
        assert parsed.username == user.username


def _malformed_for_username(username: str) -> UserBody:
    return f'{{"username": "{username}"'


def _id_string_for_username(username: str) -> UserBody:
    return {"id": "abc", "username": username}


def _valid_user(username: str) -> UserBody:
    return build_user(username=username)


@allure.id("USR-02")
@pytest.mark.negative
@pytest.mark.writes
@allure.title("POST /user with missing fields, wrong types, malformed JSON or the wrong Content-Type")
@pytest.mark.parametrize(
    ("make_body", "content_type", "expected"),
    [
        pytest.param(_malformed_for_username, JSON, 400, id="malformed", marks=deviation_link("DEV-08")),
        pytest.param(_id_string_for_username, JSON, 400, id="id-string", marks=known_issue("DEV-16").marks),
        pytest.param(_valid_user, "text/plain", 415, id="text-plain", marks=deviation_link("DEV-09")),
    ],
)
def test_create_user_invalid_body(
    api: PetstoreClient,
    cleanup: CleanupRegistry,
    make_body: Callable[[str], Any],
    content_type: str,
    expected: int,
) -> None:
    username = new_username()
    cleanup.register_user(username)  # C9: a rejected create could still store the user

    result = api.user.create_user(make_body(username), content_type=content_type)

    assert result.status == expected, result
    result.validate()


@allure.id("USR-02")
@pytest.mark.regression
@pytest.mark.writes
@allure.title("POST /user with missing fields, wrong types, malformed JSON or the wrong Content-Type")
@deviation_link("DEV-08")
def test_create_user_missing_optional_fields(api: PetstoreClient, cleanup: CleanupRegistry) -> None:
    # P-05: User has no required fields, so a body with only `username` is valid (never send `{}`).
    username = new_username()
    cleanup.register_user(username)

    created = api.user.create_user({"username": username})
    assert created.status == 200, created
    created.validate()

    got = api.user.get_user_by_name(username)
    assert got.status == 200, got
    assert got.validate().parse().username == username
