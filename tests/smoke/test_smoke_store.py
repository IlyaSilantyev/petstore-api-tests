"""Smoke: /store. One happy path per catalogue ID; M3 adds the other variants of the same IDs."""

import allure
import pytest

from petstore.client import PetstoreClient
from petstore.data import CleanupRegistry, OrderFactory, PetFactory, build_order
from petstore.models import OrderStatus
from petstore.utils.known_issues import deviation_link

pytestmark = [pytest.mark.smoke, allure.feature("Store")]


@allure.id("STO-01")
@allure.story("getInventory")
@allure.title("Get the store inventory")
def test_get_inventory(api: PetstoreClient) -> None:
    result = api.store.get_inventory()

    assert result.status == 200, result
    # The schema check covers the shape: an object whose values are int32.
    result.validate()


@allure.id("STO-03")
@pytest.mark.writes
@allure.story("placeOrder")
@allure.title("Place an order with status {status}")
@pytest.mark.parametrize("status", [OrderStatus.placed])
def test_place_order(
    api: PetstoreClient, pet_factory: PetFactory, cleanup: CleanupRegistry, status: OrderStatus
) -> None:
    pet = pet_factory()
    order = build_order(pet.id, status=status)
    assert order.id is not None
    cleanup.register_order(order.id)

    result = api.store.place_order(order)

    assert result.status == 200, result
    assert result.validate().parse() == order


@allure.id("STO-09")
@pytest.mark.writes
@allure.story("deleteOrder")
@allure.title("Delete an order, then get it")
@deviation_link("DEV-05")
# Reads back an order with a random 64-bit id: works only because orderId 1..10 is not enforced (DEV-13).
@deviation_link("DEV-13")
def test_delete_order_then_get(api: PetstoreClient, order_factory: OrderFactory) -> None:
    order = order_factory()  # registered for cleanup; a 404 at teardown counts as already gone
    assert order.id is not None

    deleted = api.store.delete_order(order.id)
    assert deleted.status == 200, deleted
    deleted.validate()

    gone = api.store.get_order_by_id(order.id)
    assert gone.status == 404, gone
    gone.validate()
