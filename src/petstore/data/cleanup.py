"""``CleanupRegistry``: deletes what a test created, in reverse order, even when the test failed (rule 5).

- ``register_pet(id)``, ``register_order(id)``, ``register_user(username)`` record a resource; registering
  the same one twice is a no-op.
- :meth:`CleanupRegistry.cleanup` deletes everything in reverse order of registration. 200 = deleted,
  404 = already gone; any other status or exception is collected (the remaining deletes still run).
- :meth:`CleanupRegistry.close` runs ``cleanup`` and reports failures **once**, as a :class:`CleanupWarning`
  and an Allure attachment. It never raises (unless warnings are turned into errors), so a cleanup failure
  cannot hide the test's own result.

The registry calls plain delete functions (``key -> status``), so unit tests pass fakes;
:meth:`CleanupRegistry.for_client` wires them to a :class:`~petstore.client.PetstoreClient`.
"""

from __future__ import annotations

import warnings
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Literal

from petstore.utils.attachments import attach_text, mask_text

if TYPE_CHECKING:
    from petstore.client import PetstoreClient

Kind = Literal["pet", "order", "user"]
Key = int | str
Deleter = Callable[[Key], int]
"""Deletes one resource and returns the HTTP status."""

GONE_STATUSES: Final = frozenset({200, 404})
"""200: deleted; 404: already gone (e.g. the test deleted it)."""


class CleanupWarning(UserWarning):
    """Some resources could not be deleted after a test."""


@dataclass(frozen=True, slots=True)
class CleanupFailure:
    """One resource that was not deleted: an unexpected status or an exception."""

    kind: Kind
    key: Key
    detail: str

    def __str__(self) -> str:
        return f"{self.kind} {self.key!r}: {self.detail}"


class CleanupRegistry:
    """Records created resources and deletes them in reverse order."""

    def __init__(self, deleters: Mapping[Kind, Deleter]) -> None:
        self._deleters = dict(deleters)
        self._resources: list[tuple[Kind, Key]] = []

    @classmethod
    def for_client(cls, api: PetstoreClient) -> CleanupRegistry:
        """A registry that deletes through ``api`` (``delete_pet``, ``delete_order``, ``delete_user``)."""
        return cls(
            {
                "pet": lambda key: api.pet.delete_pet(key).status,
                "order": lambda key: api.store.delete_order(key).status,
                "user": lambda key: api.user.delete_user(str(key)).status,
            }
        )

    @property
    def resources(self) -> list[tuple[Kind, Key]]:
        """The registered (kind, key) pairs, in registration order."""
        return list(self._resources)

    def register(self, kind: Kind, key: Key) -> None:
        """Record a resource to delete at teardown (once)."""
        if kind not in self._deleters:
            raise ValueError(f"no deleter for {kind!r}")
        if (kind, key) not in self._resources:
            self._resources.append((kind, key))

    def register_pet(self, pet_id: int | str) -> None:
        """Delete pet ``pet_id`` at teardown."""
        self.register("pet", pet_id)

    def register_order(self, order_id: int | str) -> None:
        """Delete order ``order_id`` at teardown."""
        self.register("order", order_id)

    def register_user(self, username: str) -> None:
        """Delete user ``username`` at teardown."""
        self.register("user", username)

    def cleanup(self) -> list[CleanupFailure]:
        """Delete every registered resource, newest first; return the failures. The registry is emptied."""
        failures: list[CleanupFailure] = []
        while self._resources:
            kind, key = self._resources.pop()
            try:
                status = self._deleters[kind](key)
            except Exception as error:
                failures.append(CleanupFailure(kind, key, f"{type(error).__name__}: {mask_text(str(error))}"))
                continue
            if status not in GONE_STATUSES:
                failures.append(CleanupFailure(kind, key, f"DELETE returned {status}"))
        return failures

    def close(self) -> list[CleanupFailure]:
        """Run :meth:`cleanup` and report failures once (warning + Allure attachment). Never raises."""
        failures = self.cleanup()
        if failures:
            report = "\n".join(str(failure) for failure in failures)
            attach_text(report, f"cleanup: {len(failures)} resource(s) not deleted")
            warnings.warn(
                CleanupWarning(f"cleanup left {len(failures)} resource(s):\n{report}"), stacklevel=2
            )
        return failures
