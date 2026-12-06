"""POST /pet/{petId} (updatePetWithForm): PET-17, PET-18, PET-27."""

import secrets

import allure
import pytest

from petstore.client import PetstoreClient
from petstore.data import CleanupRegistry, PetFactory, new_id
from petstore.models import PetStatus
from petstore.utils.known_issues import deviation_link, known_issue

pytestmark = [allure.feature("Pet")]


@allure.id("PET-17")
@pytest.mark.regression
@pytest.mark.writes
@allure.story("updatePetWithForm")
@allure.title("Form update of name and status (state transitions)")
@deviation_link("DEV-03")
@pytest.mark.parametrize(
    ("start", "send_name", "new_status"),
    [
        (PetStatus.available, True, PetStatus.pending),
        (PetStatus.pending, True, PetStatus.sold),
        (PetStatus.sold, True, PetStatus.available),
        (PetStatus.available, True, None),
        (PetStatus.available, False, PetStatus.sold),
    ],
    ids=["available-to-pending", "pending-to-sold", "sold-to-available", "name-only", "status-only"],
)
def test_form_update(
    api: PetstoreClient,
    pet_factory: PetFactory,
    run_id: str,
    start: PetStatus,
    send_name: bool,
    new_status: PetStatus | None,
) -> None:
    pet = pet_factory(status=start)
    assert pet.id is not None
    new_name = f"qa_{run_id}_form_{secrets.token_hex(4)}" if send_name else None

    result = api.pet.update_pet_with_form(
        pet.id, name=new_name, status=new_status.value if new_status is not None else None
    )

    assert result.status == 200, result
    result.validate()
    got = api.pet.get_pet_by_id(pet.id)
    assert got.status == 200, got
    # Fields sent have the new values; every other field is unchanged.
    expected = pet.model_copy(
        update={"name": new_name or pet.name, "status": new_status if new_status is not None else pet.status}
    )
    assert got.validate().parse() == expected


@allure.id("PET-18")
@pytest.mark.negative
@pytest.mark.writes
@allure.story("updatePetWithForm")
@allure.title("Form update of a pet that does not exist")
@deviation_link("DEV-03")
def test_form_update_unknown_pet(api: PetstoreClient, cleanup: CleanupRegistry, run_id: str) -> None:
    pet_id = new_id()
    cleanup.register_pet(pet_id)  # defensive: a POST that wrongly creates must not leak

    result = api.pet.update_pet_with_form(pet_id, name=f"qa_{run_id}_ghost")

    assert result.status == 404, result
    result.validate()
    got = api.pet.get_pet_by_id(pet_id)
    assert got.status == 404, got
    got.validate()


@allure.id("PET-27")
@pytest.mark.negative
@pytest.mark.writes
@allure.story("updatePetWithForm")
@allure.title("Form update with an invalid status or a non-numeric petId")
@pytest.mark.parametrize(
    "row",
    [
        pytest.param("status-bogus", marks=known_issue("DEV-17").marks, id="status-bogus"),
        pytest.param("petid-non-numeric", marks=known_issue("DEV-14").marks, id="petid-non-numeric"),
    ],
)
def test_form_update_invalid(api: PetstoreClient, pet_factory: PetFactory, run_id: str, row: str) -> None:
    if row == "status-bogus":
        pet = pet_factory(status=None)  # a unique bogus status is stored today, never a valid one (DEV-17)
        assert pet.id is not None

        result = api.pet.update_pet_with_form(pet.id, status=f"qa_{run_id}_bogus")

        assert result.status == 405, result
        result.validate()
        got = api.pet.get_pet_by_id(pet.id)
        assert got.status == 200, got
        assert got.validate().parse() == pet
    else:
        # Spec: 405 is updatePetWithForm's only documented error (G3 P-11, Q-09).
        result = api.pet.update_pet_with_form("abc", name=f"qa_{run_id}_x")

        assert result.status == 405, result
        result.validate()
        assert "Exception" not in result.text
