"""PET-24: pet lifecycle available -> pending -> sold -> delete.

Each findByStatus call sends one status, so DEV-20 does not apply; presence and per-item rules only (C7).
"""

import allure
import pytest

from petstore.client import PetstoreClient
from petstore.data import PetFactory
from petstore.models import Pet, PetStatus
from petstore.utils.known_issues import deviation_link

pytestmark = [allure.feature("Pet")]


def _find(api: PetstoreClient, status: PetStatus) -> list[Pet]:
    result = api.pet.find_pets_by_status(status.value)
    assert result.status == 200, result
    found = result.validate().parse()
    assert {item.status for item in found} <= {status}
    return found


@allure.id("PET-24")
@pytest.mark.regression
@pytest.mark.writes
@allure.story("updatePet")
@allure.title("Pet lifecycle available → pending → sold → delete")
@deviation_link("DEV-02")
@deviation_link("DEV-04")
def test_pet_lifecycle(api: PetstoreClient, pet_factory: PetFactory) -> None:
    pet = pet_factory(status=PetStatus.available)
    assert pet.id is not None

    with allure.step("available: listed under available"):
        assert pet in _find(api, PetStatus.available)

    previous = PetStatus.available
    for status in (PetStatus.pending, PetStatus.sold):
        with allure.step(f"{previous.value} -> {status.value}"):
            changed = pet.model_copy(update={"status": status})
            put = api.pet.update_pet(changed)
            assert put.status == 200, put
            assert put.validate().parse().status == status
            assert changed in _find(api, status)
            assert pet.id not in {item.id for item in _find(api, previous)}
            previous = status

    with allure.step("delete: gone from sold and from GET"):
        deleted = api.pet.delete_pet(pet.id)
        assert deleted.status == 200, deleted
        deleted.validate()
        assert pet.id not in {item.id for item in _find(api, PetStatus.sold)}
        gone = api.pet.get_pet_by_id(pet.id)
        assert gone.status == 404, gone
        gone.validate()
