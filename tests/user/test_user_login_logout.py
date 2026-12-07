"""Regression and negative: GET /user/login and /user/logout (USR-11, USR-12, USR-13).

Specs: ``docs/test-cases/user.md``. The login body mismatch (DEV-23) is asserted once, in
``test_login_body_is_a_string`` (G3 Q-15); the other login responses skip ``validate()`` with a comment.
"""

import secrets
from collections.abc import Callable

import allure
import pytest

from petstore.client import PetstoreClient
from petstore.data import UserFactory, new_username
from petstore.data.constants import K
from petstore.utils.known_issues import deviation_link, known_issue
from petstore.utils.preconditions import expect_status
from petstore.utils.schema import is_rfc3339_date_time

pytestmark = [allure.feature("User")]


@allure.id("USR-11")
@pytest.mark.regression
@pytest.mark.writes
@allure.story("loginUser")
@allure.title("Log in with valid credentials")
@deviation_link("DEV-23")
def test_login_flow_and_headers(api: PetstoreClient, user_factory: UserFactory) -> None:
    user = user_factory()
    assert user.username is not None

    result = api.user.login_user(user.username, user.password)

    assert result.status == 200, result
    assert "X-Rate-Limit" in result.headers, result.headers
    assert 0 < int(result.headers["X-Rate-Limit"]) <= K.INT32_MAX
    expires_after = result.headers.get("X-Expires-After")
    assert isinstance(expires_after, str), result.headers
    assert expires_after, result.headers
    # No validate() on the login body only: it is an object, the spec says string (DEV-23); the body is
    # asserted against the spec in test_login_body_is_a_string (known_issue DEV-23).


@allure.id("USR-11")
@pytest.mark.regression
@pytest.mark.writes
@allure.story("loginUser")
@allure.title("Log in with valid credentials")
@known_issue("DEV-23")
def test_login_body_is_a_string(api: PetstoreClient, user_factory: UserFactory) -> None:
    user = user_factory()
    assert user.username is not None

    result = expect_status(api.user.login_user(user.username, user.password), 200)  # precondition (MAJ-2)

    result.validate()


@allure.id("USR-11")
@pytest.mark.regression
@pytest.mark.writes
@allure.story("loginUser")
@allure.title("Log in with valid credentials")
@known_issue("DEV-23")
def test_login_expires_after_is_date_time(api: PetstoreClient, user_factory: UserFactory) -> None:
    user = user_factory()
    assert user.username is not None

    result = expect_status(api.user.login_user(user.username, user.password), 200)  # precondition (MAJ-2)

    # No validate() on the login body: asserted in test_login_body_is_a_string (DEV-23).
    assert is_rfc3339_date_time(result.headers.get("X-Expires-After")), result.headers


@allure.id("USR-12")
@pytest.mark.negative
@pytest.mark.writes
@allure.story("loginUser")
@allure.title("Log in with a wrong password, an unknown user, or missing parameters")
@known_issue("DEV-22")
def test_login_wrong_password(api: PetstoreClient, user_factory: UserFactory) -> None:
    user = user_factory()
    assert user.username is not None

    result = api.user.login_user(user.username, "qa-wrong-" + secrets.token_hex(4))

    assert result.status == 400, result
    result.validate()


@allure.id("USR-12")
@pytest.mark.negative
@allure.story("loginUser")
@allure.title("Log in with a wrong password, an unknown user, or missing parameters")
@pytest.mark.parametrize(
    ("make_username", "password"),
    [
        pytest.param(new_username, "qa-wrong", id="unknown-user", marks=known_issue("DEV-22").marks),
        pytest.param(new_username, None, id="no-password", marks=known_issue("DEV-22").marks),
        pytest.param(lambda: None, None, id="no-params", marks=known_issue("DEV-22").marks),
    ],
)
def test_login_rejected_without_valid_user(
    api: PetstoreClient, make_username: Callable[[], str | None], password: str | None
) -> None:
    result = api.user.login_user(make_username(), password)  # None omits the parameter

    assert result.status == 400, result
    result.validate()


@allure.id("USR-13")
@pytest.mark.regression
@pytest.mark.writes
@allure.story("logoutUser")
@allure.title("Log out after login")
@deviation_link("DEV-08")
@deviation_link("DEV-23")
def test_logout_after_login(api: PetstoreClient, user_factory: UserFactory) -> None:
    user = user_factory()
    assert user.username is not None
    login = api.user.login_user(user.username, user.password)
    assert login.status == 200, login
    assert "X-Rate-Limit" in login.headers, login.headers
    # No validate() on the login body only: it is an object, the spec says string (DEV-23); the body is
    # asserted against the spec in test_login_body_is_a_string (known_issue DEV-23).

    result = api.user.logout_user()

    assert result.status == 200, result
    result.validate()


@allure.id("USR-13")
@pytest.mark.regression
@allure.story("logoutUser")
@allure.title("Log out after login")
@deviation_link("DEV-08")
def test_logout_without_login(api: PetstoreClient) -> None:
    result = api.user.logout_user()

    assert result.status == 200, result
    result.validate()
