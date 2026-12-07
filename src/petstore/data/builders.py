"""Builders for **unsent** models with valid, unique data. Nothing here calls the API.

Every builder accepts keyword overrides by field name (``photo_urls``) or spec name (``photoUrls``); an
override wins over the default, ``None`` clears an optional field, and an unknown name raises ``TypeError``
(the models ignore unknown keys, so a typo would otherwise pass silently). Overrides are validated by the
model, so invalid data (e.g. ``status="bogus"``) must be sent as a plain mapping instead::

    pet = build_pet(status=PetStatus.sold, tags=[new_tag(), new_tag("extra")])
    order = build_order(pet.id, quantity=3)
    user = build_user(first_name="Ann")
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from typing import Any

from faker import Faker
from pydantic import BaseModel

from petstore.data.ids import new_id, new_username, run_id
from petstore.models import Category, Order, OrderStatus, Pet, PetStatus, Tag, User

_faker = Faker()
"""Unseeded: names, emails and phones only. IDs and usernames come from :mod:`petstore.data.ids`."""


def build_pet(**overrides: Any) -> Pet:
    """A Pet with a random ID, a ``qa_<RUN_ID>_`` name, one photo URL, a category, one unique tag and
    ``status=available``."""
    defaults: dict[str, Any] = {
        "id": new_id(),
        "category": Category(id=new_id(), name=_faker.word()),
        "name": f"qa_{run_id()}_{_faker.first_name().lower()}",
        "photo_urls": [_faker.image_url()],
        "tags": [new_tag()],
        "status": PetStatus.available,
    }
    return _build(Pet, defaults, overrides)


def new_tag(label: str | None = None) -> Tag:
    """A Tag with a random ID and a name unique to this run: ``qa_<RUN_ID>_<hex8>``, or
    ``qa_<RUN_ID>_<label>_<hex8>`` with ``label``."""
    infix = f"{label}_" if label else ""
    return Tag(id=new_id(), name=f"qa_{run_id()}_{infix}{secrets.token_hex(4)}")


def build_order(pet_id: int | None, **overrides: Any) -> Order:
    """An Order for ``pet_id`` with a random ID, quantity 1..5, a timezone-aware ``ship_date`` (now, UTC,
    millisecond precision, as the server stores it), ``status=placed`` and ``complete=False``."""
    now = datetime.now(UTC)
    defaults: dict[str, Any] = {
        "id": new_id(),
        "pet_id": pet_id,
        "quantity": 1 + secrets.randbelow(5),
        "ship_date": now.replace(microsecond=now.microsecond // 1000 * 1000),
        "status": OrderStatus.placed,
        "complete": False,
    }
    return _build(Order, defaults, overrides)


def build_user(**overrides: Any) -> User:
    """A User with a random ID, a ``qa_<RUN_ID>_<uuid8>`` username, Faker names, a reserved-domain email
    (``example.*``), a Faker phone, a random throwaway password and ``user_status=0``."""
    defaults: dict[str, Any] = {
        "id": new_id(),
        "username": new_username(),
        "first_name": _faker.first_name(),
        "last_name": _faker.last_name(),
        "email": _faker.safe_email(),
        "password": secrets.token_urlsafe(16),
        "phone": _faker.phone_number(),
        "user_status": 0,
    }
    return _build(User, defaults, overrides)


def _build[M: BaseModel](model: type[M], defaults: dict[str, Any], overrides: dict[str, Any]) -> M:
    by_alias = {info.alias: name for name, info in model.model_fields.items() if info.alias}
    data = dict(defaults)
    for key, value in overrides.items():
        name = by_alias.get(key, key)
        if name not in model.model_fields:
            raise TypeError(f"{model.__name__} has no field {key!r}")
        data[name] = value
    return model.model_validate(data)
