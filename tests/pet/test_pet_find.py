"""GET /pet/findByStatus and /pet/findByTags: PET-10 (rows beyond smoke), PET-11, PET-12, PET-26.

Shared collections (C7): assert our own pets' presence and per-item rules, never counts.
"""

import allure
import pytest

from petstore.client import PetstoreClient
from petstore.data import PetFactory
from petstore.models import PetStatus
from petstore.utils.known_issues import known_issue
from petstore.utils.preconditions import expect_status

pytestmark = [allure.feature("Pet")]


@allure.id("PET-10")
@pytest.mark.regression
@pytest.mark.writes
@allure.story("findPetsByStatus")
@allure.title("findByStatus for each status")
# Row `available` is the smoke test test_find_pets_by_status[available] (C14).
@pytest.mark.parametrize("status", [PetStatus.pending, PetStatus.sold], ids=["pending", "sold"])
def test_find_pets_by_status(api: PetstoreClient, pet_factory: PetFactory, status: PetStatus) -> None:
    pet = pet_factory(status=status)

    result = api.pet.find_pets_by_status(status.value)

    assert result.status == 200, result
    found = result.validate().parse()
    assert {item.status for item in found} <= {status}
    assert pet in found


@allure.id("PET-11")
@pytest.mark.regression
@pytest.mark.writes
@allure.story("findPetsByStatus")
@allure.title("findByStatus with several statuses in one call")
@known_issue("DEV-20")
@pytest.mark.parametrize(
    "statuses",
    [
        [PetStatus.available, PetStatus.pending],
        [PetStatus.available, PetStatus.sold],
        [PetStatus.pending, PetStatus.sold],
        [PetStatus.sold, PetStatus.pending],
        [PetStatus.available, PetStatus.pending, PetStatus.sold],
    ],
    ids=["available+pending", "available+sold", "pending+sold", "sold+pending", "all-three"],
)
def test_find_pets_by_several_statuses(
    api: PetstoreClient, pet_factory: PetFactory, statuses: list[PetStatus]
) -> None:
    pets = [pet_factory(status=status) for status in statuses]

    result = api.pet.find_pets_by_status([status.value for status in statuses])

    # Precondition (MAJ-2): a 200 with a valid body; the deviation is in its content (DEV-20).
    found = expect_status(result, 200, validate=True).parse()
    assert {item.status for item in found} <= set(statuses)
    for pet in pets:
        assert pet in found, f"pet {pet.id} ({pet.status}) missing from the union"


@allure.id("PET-12")
@pytest.mark.negative
@allure.story("findPetsByStatus")
@allure.title("findByStatus with an invalid, empty or missing status")
@known_issue("DEV-19")
@pytest.mark.parametrize("kind", ["bogus", "empty", "missing"])
def test_find_pets_by_invalid_status(api: PetstoreClient, run_id: str, kind: str) -> None:
    status = {"bogus": f"qa_{run_id}_bogus", "empty": "", "missing": None}[kind]

    result = api.pet.find_pets_by_status(status)

    assert result.status == 400, result
    result.validate()


@allure.id("PET-26")
@pytest.mark.negative
@allure.story("findPetsByTags")
@allure.title("findByTags with no `tags` parameter or an empty value")
@known_issue("DEV-21")
@pytest.mark.parametrize("tags", [None, ""], ids=["missing", "empty"])
def test_find_pets_by_tags_without_tags(api: PetstoreClient, tags: str | None) -> None:
    result = api.pet.find_pets_by_tags(tags)

    assert result.status == 400, result
    result.validate()
