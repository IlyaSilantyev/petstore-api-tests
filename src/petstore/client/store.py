"""``StoreApi``: the 4 ``/store`` operations."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from pydantic import TypeAdapter

from petstore.client.base import DEFAULT, JSON, ApiKey, ResourceApi, to_json_bytes
from petstore.client.result import Result
from petstore.models import ApiResponse, Order

OrderBody = Order | Mapping[str, Any] | str | bytes
"""An Order body: the model, a raw mapping (sent as JSON), or ``str``/``bytes`` sent as-is."""

_ORDER: Final = TypeAdapter(Order)
_INVENTORY: Final = TypeAdapter(dict[str, int])
_API_RESPONSE: Final = TypeAdapter(ApiResponse)


class StoreApi(ResourceApi):
    """Operations under ``/store``. Keyword arguments as in :class:`petstore.client.pet.PetApi`."""

    def get_inventory(self, *, accept: str = JSON, api_key: ApiKey = DEFAULT) -> Result[dict[str, int]]:
        """``GET /store/inventory`` (getInventory). Spec security: ``api_key``, sent by default (STO-11)."""
        return self._http.request(
            "GET",
            "/store/inventory",
            operation_id="getInventory",
            adapter=_INVENTORY,
            headers=self._headers(accept=accept, api_key=api_key, secured=True),
        )

    def place_order(
        self, body: OrderBody, *, accept: str = JSON, content_type: str = JSON, api_key: ApiKey = DEFAULT
    ) -> Result[Order]:
        """``POST /store/order`` (placeOrder)."""
        return self._http.request(
            "POST",
            "/store/order",
            operation_id="placeOrder",
            adapter=_ORDER,
            headers=self._headers(accept=accept, content_type=content_type, api_key=api_key),
            content=to_json_bytes(body),
        )

    def get_order_by_id(
        self, order_id: int | str, *, accept: str = JSON, api_key: ApiKey = DEFAULT
    ) -> Result[Order]:
        """``GET /store/order/{orderId}`` (getOrderById). No client-side 1..10 range check (DEV-13)."""
        return self._http.request(
            "GET",
            "/store/order/{orderId}",
            operation_id="getOrderById",
            adapter=_ORDER,
            path_params={"orderId": order_id},
            headers=self._headers(accept=accept, api_key=api_key),
        )

    def delete_order(
        self, order_id: int | str, *, accept: str = JSON, api_key: ApiKey = DEFAULT
    ) -> Result[ApiResponse]:
        """``DELETE /store/order/{orderId}`` (deleteOrder). The server answers 200 + ApiResponse (DEV-05)."""
        return self._http.request(
            "DELETE",
            "/store/order/{orderId}",
            operation_id="deleteOrder",
            adapter=_API_RESPONSE,
            path_params={"orderId": order_id},
            headers=self._headers(accept=accept, api_key=api_key),
        )
