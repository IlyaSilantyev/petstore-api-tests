"""POST /pet (addPet), invalid bodies: PET-04, PET-05."""

import secrets
from collections.abc import Callable
from typing import Any

import allure
import pytest

from petstore.client import JSON, PetstoreClient
from petstore.data import CleanupRegistry, build_pet, new_id
from petstore.data.constants import K
from petstore.utils.known_issues import deviation_link, known_issue

pytestmark = [allure.feature("Pet")]

Body = Callable[[int, str], dict[str, Any] | str]
"""``(pet_id, run_id) -> body``: a plain mapping or a raw string the models would refuse."""


@allure.id("PET-04")
@pytest.mark.negative
@pytest.mark.writes
@allure.story("addPet")
@allure.title("POST /pet with name or photoUrls missing")
@known_issue("DEV-17")
@pytest.mark.parametrize(
    "body",
    [
        lambda pet_id, run_id: {"id": pet_id, "photoUrls": ["https://example.com/qa/1.png"]},
        lambda pet_id, run_id: {"id": pet_id, "name": f"qa_{run_id}_nophoto"},
        lambda pet_id, run_id: {"id": pet_id},
    ],
    ids=["no-name", "no-photo-urls", "neither"],
)
def test_add_pet_without_required_fields(
    api: PetstoreClient, cleanup: CleanupRegistry, run_id: str, body: Body
) -> None:
    pet_id = new_id()
    cleanup.register_pet(pet_id)  # the server stores it anyway (DEV-17); no status is sent (C6)

    result = api.pet.add_pet(body(pet_id, run_id))

    assert result.status == 405, result
    result.validate()


def _valid_pet_json(pet_id: int, run_id: str) -> str:
    pet = build_pet(id=pet_id, status=None, name=f"qa_{run_id}_{secrets.token_hex(4)}")
    return pet.model_dump_json(by_alias=True, exclude_none=True)


@allure.id("PET-05")
@pytest.mark.negative
@pytest.mark.writes
@allure.story("addPet")
@allure.title("POST /pet with malformed JSON, wrong types, null values or the wrong Content-Type")
@pytest.mark.parametrize(
    ("body", "content_type", "expected"),
    [
        pytest.param(
            lambda pet_id, run_id: f'{{"id": {pet_id}, "name": "qa_{run_id}_bad",',
            JSON,
            (400, 405),
            marks=deviation_link("DEV-01"),
            id="malformed",
        ),
        pytest.param(
            lambda pet_id, run_id: {"id": "abc", "name": f"qa_{run_id}_bad", "photoUrls": ["u"]},
            JSON,
            (400, 405),
            marks=known_issue("DEV-16").marks,
            id="id-string",
        ),
        pytest.param(
            lambda pet_id, run_id: {
                "id": K.INT64_OVERFLOW_20,
                "name": f"qa_{run_id}_bad",
                "photoUrls": ["u"],
            },
            JSON,
            (400, 405),
            marks=known_issue("DEV-16").marks,
            id="id-overflow",
        ),
        pytest.param(
            # The evidence body exactly: two wrong types (Q-05).
            lambda pet_id, run_id: {"id": pet_id, "name": 123, "photoUrls": "notalist"},
            JSON,
            (400, 405),
            marks=known_issue("DEV-16").marks,
            id="name-int-photourls-string",
        ),
        pytest.param(
            lambda pet_id, run_id: {"id": None, "name": None, "photoUrls": None},
            JSON,
            (405,),
            marks=known_issue("DEV-17").marks,
            id="all-null",
        ),
        pytest.param(
            _valid_pet_json,
            "text/plain",
            (415,),
            marks=deviation_link("DEV-09"),
            id="text-plain",
        ),
    ],
)
def test_add_pet_with_invalid_body(
    api: PetstoreClient,
    cleanup: CleanupRegistry,
    run_id: str,
    body: Body,
    content_type: str,
    expected: tuple[int, ...],
) -> None:
    pet_id = new_id()
    cleanup.register_pet(pet_id)  # rows that send this id; a harmless 404 at teardown for the others (C9)

    result = api.pet.add_pet(body(pet_id, run_id), content_type=content_type)

    if result.status == 200:  # e.g. all-null: stored with a generated id (DEV-17); register before asserting
        cleanup.register_pet(result.json()["id"])
    assert result.status in expected, result
    result.validate()
