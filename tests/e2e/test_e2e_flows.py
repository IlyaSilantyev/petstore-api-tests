"""End-to-end flows across /user, /pet and /store (E2E-01, E2E-02).

Specs: ``docs/test-cases/e2e-nfr.md``. Each step is an assertion of the flow under test, so the steps call the
client directly and register every resource with ``cleanup`` before the call that creates it (C9); the
``cleanup`` fixture still deletes everything if a step fails (404 at teardown counts as already deleted).
Every findByStatus call sends one status, so DEV-20 does not apply; inventory and findByStatus are shared
collections: presence and per-item rules only, never counts (C7).
"""

import allure
import pytest

from petstore.client import PetstoreClient
from petstore.data import CleanupRegistry, PetFactory, build_order, build_pet, build_user
from petstore.models import OrderStatus, PetStatus
from petstore.utils.known_issues import deviation_link

pytestmark = [allure.feature("E2E")]


@allure.id("E2E-01")
@pytest.mark.e2e
@pytest.mark.writes
@allure.story("User, pet, order and inventory")
@allure.title("Create user → log in → create pet → place order → check inventory → clean up")
@deviation_link("DEV-01")
@deviation_link("DEV-04")
@deviation_link("DEV-05")
@deviation_link("DEV-07")
@deviation_link("DEV-08")
@deviation_link("DEV-13")
@deviation_link("DEV-23")
def test_user_pet_order_inventory_flow(api: PetstoreClient, cleanup: CleanupRegistry) -> None:
    with allure.step("1. Create user"):
        user = build_user()
        assert user.username is not None
        assert user.password is not None
        cleanup.register_user(user.username)
        created = api.user.create_user(user)
        assert created.status == 200, created
        created.validate()
        got_user = api.user.get_user_by_name(user.username)
        assert got_user.status == 200, got_user
        assert got_user.validate().parse() == user

    with allure.step("2. Log in"):
        login = api.user.login_user(user.username, user.password)
        assert login.status == 200, login
        assert "X-Rate-Limit" in login.headers, login.headers
        assert int(login.headers["X-Rate-Limit"]) > 0, login.headers
        expires_after = login.headers.get("X-Expires-After")
        assert isinstance(expires_after, str), login.headers
        assert expires_after, login.headers
        # No validate() on the login body only: it is an object, the spec says string (DEV-23); the body is
        # asserted against the spec in tests/user test_login_body_is_a_string (known_issue DEV-23).

    with allure.step("3. Create pet"):
        pet = build_pet(status=PetStatus.available)
        assert pet.id is not None
        cleanup.register_pet(pet.id)
        added = api.pet.add_pet(pet)
        assert added.status == 200, added
        assert added.validate().parse() == pet

    with allure.step("4. Place order"):
        order = build_order(pet.id, status=OrderStatus.placed)
        assert order.id is not None
        cleanup.register_order(order.id)
        placed = api.store.place_order(order)
        assert placed.status == 200, placed
        assert placed.validate().parse() == order
        # Random 64-bit order id, outside the documented 1..10 (DEV-13, link).
        fetched = api.store.get_order_by_id(order.id)
        assert fetched.status == 200, fetched
        assert fetched.validate().parse() == order

    with allure.step("5. Check inventory"):
        inventory = api.store.get_inventory()
        assert inventory.status == 200, inventory
        counts = inventory.validate().parse()
        # Presence rule, not a count (C7): our pet is available. The spec does not say the order changes the
        # pet's status, so nothing is asserted about that.
        assert counts.get("available", 0) >= 1, counts

    with allure.step("6a. Clean up: delete order"):
        deleted_order = api.store.delete_order(order.id)
        assert deleted_order.status == 200, deleted_order
        deleted_order.validate()
        gone_order = api.store.get_order_by_id(order.id)
        assert gone_order.status == 404, gone_order
        gone_order.validate()

    with allure.step("6b. Clean up: delete pet"):
        deleted_pet = api.pet.delete_pet(pet.id)
        assert deleted_pet.status == 200, deleted_pet
        deleted_pet.validate()
        gone_pet = api.pet.get_pet_by_id(pet.id)
        assert gone_pet.status == 404, gone_pet
        gone_pet.validate()

    with allure.step("6c. Clean up: log out"):
        logout = api.user.logout_user()
        assert logout.status == 200, logout
        logout.validate()

    with allure.step("6d. Clean up: delete user"):
        deleted_user = api.user.delete_user(user.username)
        assert deleted_user.status == 200, deleted_user
        deleted_user.validate()
        gone_user = api.user.get_user_by_name(user.username)
        assert gone_user.status == 404, gone_user
        gone_user.validate()


@allure.id("E2E-02")
@pytest.mark.e2e
@pytest.mark.writes
@allure.story("Pet sold out across resources")
@allure.title("Pet sold out: order placed → pet set to sold → findByStatus=sold includes the pet")
@deviation_link("DEV-02")
# Reads back an order with a random 64-bit id: works only because orderId 1..10 is not enforced (DEV-13).
@deviation_link("DEV-13")
def test_pet_sold_out_flow(api: PetstoreClient, pet_factory: PetFactory, cleanup: CleanupRegistry) -> None:
    with allure.step("1. Given an available pet"):
        pet = pet_factory(status=PetStatus.available)
        assert pet.id is not None

    with allure.step("2. Place an order for the pet"):
        order = build_order(pet.id, status=OrderStatus.placed)
        assert order.id is not None
        cleanup.register_order(order.id)
        placed = api.store.place_order(order)
        assert placed.status == 200, placed
        assert placed.validate().parse() == order

    with allure.step("3. Set the pet to sold"):
        sold = pet.model_copy(update={"status": PetStatus.sold})
        updated = api.pet.update_pet(sold)
        assert updated.status == 200, updated
        assert updated.validate().parse() == sold

    with allure.step("4. findByStatus=sold includes the pet"):
        sold_result = api.pet.find_pets_by_status(PetStatus.sold.value)
        assert sold_result.status == 200, sold_result
        found_sold = sold_result.validate().parse()
        assert {item.status for item in found_sold} <= {PetStatus.sold}
        assert sold in found_sold

    with allure.step("5. findByStatus=available excludes the pet"):
        available_result = api.pet.find_pets_by_status(PetStatus.available.value)
        assert available_result.status == 200, available_result
        found_available = available_result.validate().parse()
        assert pet.id not in {item.id for item in found_available}

    with allure.step("6. The order is unaffected"):
        fetched = api.store.get_order_by_id(order.id)
        assert fetched.status == 200, fetched
        assert fetched.validate().parse() == order
