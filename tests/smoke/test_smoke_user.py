"""Smoke: /user. One happy path per catalogue ID; M3 adds the other variants of the same IDs.

Login and logout are not in smoke: DEV-23 makes them ``known_issue``.
"""

import allure
import pytest

from petstore.client import PetstoreClient
from petstore.data import CleanupRegistry, UserFactory, build_user
from petstore.utils.known_issues import deviation_link

pytestmark = [pytest.mark.smoke, allure.feature("User")]


@allure.id("USR-01")
@pytest.mark.writes
@allure.story("createUser")
@allure.title("Create a user with all fields, then get it")
@deviation_link("DEV-08")
def test_create_user_then_get(api: PetstoreClient, cleanup: CleanupRegistry) -> None:
    user = build_user()
    assert user.username is not None
    cleanup.register_user(user.username)

    created = api.user.create_user(user)
    assert created.status == 200, created
    created.validate()

    got = api.user.get_user_by_name(user.username)
    assert got.status == 200, got
    # The server returns the password as stored; compare the whole user, password included.
    assert got.validate().parse() == user


@allure.id("USR-10")
@pytest.mark.writes
@allure.story("deleteUser")
@allure.title("Delete a user, then get it")
@deviation_link("DEV-07")
def test_delete_user_then_get(api: PetstoreClient, user_factory: UserFactory) -> None:
    user = user_factory()  # registered for cleanup; a 404 at teardown counts as already gone
    assert user.username is not None

    deleted = api.user.delete_user(user.username)
    assert deleted.status == 200, deleted
    deleted.validate()

    gone = api.user.get_user_by_name(user.username)
    assert gone.status == 404, gone
    gone.validate()
