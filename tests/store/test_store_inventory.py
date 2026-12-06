"""Store: GET /store/inventory (STO-02, STO-11, STO-12). STO-01 is smoke only (tests/smoke)."""

import os

import allure
import pytest

from petstore.client import XML, PetstoreClient
from petstore.config import Settings
from petstore.data import PetFactory
from petstore.models import PetStatus
from petstore.utils.known_issues import deviation_link, known_issue
from petstore.utils.schema import validate_instance

pytestmark = [allure.feature("Store"), allure.story("getInventory")]


@allure.id("STO-02")
@allure.title("Inventory sold count rises after a pet is set to sold (local only)")
@pytest.mark.regression
@pytest.mark.writes
@pytest.mark.local_only
@deviation_link("DEV-02")
def test_inventory_sold_count_rises(api: PetstoreClient, pet_factory: PetFactory, settings: Settings) -> None:
    # The only exact count on a shared collection (C7): valid on local (local_only) with one worker (DEV-27).
    assert settings.name == "local", settings.name
    if os.environ.get("PYTEST_XDIST_WORKER_COUNT", "1") != "1":
        pytest.skip("STO-02 needs WORKERS=1 (DEV-27, exact counts)")
    pet = pet_factory()  # status available, created before the first inventory read

    before_result = api.store.get_inventory()
    assert before_result.status == 200, before_result
    before = before_result.validate().parse()

    updated = api.pet.update_pet(pet.model_copy(update={"status": PetStatus.sold}))
    assert updated.status == 200, updated
    updated.validate()

    after_result = api.store.get_inventory()
    assert after_result.status == 200, after_result
    after = after_result.validate().parse()

    assert after.get("sold", 0) == before.get("sold", 0) + 1, (before, after)
    assert after.get("available", 0) == before.get("available", 0) - 1, (before, after)


@allure.id("STO-11")
@allure.title("GET /store/inventory with the api_key header absent, valid, invalid")
@pytest.mark.negative
@pytest.mark.parametrize(
    "key_row",
    [
        pytest.param("absent", marks=known_issue("DEV-11").marks),
        pytest.param("invalid", marks=known_issue("DEV-11").marks),
        pytest.param("valid"),
    ],
    ids=["absent", "invalid", "valid"],
)
def test_inventory_api_key(api: PetstoreClient, settings: Settings, key_row: str) -> None:
    api_key = {"absent": None, "invalid": "wrong-key", "valid": settings.api_key}[key_row]

    result = api.store.get_inventory(api_key=api_key)

    if key_row == "valid":
        assert result.status == 200, result
        result.validate()
        return
    assert result.status in (401, 403), result
    # 401/403 are neither documented nor overridden: manual error-body rule (C5), not validate().
    if result.text:
        validate_instance(result.json(), "#/definitions/ApiResponse")


@allure.id("STO-12")
@allure.title("GET /store/inventory with Accept: application/xml returns 406")
@pytest.mark.negative
def test_inventory_accept_xml_is_not_acceptable(api: PetstoreClient) -> None:
    result = api.store.get_inventory(accept=XML)

    assert result.status == 406, result
    # Override row (DEV-09): an XML ApiResponse or an empty body; no type/message values asserted (C4).
    result.validate()
