"""``ResourceFactory``: build, create through the API, validate, register for cleanup, return the model.

The ``pet_factory``, ``order_factory`` and ``user_factory`` fixtures are its bound methods::

    pet = pet_factory(status=PetStatus.sold)      # -> Pet (the server's response)
    order = order_factory(pet_id=pet.id)          # -> Order; without pet_id a pet is created first
    user = user_factory(first_name="Ann")         # -> User (the model sent; createUser answers ApiResponse)

A resource is registered for cleanup **before** the create call when its key is known, so it is deleted even
if the call fails after the server stored it (a POST read timeout is not retried). A create that does not
answer 200 raises :class:`CreateFailed`; a body that does not match the schema raises ``SchemaViolation``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from petstore.client import PetstoreClient, Result
from petstore.data.builders import build_order, build_pet, build_user
from petstore.data.cleanup import CleanupRegistry
from petstore.models import Order, Pet, User
from petstore.utils.attachments import mask_body

PetFactory = Callable[..., Pet]
"""``pet_factory(**overrides) -> Pet``."""
OrderFactory = Callable[..., Order]
"""``order_factory(pet_id=None, **overrides) -> Order``."""
UserFactory = Callable[..., User]
"""``user_factory(**overrides) -> User``."""


class CreateFailed(AssertionError):
    """A factory's create call did not answer 200."""


class ResourceFactory:
    """Creates resources through ``api`` and registers each one with ``cleanup``."""

    def __init__(self, api: PetstoreClient, cleanup: CleanupRegistry) -> None:
        self.api = api
        self.cleanup = cleanup

    def pet(self, **overrides: Any) -> Pet:
        """Build a Pet (:func:`~petstore.data.builders.build_pet` overrides), POST it, return the response."""
        pet = build_pet(**overrides)
        if pet.id is not None:
            self.cleanup.register_pet(pet.id)
        created = _expect_200(self.api.pet.add_pet(pet)).parse()
        if created.id is not None:
            self.cleanup.register_pet(created.id)
        return created

    def order(self, pet_id: int | None = None, **overrides: Any) -> Order:
        """Build an Order for ``pet_id`` (a new pet when ``None``), POST it, return the response."""
        if pet_id is None:
            pet_id = self.pet().id
        order = build_order(pet_id, **overrides)
        if order.id is not None:
            self.cleanup.register_order(order.id)
        created = _expect_200(self.api.store.place_order(order)).parse()
        if created.id is not None:
            self.cleanup.register_order(created.id)
        return created

    def user(self, **overrides: Any) -> User:
        """Build a User, POST it, return the model sent (the server answers an ``ApiResponse``)."""
        user = build_user(**overrides)
        if user.username is None:
            raise ValueError("user_factory needs a username to clean up; send a raw mapping instead")
        self.cleanup.register_user(user.username)
        _expect_200(self.api.user.create_user(user))
        return user


def _expect_200[T](result: Result[T]) -> Result[T]:
    if result.status != 200:
        body = mask_body(result.raw.content, result.headers.get("content-type"))
        raise CreateFailed(f"{result!r}: expected 200 from the factory create call, body: {body}")
    return result.validate()
