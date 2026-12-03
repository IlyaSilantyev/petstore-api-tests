"""The Petstore API client. Tests never build URLs or call httpx directly.

Usage::

    with PetstoreClient(load_settings("local")) as api:
        created = api.pet.add_pet(Pet(name="doggie", photo_urls=[])).parse()
        result = api.pet.get_pet_by_id(created.id)
        assert result.status == 200
        assert result.parse() == created

Every call returns a lazily parsed :class:`Result`; ``parse()`` validates into the model, ``json()`` does not.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Self

import httpx

from petstore.client.base import DEFAULT, JSON, XML, ApiKey, BaseClient, ResponseCallback
from petstore.client.pet import PetApi
from petstore.client.result import Result
from petstore.client.store import StoreApi
from petstore.client.user import UserApi
from petstore.config import Settings
from petstore.utils.coverage_recorder import CallRecord


class PetstoreClient:
    """Facade over one :class:`BaseClient`: ``.pet``, ``.store`` and ``.user`` hold the 20 operations.

    ``max_retries`` defaults to ``settings.max_retries``; pass a value only to override it.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        max_retries: int | None = None,
        transport: httpx.BaseTransport | None = None,
        response_callbacks: Iterable[ResponseCallback] = (),
    ) -> None:
        self.http = BaseClient(
            settings, max_retries=max_retries, transport=transport, response_callbacks=response_callbacks
        )
        self.pet = PetApi(self.http)
        self.store = StoreApi(self.http)
        self.user = UserApi(self.http)

    @property
    def response_callbacks(self) -> list[ResponseCallback]:
        """Callbacks invoked with a ``CallRecord`` after each call (M2.4 coverage)."""
        return self.http.response_callbacks

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying HTTP connection pool."""
        self.http.close()


__all__ = [
    "DEFAULT",
    "JSON",
    "XML",
    "ApiKey",
    "BaseClient",
    "CallRecord",
    "PetApi",
    "PetstoreClient",
    "ResponseCallback",
    "Result",
    "StoreApi",
    "UserApi",
]
