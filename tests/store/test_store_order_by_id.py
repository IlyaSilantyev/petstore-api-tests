"""Store: GET and DELETE /store/order/{orderId} (STO-07, STO-08, STO-10). STO-09 is smoke only."""

import allure
import pytest

from petstore.client import PetstoreClient
from petstore.data import OrderFactory, new_id
from petstore.utils.known_issues import deviation_link, known_issue

pytestmark = [allure.feature("Store")]


@allure.id("STO-07")
@allure.story("getOrderById")
@allure.title("GET orders at the valid ID boundaries 1 and 10, and an order the test created")
@pytest.mark.regression
@pytest.mark.local_only
@pytest.mark.parametrize("order_id", [1, 10], ids=["min-1", "max-10"])
def test_get_seed_order_at_boundary(api: PetstoreClient, order_id: int) -> None:
    # Orders 1 and 10 are the local image's seed orders; tests never create them (rule 5, P-04).
    result = api.store.get_order_by_id(order_id)

    seed_hint = (
        f"seed order {order_id} is missing or changed: `make contract` (fuzzing) may have overwritten the "
        "container's seed data; run contract last or restart the container (make down && make up)"
    )
    assert result.status == 200, f"{result}: {seed_hint}"
    assert result.validate().parse().id == order_id, seed_hint


@allure.id("STO-07")
@allure.story("getOrderById")
@allure.title("GET orders at the valid ID boundaries 1 and 10, and an order the test created")
@pytest.mark.regression
@pytest.mark.writes
@deviation_link("DEV-13")
def test_get_own_order(api: PetstoreClient, order_factory: OrderFactory) -> None:
    order = order_factory()  # random 64-bit id, outside the documented 1..10 (DEV-13)
    assert order.id is not None

    result = api.store.get_order_by_id(order.id)

    assert result.status == 200, result
    assert result.validate().parse() == order


@allure.id("STO-08")
@allure.story("getOrderById")
@allure.title("GET /store/order/{orderId} with IDs 0, 11, -1 and non-numeric")
@pytest.mark.negative
@pytest.mark.parametrize(
    ("order_id", "expected_status"),
    [
        pytest.param(0, 400, marks=known_issue("DEV-13").marks),
        pytest.param(-1, 400, marks=known_issue("DEV-13").marks),
        # No order 11 exists: tests use random IDs. DEV-13 test impact: 11 -> 404.
        pytest.param(11, 404, marks=deviation_link("DEV-13")),
        pytest.param("abc", 400, marks=known_issue("DEV-14").marks),
    ],
    ids=["zero", "minus-one", "eleven", "non-numeric"],
)
def test_get_order_outside_range(api: PetstoreClient, order_id: int | str, expected_status: int) -> None:
    result = api.store.get_order_by_id(order_id)

    assert result.status == expected_status, result
    result.validate()
    if isinstance(order_id, str):
        assert "Exception" not in result.text, result.text  # DEV-14 (C11)


@allure.id("STO-10")
@allure.story("deleteOrder")
@allure.title("Delete an order twice; delete with a non-numeric ID")
@pytest.mark.negative
@pytest.mark.writes
@pytest.mark.parametrize(
    "row",
    [
        pytest.param("twice", marks=deviation_link("DEV-05")),
        pytest.param("never-existed"),
        pytest.param("non-numeric", marks=known_issue("DEV-14").marks),
    ],
    ids=["twice", "never-existed", "non-numeric"],
)
def test_delete_order_error_paths(api: PetstoreClient, order_factory: OrderFactory, row: str) -> None:
    if row == "twice":
        order = order_factory()  # registered for cleanup; a 404 at teardown counts as already gone
        assert order.id is not None
        first = api.store.delete_order(order.id)
        assert first.status == 200, first  # DEV-05: 200 + ApiResponse
        first.validate()
        second = api.store.delete_order(order.id)
        assert second.status == 404, second
        second.validate()
    elif row == "never-existed":
        result = api.store.delete_order(new_id())
        assert result.status == 404, result
        result.validate()
    else:
        result = api.store.delete_order("abc")
        assert result.status == 400, result
        result.validate()
        assert "Exception" not in result.text, result.text  # DEV-14 (C11)
