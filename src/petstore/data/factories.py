"""``ResourceFactory``: build, create through the API, validate, register for cleanup, return the model.

The ``pet_factory``, ``order_factory`` and ``user_factory`` fixtures are its bound methods::

    pet = pet_factory(status=PetStatus.sold)      # -> Pet (the server's response)
    order = order_factory(pet_id=pet.id)          # -> Order; without pet_id a pet is created first
    user = user_factory(first_name="Ann")         # -> User (the model sent; createUser answers ApiResponse)

A resource is registered for cleanup **before** the create call when its key is known, so it is deleted even
if the call fails after the server stored it (a POST read timeout is not retried).

**Failures are precondition errors, not assertions** (G2 F5). A create that does not answer 200 raises
:class:`CreateFailed`; a response that fails the schema check, or a read-after-write poll that times out,
raises :class:`PreconditionFailed` with the ``SchemaViolation`` / ``PollTimeoutError`` as its cause. None of
them is an ``AssertionError``, so inside a ``known_issue`` test (``xfail(raises=AssertionError)``) a broken
precondition fails the test instead of counting as the expected deviation. On a ``read_only`` environment
(``public``, decision C8) every factory raises :class:`ReadOnlyEnvironmentError` before any call.

**Coverage** (decision C6): each factory call runs inside ``setup_phase()`` (the coverage recorder's, wired
by the ``resources`` fixture), so its calls are tagged ``setup`` and left out of every coverage metric.

**Read-after-write on ``public``** (G2 pre-review): the public site is load-balanced and a resource may not be
readable right after its create, so when ``settings.name == "public"`` each create is followed by
``poll_until`` a GET answers 200 (timeout :data:`PUBLIC_POLL_TIMEOUT_S`). Locally nothing is polled.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from typing import Any, Final

from petstore.client import PetstoreClient, Result
from petstore.data.builders import build_order, build_pet, build_user
from petstore.data.cleanup import CleanupRegistry
from petstore.models import Order, Pet, User
from petstore.utils.attachments import mask_body
from petstore.utils.polling import Clock, PollTimeoutError, Wait, default_wait, poll_until
from petstore.utils.schema import SchemaViolation, UndocumentedResponse

PetFactory = Callable[..., Pet]
"""``pet_factory(**overrides) -> Pet``."""
OrderFactory = Callable[..., Order]
"""``order_factory(pet_id=None, **overrides) -> Order``."""
UserFactory = Callable[..., User]
"""``user_factory(**overrides) -> User``."""

POLLING_ENVS: Final = frozenset({"public"})
"""Environments where a create is followed by polling until a GET returns the resource."""
PUBLIC_POLL_TIMEOUT_S: Final = 10.0


SetupPhase = Callable[[], AbstractContextManager[object]]
"""Returns a context manager entered around each factory call (the coverage recorder's ``setup_phase``)."""


class PreconditionFailed(Exception):
    """A factory could not provide its resource. Deliberately not an ``AssertionError`` (G2 F5): the test
    errors or fails instead of a ``known_issue`` xfail swallowing it."""


class CreateFailed(PreconditionFailed):
    """A factory's create call did not answer 200."""


class ReadOnlyEnvironmentError(PreconditionFailed):
    """A factory was asked to write on an environment with ``read_only: true`` (``public``, decision C8)."""


class ResourceFactory:
    """Creates resources through ``api`` and registers each one with ``cleanup``."""

    def __init__(
        self,
        api: PetstoreClient,
        cleanup: CleanupRegistry,
        *,
        poll_after_create: bool | None = None,
        poll_timeout: float = PUBLIC_POLL_TIMEOUT_S,
        wait: Wait = default_wait,
        clock: Clock = time.monotonic,
        setup_phase: SetupPhase = nullcontext,
    ) -> None:
        """``poll_after_create`` defaults to ``api``'s environment being in :data:`POLLING_ENVS` (``public``);
        ``wait`` and ``clock`` go to ``poll_until`` (unit tests pass a fake clock); ``setup_phase`` wraps
        every factory call (the ``resources`` fixture passes the coverage recorder's)."""
        self.api = api
        self.cleanup = cleanup
        if poll_after_create is None:
            poll_after_create = api.settings.name in POLLING_ENVS
        self.poll_after_create = poll_after_create
        self._poll_timeout = poll_timeout
        self._wait = wait
        self._clock = clock
        self._setup_phase = setup_phase

    def pet(self, **overrides: Any) -> Pet:
        """Build a Pet (:func:`~petstore.data.builders.build_pet` overrides), POST it, return the response."""
        self._refuse_read_only("pet")
        pet = build_pet(**overrides)
        with self._setup_phase():
            if pet.id is not None:
                self.cleanup.register_pet(pet.id)
            created = _expect_200(self.api.pet.add_pet(pet)).parse()
            if created.id is not None:
                pet_id = created.id
                self.cleanup.register_pet(pet_id)
                self._await_readable(f"pet {pet_id}", lambda: self.api.pet.get_pet_by_id(pet_id))
        return created

    def order(self, pet_id: int | None = None, **overrides: Any) -> Order:
        """Build an Order for ``pet_id`` (a new pet when ``None``), POST it, return the response."""
        self._refuse_read_only("order")
        with self._setup_phase():
            if pet_id is None:
                pet_id = self.pet().id
            order = build_order(pet_id, **overrides)
            if order.id is not None:
                self.cleanup.register_order(order.id)
            created = _expect_200(self.api.store.place_order(order)).parse()
            if created.id is not None:
                order_id = created.id
                self.cleanup.register_order(order_id)
                self._await_readable(f"order {order_id}", lambda: self.api.store.get_order_by_id(order_id))
        return created

    def user(self, **overrides: Any) -> User:
        """Build a User, POST it, return the model sent (the server answers an ``ApiResponse``)."""
        self._refuse_read_only("user")
        user = build_user(**overrides)
        if user.username is None:
            raise ValueError("user_factory needs a username to clean up; send a raw mapping instead")
        username = user.username
        with self._setup_phase():
            self.cleanup.register_user(username)
            _expect_200(self.api.user.create_user(user))
            self._await_readable(f"user {username}", lambda: self.api.user.get_user_by_name(username))
        return user

    def _refuse_read_only(self, kind: str) -> None:
        settings = self.api.settings
        if settings.read_only:
            raise ReadOnlyEnvironmentError(
                f"{kind}_factory: environment {settings.name!r} is read_only; mark the test `writes` "
                "so it is skipped there (decision C8)"
            )

    def _await_readable(self, what: str, get: Callable[[], Result[Any]]) -> None:
        """On a polling environment, wait until ``get()`` answers 200 and validate that response."""
        if not self.poll_after_create:
            return
        try:
            found = poll_until(
                lambda: result if (result := get()).status == 200 else None,
                timeout=self._poll_timeout,
                description=f"{what} readable after create",
                wait=self._wait,
                clock=self._clock,
            )
        except PollTimeoutError as error:
            raise PreconditionFailed(f"factory precondition: {error}") from error
        _validated(found)


def _expect_200[T](result: Result[T]) -> Result[T]:
    if result.status != 200:
        body = mask_body(result.raw.content, result.headers.get("content-type"))
        raise CreateFailed(f"{result!r}: expected 200 from the factory create call, body: {body}")
    return _validated(result)


def _validated[T](result: Result[T]) -> Result[T]:
    """``result.validate()``, with a schema failure turned into :class:`PreconditionFailed` (F5)."""
    try:
        return result.validate()
    except (SchemaViolation, UndocumentedResponse) as error:
        raise PreconditionFailed(f"factory precondition: {error}") from error
