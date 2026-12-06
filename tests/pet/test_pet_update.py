"""PUT /pet (updatePet): PET-07, PET-08, PET-09, PET-25."""

import secrets
from collections.abc import Callable
from typing import Any

import allure
import pytest

from petstore.client import JSON, XML, PetstoreClient
from petstore.data import CleanupRegistry, PetFactory, build_pet, new_id
from petstore.data.constants import K
from petstore.models import Category, Pet, PetStatus, Tag
from petstore.utils.known_issues import deviation_link, known_issue

pytestmark = [allure.feature("Pet")]


@allure.id("PET-07")
@pytest.mark.regression
@pytest.mark.writes
@allure.story("updatePet")
@allure.title("Full update of an existing pet (PUT /pet)")
@deviation_link("DEV-02")
@pytest.mark.parametrize("media_type", [JSON, XML], ids=["json", "xml"])
def test_full_update_round_trip(
    api: PetstoreClient, pet_factory: PetFactory, run_id: str, media_type: str
) -> None:
    pet = pet_factory()
    assert pet.id is not None
    # Explicit unique values for every field but id (Faker is reseeded per test).
    updated = pet.model_copy(
        update={
            "name": f"qa_{run_id}_renamed_{secrets.token_hex(4)}",
            "photo_urls": ["https://example.com/qa/updated.png"],
            "category": Category(id=new_id(), name="qa_updated"),
            "tags": [Tag(id=new_id(), name=f"qa_{run_id}_{secrets.token_hex(4)}")],
            "status": PetStatus.pending,
        }
    )

    put = api.pet.update_pet(updated, content_type=media_type, accept=media_type)
    assert put.status == 200, put
    assert put.validate().parse() == updated

    got = api.pet.get_pet_by_id(pet.id, accept=media_type)
    assert got.status == 200, got
    assert got.validate().parse() == updated


@allure.id("PET-08")
@pytest.mark.negative
@pytest.mark.writes
@allure.story("updatePet")
@allure.title("PUT /pet for a pet that does not exist")
@known_issue("DEV-15")
def test_update_unknown_pet(api: PetstoreClient, cleanup: CleanupRegistry) -> None:
    pet = build_pet()
    assert pet.id is not None
    cleanup.register_pet(pet.id)  # the call creates the pet today (DEV-15)

    result = api.pet.update_pet(pet)

    assert result.status == 404, result
    result.validate()
    got = api.pet.get_pet_by_id(pet.id)
    assert got.status == 404, got
    got.validate()


@allure.id("PET-09")
@pytest.mark.negative
@pytest.mark.writes
@allure.story("updatePet")
@allure.title("PUT /pet with an invalid ID (string, overflow)")
@known_issue("DEV-16")
@pytest.mark.parametrize(
    "pet_id",
    ["abc", K.INT64_OVERFLOW_20, K.INT64_MAX_PLUS_1],
    ids=["string", "overflow-20-digits", "int64-max-plus-1"],
)
def test_update_pet_with_invalid_id(api: PetstoreClient, run_id: str, pet_id: int | str) -> None:
    # No row can create a pet (the id cannot be parsed), so there is nothing to clean up.
    body = {"id": pet_id, "name": f"qa_{run_id}_badid", "photoUrls": ["u"]}

    result = api.pet.update_pet(body)

    assert result.status == 400, result
    result.validate()


PutBody = Callable[[Pet, str], Pet | dict[str, Any]]
"""``(existing pet, run_id) -> body``; no row sends a valid status."""


@allure.id("PET-25")
@pytest.mark.negative
@pytest.mark.writes
@allure.story("updatePet")
@allure.title(
    "PUT /pet on an existing pet with name or photoUrls missing, a wrong-typed field, "
    "or the wrong Content-Type"
)
@pytest.mark.parametrize(
    ("body", "content_type", "expected"),
    [
        pytest.param(
            lambda pet, run_id: {"id": pet.id, "photoUrls": pet.photo_urls},
            JSON,
            405,
            marks=known_issue("DEV-17").marks,
            id="no-name",
        ),
        pytest.param(
            lambda pet, run_id: {"id": pet.id, "name": pet.name},
            JSON,
            405,
            marks=known_issue("DEV-17").marks,
            id="no-photo-urls",
        ),
        pytest.param(
            lambda pet, run_id: {
                "id": pet.id,
                "name": pet.name,
                "photoUrls": pet.photo_urls,
                "status": f"qa_{run_id}_bogus",
            },
            JSON,
            405,
            marks=known_issue("DEV-17").marks,
            id="status-bogus",
        ),
        pytest.param(
            lambda pet, run_id: {"id": pet.id, "name": pet.name, "photoUrls": "notalist"},
            JSON,
            405,
            marks=known_issue("DEV-16").marks,
            id="photourls-string",
        ),
        pytest.param(
            lambda pet, run_id: pet,
            "text/plain",
            415,
            marks=deviation_link("DEV-09"),
            id="text-plain",
        ),
    ],
)
def test_update_pet_with_invalid_body(
    api: PetstoreClient,
    pet_factory: PetFactory,
    run_id: str,
    body: PutBody,
    content_type: str,
    expected: int,
) -> None:
    pet = pet_factory(status=None)  # no status: an invalid PUT leaves an invalid pet (DEV-17 rule)
    assert pet.id is not None

    result = api.pet.update_pet(body(pet, run_id), content_type=content_type)

    assert result.status == expected, result
    result.validate()
    got = api.pet.get_pet_by_id(pet.id)
    assert got.status == 200, got
    assert got.validate().parse() == pet
