"""Store: POST /store/order (STO-03, STO-04, STO-05, STO-06). Row `placed` of STO-03 is in tests/smoke."""

from datetime import datetime
from typing import Any

import allure
import pytest

from petstore.client import PetstoreClient
from petstore.data import CleanupRegistry, PetFactory, build_order, new_id
from petstore.data.constants import K
from petstore.models import OrderStatus
from petstore.utils.known_issues import deviation_link, known_issue

pytestmark = [allure.feature("Store"), allure.story("placeOrder")]


@allure.id("STO-03")
@allure.title("Place an order with each status")
@pytest.mark.regression
@pytest.mark.writes
@pytest.mark.parametrize(
    "status",
    [
        # Row `placed` is covered by tests/smoke (test_place_order[placed]); not re-implemented (C14).
        pytest.param(OrderStatus.approved, marks=deviation_link("DEV-13")),
        pytest.param(OrderStatus.delivered, marks=deviation_link("DEV-13")),
    ],
    ids=["approved", "delivered"],
)
def test_place_order_with_status(
    api: PetstoreClient, pet_factory: PetFactory, cleanup: CleanupRegistry, status: OrderStatus
) -> None:
    pet = pet_factory()
    order = build_order(pet.id, status=status)
    assert order.id is not None
    cleanup.register_order(order.id)

    placed = api.store.place_order(order)
    assert placed.status == 200, placed
    assert placed.validate().parse() == order

    # Random 64-bit order id, outside the documented 1..10 (DEV-13, link).
    fetched = api.store.get_order_by_id(order.id)
    assert fetched.status == 200, fetched
    assert fetched.validate().parse() == order


_SHIP_Z_MILLIS = "2026-12-02T10:00:00.000Z"
_SHIP_Z_SECONDS = "2026-12-02T10:00:00Z"
_SHIP_OFFSET = "2026-12-02T12:00:00.000+02:00"


@allure.id("STO-04")
@allure.title("shipDate formats x complete (pairwise)")
# Reads back an order with a random 64-bit id: works only because orderId 1..10 is not enforced (DEV-13).
@deviation_link("DEV-13")
@pytest.mark.regression
@pytest.mark.writes
@pytest.mark.parametrize(
    ("ship_date", "complete"),
    [
        (_SHIP_Z_MILLIS, False),
        (_SHIP_Z_MILLIS, True),
        (_SHIP_Z_SECONDS, False),
        (_SHIP_Z_SECONDS, True),
        (_SHIP_OFFSET, False),
        (_SHIP_OFFSET, True),
        (None, False),
        (None, True),
    ],
    ids=[
        "z-millis-false",
        "z-millis-true",
        "z-seconds-false",
        "z-seconds-true",
        "offset-false",
        "offset-true",
        "absent-false",
        "absent-true",
    ],
)
def test_place_order_ship_date_and_complete(
    api: PetstoreClient,
    pet_factory: PetFactory,
    cleanup: CleanupRegistry,
    ship_date: str | None,
    complete: bool,
) -> None:
    pet = pet_factory()
    order_id = new_id()
    cleanup.register_order(order_id)
    # A mapping, so the exact shipDate text is sent (key omitted for the `absent` rows).
    body: dict[str, Any] = {
        "id": order_id,
        "petId": pet.id,
        "quantity": 1,
        "status": "placed",
        "complete": complete,
    }
    if ship_date is not None:
        body["shipDate"] = ship_date
    expected = None if ship_date is None else datetime.fromisoformat(ship_date.replace("Z", "+00:00"))

    placed = api.store.place_order(body)
    fetched = api.store.get_order_by_id(order_id)

    for result in (placed, fetched):
        assert result.status == 200, result
        order = result.validate().parse()
        assert order.complete is complete, order
        # Compare instants: the server re-renders the offset (Z -> +00:00, +02:00 -> +00:00).
        assert order.ship_date == expected, order


@allure.id("STO-05")
@allure.title("Order quantity 0, negative, overflow")
@pytest.mark.regression
@pytest.mark.writes
@pytest.mark.parametrize("quantity", [K.INT32_MAX], ids=["int32-max"])
def test_place_order_quantity_valid_boundary(
    api: PetstoreClient, pet_factory: PetFactory, cleanup: CleanupRegistry, quantity: int
) -> None:
    pet = pet_factory()
    order_id = new_id()
    cleanup.register_order(order_id)

    result = api.store.place_order(
        {"id": order_id, "petId": pet.id, "quantity": quantity, "status": "placed", "complete": False}
    )

    assert result.status == 200, result
    assert result.validate().parse().quantity == quantity


@allure.id("STO-05")
@allure.title("Order quantity 0, negative, overflow")
@pytest.mark.negative
@pytest.mark.writes
@pytest.mark.parametrize(
    "quantity",
    [
        pytest.param(0, marks=known_issue("DEV-18").marks),
        pytest.param(-1, marks=known_issue("DEV-18").marks),
        pytest.param(K.INT32_MAX_PLUS_1, marks=known_issue("DEV-16").marks),
    ],
    ids=["zero", "minus-one", "int32-max-plus-1"],
)
def test_place_order_quantity_invalid(
    api: PetstoreClient, pet_factory: PetFactory, cleanup: CleanupRegistry, quantity: int
) -> None:
    pet = pet_factory()
    order_id = new_id()
    cleanup.register_order(order_id)  # before the call: DEV-18 stores invalid orders

    result = api.store.place_order(
        {"id": order_id, "petId": pet.id, "quantity": quantity, "status": "placed", "complete": False}
    )

    assert result.status == 400, result
    result.validate()


def _sto06_body(row: str, order_id: int, run_id: str) -> tuple[dict[str, Any] | str, str]:
    """The STO-06 body and Content-Type for ``row``; every body carries ``order_id``."""
    if row == "malformed":
        return f'{{"id": {order_id},', "application/json"
    if row == "only-id":
        return {"id": order_id}, "application/json"
    if row == "status-bogus":
        bogus = f"qa_{run_id}_bogus"
        return {"id": order_id, "petId": new_id(), "quantity": 1, "status": bogus}, "application/json"
    if row == "quantity-string":
        return {"id": order_id, "petId": new_id(), "quantity": "many"}, "application/json"
    if row == "text-plain":
        order = build_order(new_id(), id=order_id)
        return order.model_dump(mode="json", by_alias=True, exclude_none=True), "text/plain"
    raise AssertionError(f"unknown STO-06 row {row!r}")


@allure.id("STO-06")
@allure.title("Place an order with a malformed body, missing fields, wrong types or the wrong Content-Type")
@pytest.mark.negative
@pytest.mark.writes
@pytest.mark.parametrize(
    ("row", "expected_status"),
    [
        pytest.param("malformed", 400),
        pytest.param("only-id", 400, marks=known_issue("DEV-18").marks),
        pytest.param("status-bogus", 400, marks=known_issue("DEV-18").marks),
        pytest.param("quantity-string", 400, marks=known_issue("DEV-16").marks),
        pytest.param("text-plain", 415, marks=deviation_link("DEV-09")),
    ],
    ids=["malformed", "only-id", "status-bogus", "quantity-string", "text-plain"],
)
def test_place_order_invalid_body(
    api: PetstoreClient, cleanup: CleanupRegistry, run_id: str, row: str, expected_status: int
) -> None:
    order_id = new_id()
    cleanup.register_order(order_id)  # before the call: DEV-18 stores invalid orders (C9)
    body, content_type = _sto06_body(row, order_id, run_id)

    result = api.store.place_order(body, content_type=content_type)

    assert result.status == expected_status, result
    result.validate()
