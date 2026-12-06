"""Regression and negative: GET /user/{username} (USR-05, USR-06, USR-07)."""

from collections.abc import Callable

import allure
import pytest

from petstore.client import JSON, XML, PetstoreClient
from petstore.data import CleanupRegistry, UserFactory, build_user, new_username
from petstore.utils.known_issues import deviation_link

pytestmark = [allure.feature("User"), allure.story("getUserByName")]

ACCEPT_ROWS = [pytest.param(JSON, id="json"), pytest.param(XML, id="xml")]


@allure.id("USR-05")
@pytest.mark.regression
@pytest.mark.writes
@allure.title("GET an existing user")
@pytest.mark.parametrize("accept", ACCEPT_ROWS)
def test_get_existing_user(api: PetstoreClient, user_factory: UserFactory, accept: str) -> None:
    user = user_factory()
    assert user.username is not None

    result = api.user.get_user_by_name(user.username, accept=accept)

    assert result.status == 200, result
    assert result.headers.get("content-type", "").startswith(accept), result.headers
    assert result.validate().parse() == user


@allure.id("USR-06")
@pytest.mark.negative
@allure.title("GET a user that does not exist")
@deviation_link("DEV-09")
@pytest.mark.parametrize("accept", ACCEPT_ROWS)
def test_get_unknown_user(api: PetstoreClient, accept: str) -> None:
    username = new_username()  # never created

    result = api.user.get_user_by_name(username, accept=accept)

    assert result.status == 404, result
    assert result.headers.get("content-type", "").startswith(accept), result.headers
    result.validate()
    assert result.text  # an ApiResponse; its code and message are not in the spec (DEV-09)


@allure.id("USR-07")
@pytest.mark.regression
@pytest.mark.writes
@allure.title("Special characters and URL encoding in the username")
@pytest.mark.parametrize(
    "suffix",
    [
        pytest.param(" x", id="space"),
        pytest.param("_ü日", id="unicode"),
        pytest.param("+x", id="plus"),
        pytest.param(".x", id="dot"),
        pytest.param("@example", id="at-sign"),
        pytest.param("%41", id="percent"),  # the client sends %2541; a decoded "A" would be another user
        pytest.param("/x", id="slash"),  # sent as %2Fx
    ],
)
def test_user_with_special_characters_round_trip(
    api: PetstoreClient, cleanup: CleanupRegistry, suffix: str
) -> None:
    name = new_username() + suffix
    user = build_user(username=name)
    cleanup.register_user(name)

    created = api.user.create_user(user)
    assert created.status == 200, created
    created.validate()

    got = api.user.get_user_by_name(name)
    assert got.status == 200, got
    assert got.validate().parse() == user


@allure.id("USR-07")
@pytest.mark.negative
@allure.title("Special characters and URL encoding in the username")
@deviation_link("DEV-26")
@pytest.mark.parametrize(
    "make_username",
    [
        # The spec's 400 "Invalid username supplied" cannot be produced (DEV-26): any string is a valid name.
        pytest.param(lambda: " ", id="whitespace-only"),
        pytest.param(lambda: new_username() + "_ü x/", id="unicode-space-slash"),
    ],
)
def test_get_unknown_special_username(api: PetstoreClient, make_username: Callable[[], str]) -> None:
    result = api.user.get_user_by_name(make_username())

    assert result.status == 404, result
    result.validate()
