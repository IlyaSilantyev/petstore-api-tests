"""Smoke: /pet. One happy path per catalogue ID; M3 adds the other variants of the same IDs."""

import secrets

import allure
import pytest

from petstore.client import PetstoreClient
from petstore.data import CleanupRegistry, PetFactory, build_pet, new_id
from petstore.models import PetStatus, Tag
from petstore.utils.known_issues import deviation_link

pytestmark = [pytest.mark.smoke, allure.feature("Pet")]


@allure.id("PET-01")
@pytest.mark.writes
@allure.story("addPet")
@allure.title("Create a pet with only the required fields (name, photoUrls)")
@deviation_link("DEV-01")
def test_create_pet_with_required_fields(api: PetstoreClient, cleanup: CleanupRegistry) -> None:
    pet = build_pet(category=None, tags=None, status=None)
    assert pet.id is not None
    cleanup.register_pet(pet.id)

    result = api.pet.add_pet(pet)

    assert result.status == 200, result
    created = result.validate().parse()
    assert (created.id, created.name, created.photo_urls) == (pet.id, pet.name, pet.photo_urls)


@allure.id("PET-14")
@pytest.mark.writes
@allure.story("getPetById")
@allure.title("Get an existing pet by ID")
def test_get_existing_pet(api: PetstoreClient, pet_factory: PetFactory) -> None:
    pet = pet_factory()
    assert pet.id is not None

    result = api.pet.get_pet_by_id(pet.id)

    assert result.status == 200, result
    assert result.validate().parse() == pet


@allure.id("PET-10")
@pytest.mark.writes
@allure.story("findPetsByStatus")
@allure.title("Find pets by status {status}")
@pytest.mark.parametrize("status", [PetStatus.available])
def test_find_pets_by_status(api: PetstoreClient, pet_factory: PetFactory, status: PetStatus) -> None:
    pet = pet_factory(status=status)

    result = api.pet.find_pets_by_status(status.value)

    assert result.status == 200, result
    found = result.validate().parse()
    # Shared data: assert on every item's status and on our pet, never on counts.
    assert {item.status for item in found} <= {status}
    assert pet in found


@allure.id("PET-13")
@pytest.mark.writes
@allure.story("findPetsByTags")
@allure.title("Find pets by a tag unique to this test")
def test_find_pets_by_tag(api: PetstoreClient, pet_factory: PetFactory, run_id: str) -> None:
    tag = Tag(id=new_id(), name=f"qa_{run_id}_tag_{secrets.token_hex(4)}")
    pet = pet_factory(tags=[tag])

    result = api.pet.find_pets_by_tags(tag.name)

    assert result.status == 200, result
    found = result.validate().parse()
    assert pet in found


@allure.id("PET-19")
@pytest.mark.writes
@allure.story("deletePet")
@allure.title("Delete a pet, then get it")
@deviation_link("DEV-04")
def test_delete_pet_then_get(api: PetstoreClient, pet_factory: PetFactory) -> None:
    pet = pet_factory()  # registered for cleanup; a 404 at teardown counts as already gone
    assert pet.id is not None

    deleted = api.pet.delete_pet(pet.id)
    assert deleted.status == 200, deleted
    deleted.validate()

    gone = api.pet.get_pet_by_id(pet.id)
    assert gone.status == 404, gone
    gone.validate()
