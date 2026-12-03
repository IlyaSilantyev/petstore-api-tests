"""Unit tests for the generated pydantic models in ``petstore.models`` (brief M2.1).

Response bodies come from the recorded M1.4 evidence in ``docs/evidence/M1.4/``, so no SUT is needed.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from petstore.models import ApiResponse, Category, Order, OrderStatus, Pet, PetStatus, Tag, User

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs" / "evidence" / "M1.4"
GENERATED = ROOT / "src" / "petstore" / "models" / "_generated.py"
SCRIPT = ROOT / "scripts" / "generate_models.py"

pytestmark = pytest.mark.unit


def evidence_bodies(filename: str) -> list[Any]:
    """Return every JSON body (a line starting with ``{`` or ``[``) recorded in an evidence file."""
    bodies: list[Any] = []
    for line in (EVIDENCE / filename).read_text(encoding="utf-8").splitlines():
        if line.startswith(("{", "[")):
            bodies.append(json.loads(line))
    return bodies


def first_body(filename: str, *required_keys: str) -> dict[str, Any]:
    """Return the first object body in ``filename`` that has all ``required_keys``."""
    for body in evidence_bodies(filename):
        if isinstance(body, dict) and all(key in body for key in required_keys):
            return body
    raise LookupError(f"no body with keys {required_keys} in {filename}")


def wire(model: BaseModel) -> dict[str, Any]:
    """Serialise ``model`` the way request bodies are sent."""
    return model.model_dump(mode="json", by_alias=True, exclude_none=True)


# 1. Drift guard


def test_generated_models_match_the_spec(tmp_path: Path) -> None:
    output = tmp_path / "_generated.py"
    subprocess.run([sys.executable, str(SCRIPT), "--output", str(output)], check=True, cwd=ROOT)
    assert output.read_bytes() == GENERATED.read_bytes(), (
        "src/petstore/models/_generated.py is out of date or was edited by hand; run `make models`"
    )


# 2. Real response bodies parse and round-trip


def _pets_from_find_by_status() -> list[dict[str, Any]]:
    pets: list[dict[str, Any]] = []
    for body in evidence_bodies("PET-11-multistatus-local.txt"):
        if isinstance(body, list):
            pets.extend(body)
    return pets


@pytest.mark.parametrize(
    ("model", "body"),
    [
        pytest.param(Pet, first_body("Q2-local.txt", "id", "name", "photoUrls", "status"), id="Pet-minimal"),
        *[
            pytest.param(Pet, pet, id=f"Pet-findByStatus-{index}")
            for index, pet in enumerate(_pets_from_find_by_status())
        ],
        pytest.param(User, first_body("Q2-user-local.txt", "username", "userStatus"), id="User"),
        pytest.param(ApiResponse, first_body("Q6-local.txt", "code", "type", "message"), id="ApiResponse"),
        pytest.param(Category, {"id": 2, "name": "Cats"}, id="Category"),
        pytest.param(Tag, {"id": 1, "name": "tag3"}, id="Tag"),
    ],
)
def test_response_body_round_trips(model: type[BaseModel], body: dict[str, Any]) -> None:
    assert wire(model.model_validate(body)) == body


def test_pet_with_category_and_tags_parses_nested_models() -> None:
    pet = Pet.model_validate(next(p for p in _pets_from_find_by_status() if "category" in p and p["tags"]))
    assert isinstance(pet.category, Category)
    assert pet.tags
    assert all(isinstance(tag, Tag) for tag in pet.tags)  # DEV-10: the xml sibling of $ref changes nothing
    assert isinstance(pet.status, PetStatus)


def test_order_body_round_trips_with_equal_ship_date() -> None:
    body = first_body("Q6-local.txt", "id", "petId", "shipDate", "status")
    order = Order.model_validate(body)
    dumped = wire(order)

    assert dumped.keys() == body.keys()
    assert {k: v for k, v in dumped.items() if k != "shipDate"} == {
        k: v for k, v in body.items() if k != "shipDate"
    }
    # pydantic writes the same instant as "...28.135000Z"; the server sent "...28.135+00:00".
    assert datetime.fromisoformat(dumped["shipDate"]) == datetime.fromisoformat(body["shipDate"])
    assert order.status is OrderStatus.placed


def test_snake_case_names_and_wire_aliases_both_populate() -> None:
    by_name = Pet(name="doggie", photo_urls=["u1"], status=PetStatus.available)
    by_alias = Pet.model_validate({"name": "doggie", "photoUrls": ["u1"], "status": "available"})
    assert by_name == by_alias
    assert wire(by_name) == {"name": "doggie", "photoUrls": ["u1"], "status": "available"}


# 3. Required fields and enums


@pytest.mark.parametrize("missing", ["name", "photoUrls"])
def test_pet_without_required_field_raises(missing: str) -> None:
    body: dict[str, Any] = {"name": "doggie", "photoUrls": ["u1"]}
    del body[missing]
    with pytest.raises(ValidationError, match=missing):
        Pet.model_validate(body)


@pytest.mark.parametrize(
    ("model", "body"),
    [
        pytest.param(Pet, {"name": "doggie", "photoUrls": [], "status": "adopted"}, id="Pet"),
        pytest.param(Order, {"status": "shipped"}, id="Order"),
    ],
)
def test_unknown_status_raises(model: type[BaseModel], body: dict[str, Any]) -> None:
    with pytest.raises(ValidationError, match="status"):
        model.model_validate(body)


def test_enums_serialise_as_plain_strings() -> None:
    assert json.dumps({"status": PetStatus.sold}) == '{"status": "sold"}'
    assert wire(Order(status=OrderStatus.approved)) == {"status": "approved"}


# 4. Order.shipDate formats


@pytest.mark.parametrize(
    "ship_date",
    [
        "2026-12-02T15:58:28.135+00:00",  # what the local server returns (docs/evidence/M1.4/Q6-local.txt)
        "2026-12-02T15:58:28.135Z",  # what M1.4 sent
        "2026-12-02T15:58:28.135+0000",  # offset without a colon
    ],
)
def test_ship_date_parses_server_formats(ship_date: str) -> None:
    order = Order.model_validate({"shipDate": ship_date})
    assert order.ship_date == datetime(2026, 12, 2, 15, 58, 28, 135000, tzinfo=UTC)


def test_ship_date_without_offset_raises() -> None:
    with pytest.raises(ValidationError, match="timezone"):
        Order.model_validate({"shipDate": "2026-12-02T15:58:28.135"})


# 5. int64 boundary


def test_int64_max_id_round_trips() -> None:
    pet = Pet(id=2**63 - 1, name="doggie", photo_urls=[])
    assert pet.id == 2**63 - 1
    assert Pet.model_validate_json(pet.model_dump_json(by_alias=True)).id == 2**63 - 1
    assert wire(pet)["id"] == 9223372036854775807
