"""Pydantic models for the Petstore definitions, generated from ``openapi/swagger.json``.

The classes live in ``_generated.py``, which ``make models`` writes; never edit it by hand. Fields use
snake_case names with the spec's camelCase names as aliases, and either form is accepted on input::

    Pet(name="doggie", photo_urls=["u1"])
    Pet.model_validate({"name": "doggie", "photoUrls": ["u1"]})

Serialise a request body with ``model.model_dump(mode="json", by_alias=True, exclude_none=True)``.
"""

from petstore.models._generated import (
    ApiResponse,
    Category,
    Order,
    OrderStatus,
    Pet,
    PetStatus,
    Tag,
    User,
)

__all__ = [
    "ApiResponse",
    "Category",
    "Order",
    "OrderStatus",
    "Pet",
    "PetStatus",
    "Tag",
    "User",
]
