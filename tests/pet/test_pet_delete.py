"""DELETE /pet/{petId} (deletePet): PET-19 (rows beyond smoke), PET-20, PET-21, PET-28."""

import allure
import pytest

from petstore.client import PetstoreClient
from petstore.config import Settings
from petstore.data import PetFactory, new_id
from petstore.data.constants import K
from petstore.models import PetStatus
from petstore.utils.known_issues import deviation_link, known_issue
from petstore.utils.schema import validate_instance

pytestmark = [allure.feature("Pet")]


@allure.id("PET-19")
@pytest.mark.regression
@pytest.mark.writes
@allure.story("deletePet")
@allure.title("Delete a pet, then GET it")
@deviation_link("DEV-04")
# Row `get-404` is the smoke test test_delete_pet_then_get (C14).
@pytest.mark.parametrize("row", ["gone-from-collections"])
def test_deleted_pet_gone_from_collections(api: PetstoreClient, pet_factory: PetFactory, row: str) -> None:
    pet = pet_factory(status=PetStatus.available)  # registered; a 404 at teardown counts as already gone
    assert pet.id is not None
    assert pet.tags
    tag = pet.tags[0].name
    assert tag is not None
    listed = api.pet.find_pets_by_status(PetStatus.available.value)
    assert listed.status == 200, listed
    assert pet.id in {item.id for item in listed.validate().parse()}
    tagged = api.pet.find_pets_by_tags(tag)
    assert tagged.status == 200, tagged
    assert pet.id in {item.id for item in tagged.validate().parse()}

    deleted = api.pet.delete_pet(pet.id)
    assert deleted.status == 200, deleted
    deleted.validate()

    by_status = api.pet.find_pets_by_status(PetStatus.available.value)
    assert by_status.status == 200, by_status
    assert pet.id not in {item.id for item in by_status.validate().parse()}
    by_tags = api.pet.find_pets_by_tags(tag)
    assert by_tags.status == 200, by_tags
    assert pet.id not in {item.id for item in by_tags.validate().parse()}


@allure.id("PET-20")
@pytest.mark.negative
@pytest.mark.writes
@allure.story("deletePet")
@allure.title("Delete twice; delete an ID that does not exist")
@deviation_link("DEV-09")
@pytest.mark.parametrize("row", ["twice", "never-existed"])
def test_delete_missing_pet(api: PetstoreClient, pet_factory: PetFactory, row: str) -> None:
    if row == "twice":
        pet = pet_factory()
        assert pet.id is not None
        pet_id = pet.id
        first = api.pet.delete_pet(pet_id)
        assert first.status == 200, first
        first.validate()
    else:
        pet_id = new_id()

    result = api.pet.delete_pet(pet_id)

    # The 404 body is empty today; C4 accepts an empty body or an ApiResponse.
    assert result.status == 404, result
    result.validate()


@allure.id("PET-21")
@pytest.mark.negative
@pytest.mark.writes
@allure.story("deletePet")
@allure.title("DELETE /pet/{petId} with the api_key header absent, valid, invalid")
@pytest.mark.parametrize(
    "row",
    [
        pytest.param("absent", marks=known_issue("DEV-11").marks, id="absent"),
        pytest.param("invalid", marks=known_issue("DEV-11").marks, id="invalid"),
        pytest.param("valid", marks=deviation_link("DEV-04"), id="valid"),
    ],
)
def test_delete_pet_api_key(
    api: PetstoreClient, pet_factory: PetFactory, settings: Settings, row: str
) -> None:
    # deletePet's spec security is petstore_auth (OAuth2); the table follows DEV-11's test impact (G3 Q-08).
    pet = pet_factory()
    assert pet.id is not None
    api_key = {"absent": None, "invalid": "wrong-key", "valid": settings.api_key}[row]

    result = api.pet.delete_pet(pet.id, api_key=api_key)

    if row == "valid":
        assert result.status == 200, result
        result.validate()
        gone = api.pet.get_pet_by_id(pet.id)
        assert gone.status == 404, gone
        gone.validate()
    else:
        assert result.status in (401, 403), result
        # 401/403 are neither documented nor overridden: manual error-body rule (C5), not validate().
        if result.text:
            validate_instance(result.json(), "#/definitions/ApiResponse")
        kept = api.pet.get_pet_by_id(pet.id)
        assert kept.status == 200, kept
        kept.validate()


@allure.id("PET-28")
@pytest.mark.negative
@pytest.mark.writes
@allure.story("deletePet")
@allure.title("DELETE /pet/{petId} with a non-numeric or int64-overflow ID")
@known_issue("DEV-14")
@pytest.mark.parametrize(
    "pet_id",
    ["abc", K.INT64_OVERFLOW_20, K.INT64_MAX_PLUS_1],
    ids=["non-numeric", "overflow-20-digits", "int64-max-plus-1"],
)
def test_delete_pet_with_invalid_id(api: PetstoreClient, pet_id: int | str) -> None:
    # Nothing can be deleted by these IDs, so there is no cleanup registration.
    result = api.pet.delete_pet(pet_id)

    assert result.status == 400, result
    result.validate()
    assert "Exception" not in result.text
