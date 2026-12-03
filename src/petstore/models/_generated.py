# Generated from openapi/swagger.json by `make models` (scripts/generate_models.py).
# Do not edit by hand: change the spec or the generator options and run `make models` again.

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class ApiResponse(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
    )
    code: int | None = None
    type: str | None = None
    message: str | None = None


class Category(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        json_schema_extra={"xml": {"name": "Category"}},
    )
    id: int | None = None
    name: str | None = None


class Order(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        json_schema_extra={"xml": {"name": "Order"}},
    )
    id: int | None = None
    pet_id: Annotated[int | None, Field(alias="petId")] = None
    quantity: int | None = None
    ship_date: Annotated[AwareDatetime | None, Field(alias="shipDate")] = None
    status: Annotated[OrderStatus | None, Field(description="Order Status")] = None
    complete: bool | None = None


class OrderStatus(StrEnum):
    placed = "placed"
    approved = "approved"
    delivered = "delivered"


class Pet(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        json_schema_extra={"xml": {"name": "Pet"}},
    )
    id: int | None = None
    category: Category | None = None
    name: Annotated[str, Field(examples=["doggie"])]
    photo_urls: Annotated[
        list[str],
        Field(alias="photoUrls", json_schema_extra={"xml": {"wrapped": True}}),
    ]
    tags: Annotated[list[Tag] | None, Field(json_schema_extra={"xml": {"wrapped": True}})] = None
    status: Annotated[PetStatus | None, Field(description="pet status in the store")] = None


class PetStatus(StrEnum):
    available = "available"
    pending = "pending"
    sold = "sold"


class Tag(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        json_schema_extra={"xml": {"name": "Tag"}},
    )
    id: int | None = None
    name: str | None = None


class User(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        json_schema_extra={"xml": {"name": "User"}},
    )
    id: int | None = None
    username: str | None = None
    first_name: Annotated[str | None, Field(alias="firstName")] = None
    last_name: Annotated[str | None, Field(alias="lastName")] = None
    email: str | None = None
    password: str | None = None
    phone: str | None = None
    user_status: Annotated[int | None, Field(alias="userStatus", description="User Status")] = None
