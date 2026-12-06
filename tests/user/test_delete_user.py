"""Negative: DELETE /user/{username} (USR-10). Spec: ``docs/test-cases/user.md``.

Row ``delete-then-get`` is covered by ``tests/smoke/test_smoke_user.py`` (C14) and is not repeated here.
"""

from collections.abc import Callable

import allure
import pytest

from petstore.client import PetstoreClient
from petstore.data import UserFactory, new_username
from petstore.utils.known_issues import deviation_link


def _existing(user_factory: UserFactory) -> str:
    user = user_factory()  # registered for cleanup; a 404 at teardown counts as already gone
    assert user.username is not None
    return user.username


def _never_existed(user_factory: UserFactory) -> str:
    return new_username()


def _whitespace_only(user_factory: UserFactory) -> str:
    return " "  # the spec's 400 "Invalid username supplied" cannot be produced (DEV-26)


@allure.id("USR-10")
@pytest.mark.negative
@pytest.mark.writes
@allure.feature("User")
@allure.story("deleteUser")
@allure.title("Delete a user, then GET; delete twice; delete an unknown or whitespace-only username")
@pytest.mark.parametrize(
    ("target", "exists"),
    [
        pytest.param(_existing, True, id="twice", marks=deviation_link("DEV-07")),
        pytest.param(_never_existed, False, id="never-existed", marks=deviation_link("DEV-09")),
        pytest.param(_whitespace_only, False, id="whitespace-only", marks=deviation_link("DEV-26")),
    ],
)
def test_delete_user_twice_or_unknown(
    api: PetstoreClient, user_factory: UserFactory, target: Callable[[UserFactory], str], exists: bool
) -> None:
    username = target(user_factory)

    if exists:
        first = api.user.delete_user(username)
        assert first.status == 200, first
        first.validate()

    result = api.user.delete_user(username)

    assert result.status == 404, result
    result.validate()  # an empty body is accepted on a 4xx (C4)
