"""Run ID, IDs, usernames and builders (brief M2.3 section 1)."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest

from petstore.client.base import to_json_bytes
from petstore.data import (
    InvalidRunIdError,
    build_order,
    build_pet,
    build_user,
    new_id,
    new_tag,
    new_username,
    run_id,
)
from petstore.data.constants import K
from petstore.data.ids import RUN_ID_ENV, XDIST_UID_ENV
from petstore.models import OrderStatus, Pet, PetStatus, Tag
from petstore.utils.schema import validate_instance

pytestmark = pytest.mark.unit

MANY = 2000


@pytest.fixture(autouse=True)
def no_run_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(RUN_ID_ENV, raising=False)
    monkeypatch.delenv(XDIST_UID_ENV, raising=False)


def assert_schema_valid(definition: str, body: bytes) -> None:
    validate_instance(json.loads(body), f"#/definitions/{definition}")


# run_id


def test_run_id_is_8_hex_and_stable_within_a_process() -> None:
    assert re.fullmatch(r"[0-9a-f]{8}", run_id())
    assert run_id() == run_id()


def test_run_id_is_shared_by_xdist_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(XDIST_UID_ENV, "6c1d2e0f9a8b4c7d8e9f0a1b2c3d4e5f")
    first = run_id()
    assert re.fullmatch(r"[0-9a-f]{8}", first)
    assert run_id() == first  # every worker gets the same env value, hence the same run ID
    monkeypatch.setenv(XDIST_UID_ENV, "Any --testrunuid / VALUE")
    assert re.fullmatch(r"[0-9a-f]{8}", run_id())
    assert run_id() != first


def test_run_id_env_wins_and_is_lowercased(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(XDIST_UID_ENV, "abc")
    monkeypatch.setenv(RUN_ID_ENV, " GH-12345-1 ")
    assert run_id() == "gh-12345-1"


@pytest.mark.parametrize("value", ["has space", "a_b", "-lead", "x" * 33, "ü"])
def test_unsafe_run_id_env_is_rejected(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv(RUN_ID_ENV, value)
    with pytest.raises(InvalidRunIdError, match="RUN_ID"):
        run_id()


# new_id and new_username


def test_new_id_is_a_positive_int64_and_unique() -> None:
    ids = [new_id() for _ in range(MANY)]
    assert len(set(ids)) == MANY
    assert all(1 <= value <= K.INT64_MAX for value in ids)
    assert max(ids).bit_length() > 56  # spread over the whole range, not small sequential values


def test_new_id_bounds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("secrets.randbelow", lambda n: 0)
    assert new_id() == 1
    monkeypatch.setattr("secrets.randbelow", lambda n: n - 1)
    assert new_id() == 2**63 - 1


def test_new_username_format_and_uniqueness(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(RUN_ID_ENV, "ci42")
    names = [new_username() for _ in range(MANY)]
    assert len(set(names)) == MANY
    assert all(re.fullmatch(r"qa_ci42_[0-9a-f]{8}", name) for name in names)


def test_new_tag_name_is_unique_to_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(RUN_ID_ENV, "ci42")
    tags = [new_tag() for _ in range(MANY)]
    assert len({tag.name for tag in tags}) == MANY
    assert all(re.fullmatch(r"qa_ci42_[0-9a-f]{8}", tag.name or "") for tag in tags)
    assert all(tag.id is not None and 1 <= tag.id <= K.INT64_MAX for tag in tags)
    assert re.fullmatch(r"qa_ci42_tag_[0-9a-f]{8}", new_tag("tag").name or "")


# Builders


def test_build_pet_defaults_are_valid_unique_and_unsent() -> None:
    pets = [build_pet() for _ in range(200)]
    assert len({pet.id for pet in pets}) == 200
    assert len({pet.tags[0].name for pet in pets if pet.tags}) == 200
    pet = pets[0]
    assert pet.name.startswith(f"qa_{run_id()}_")
    assert pet.photo_urls
    assert pet.status is PetStatus.available
    assert_schema_valid("Pet", to_json_bytes(pet))


def test_build_order_defaults() -> None:
    order = build_order(42)
    assert order.pet_id == 42
    assert order.ship_date is not None
    assert order.ship_date.tzinfo is not None
    assert order.ship_date.microsecond % 1000 == 0
    assert order.status is OrderStatus.placed
    assert order.quantity is not None
    assert 1 <= order.quantity <= 5
    assert_schema_valid("Order", to_json_bytes(order))


def test_build_user_defaults() -> None:
    users = [build_user() for _ in range(200)]
    assert len({user.username for user in users}) == 200
    assert len({user.password for user in users}) == 200
    user = users[0]
    assert re.fullmatch(rf"qa_{run_id()}_[0-9a-f]{{8}}", user.username or "")
    assert (user.email or "").split("@")[1].startswith("example.")
    assert user.first_name
    assert user.phone
    assert_schema_valid("User", to_json_bytes(user))


@pytest.mark.parametrize(
    ("overrides", "field", "expected"),
    [
        ({"name": "rex"}, "name", "rex"),
        ({"status": "sold"}, "status", PetStatus.sold),
        ({"photo_urls": ["a"]}, "photo_urls", ["a"]),
        ({"photoUrls": ["b"]}, "photo_urls", ["b"]),  # spec name also works
        ({"tags": None}, "tags", None),
        ({"tags": [Tag(id=1, name="t")]}, "tags", [Tag(id=1, name="t")]),
        ({"id": None}, "id", None),
    ],
)
def test_pet_overrides_win(overrides: dict[str, Any], field: str, expected: Any) -> None:
    assert getattr(build_pet(**overrides), field) == expected


def test_order_and_user_overrides_win() -> None:
    assert build_order(1, quantity=9, shipDate=None).quantity == 9
    assert build_order(1, ship_date=None).ship_date is None
    user = build_user(username="fixed", user_status=3, firstName="Ann")
    assert (user.username, user.user_status, user.first_name) == ("fixed", 3, "Ann")


def test_unknown_override_is_rejected() -> None:
    with pytest.raises(TypeError, match="Pet has no field 'colour'"):
        build_pet(colour="red")


def test_invalid_override_is_rejected_by_the_model() -> None:
    with pytest.raises(ValueError, match="status"):
        build_pet(status="bogus")


def test_cleared_optional_fields_are_not_serialised() -> None:
    assert b'"tags"' not in to_json_bytes(build_pet(tags=None))
    assert isinstance(build_pet(), Pet)
