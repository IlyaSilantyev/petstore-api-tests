"""Regression and negative: PUT /user/{username} (USR-08, USR-09, USR-14)."""

import secrets
from collections.abc import Callable
from typing import Any

import allure
import pytest

from petstore.client import JSON, PetstoreClient
from petstore.client.user import UserBody
from petstore.data import CleanupRegistry, UserFactory, build_user
from petstore.models import User
from petstore.utils.known_issues import deviation_link, known_issue

pytestmark = [allure.feature("User"), allure.story("updateUser")]


def _all_fields() -> dict[str, Any]:
    # Explicit values, not Faker (pytest-randomly reseeds Faker per test).
    return {
        "first_name": "QaFirst",
        "last_name": "QaLast",
        "email": "qa.updated@example.com",
        "password": secrets.token_urlsafe(16),
        "phone": "+1-555-0100",
        "user_status": 1,
    }


def _one_field() -> dict[str, Any]:
    return {"first_name": "QaFirstOnly"}


@allure.id("USR-08")
@pytest.mark.regression
@pytest.mark.writes
@allure.title("Update user fields (PUT /user/{username})")
@deviation_link("DEV-06")
@pytest.mark.parametrize(
    "changes", [pytest.param(_all_fields, id="all-fields"), pytest.param(_one_field, id="one-field")]
)
def test_update_user_fields(
    api: PetstoreClient, user_factory: UserFactory, changes: Callable[[], dict[str, Any]]
) -> None:
    user = user_factory()
    assert user.username is not None
    updated = user.model_copy(update=changes())  # same id and username (renaming is not specified, Q-14)

    result = api.user.update_user(user.username, updated)
    assert result.status == 200, result
    result.validate()

    got = api.user.get_user_by_name(user.username)
    assert got.status == 200, got
    assert got.validate().parse() == updated


@allure.id("USR-09")
@pytest.mark.negative
@pytest.mark.writes
@allure.title("PUT a user that does not exist")
@known_issue("DEV-24")
def test_update_unknown_user(api: PetstoreClient, cleanup: CleanupRegistry) -> None:
    user = build_user()
    assert user.username is not None
    cleanup.register_user(user.username)  # C9: the server creates it today (DEV-24)

    result = api.user.update_user(user.username, user)

    assert result.status == 404, result
    result.validate()
    gone = api.user.get_user_by_name(user.username)
    assert gone.status == 404, gone
    gone.validate()


def _malformed_for_user(user: User) -> UserBody:
    return f'{{"username": "{user.username}"'


def _id_string_for_user(user: User) -> UserBody:
    return {"id": "abc", "username": user.username}


def _same_user(user: User) -> UserBody:
    return user


@allure.id("USR-14")
@pytest.mark.negative
@pytest.mark.writes
@allure.title("PUT /user/{username} with a malformed or wrong-typed body, or the wrong Content-Type")
@pytest.mark.parametrize(
    ("make_body", "content_type", "expected"),
    [
        pytest.param(_malformed_for_user, JSON, 400, id="malformed"),
        pytest.param(_id_string_for_user, JSON, 400, id="id-string", marks=known_issue("DEV-16").marks),
        pytest.param(_same_user, "text/plain", 415, id="text-plain", marks=deviation_link("DEV-09")),
    ],
)
def test_update_user_invalid_body(
    api: PetstoreClient,
    user_factory: UserFactory,
    make_body: Callable[[User], UserBody],
    content_type: str,
    expected: int,
) -> None:
    user = user_factory()
    assert user.username is not None

    result = api.user.update_user(user.username, make_body(user), content_type=content_type)

    assert result.status == expected, result
    result.validate()
    got = api.user.get_user_by_name(user.username)
    assert got.status == 200, got
    assert got.validate().parse() == user  # a rejected update changes nothing
