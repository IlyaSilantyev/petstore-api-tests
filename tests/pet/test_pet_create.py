"""POST /pet (addPet), valid bodies: PET-01 (rows beyond smoke), PET-02, PET-03, PET-06."""

import secrets
from typing import Any

import allure
import pytest

from petstore.client import JSON, XML, PetstoreClient
from petstore.data import CleanupRegistry, build_pet, new_id
from petstore.models import PetStatus, Tag
from petstore.utils.known_issues import deviation_link

pytestmark = [allure.feature("Pet")]


@allure.id("PET-01")
@pytest.mark.regression
@pytest.mark.writes
@allure.story("addPet")
@allure.title("Create a pet with only the required fields (name, photoUrls)")
@deviation_link("DEV-01")
@pytest.mark.parametrize(
    "overrides",
    [
        # Row `with-id` is the smoke test test_create_pet_with_required_fields (C14).
        {"id": None},
        {"photo_urls": []},
        {"photo_urls": [f"https://example.com/qa/{n}.png" for n in (1, 2, 3)]},
    ],
    ids=["no-id", "photo-urls-empty", "photo-urls-three"],
)
def test_create_pet_with_required_fields(
    api: PetstoreClient, cleanup: CleanupRegistry, run_id: str, overrides: dict[str, Any]
) -> None:
    pet = build_pet(category=None, tags=None, status=None, **overrides)
    assert pet.name.startswith(f"qa_{run_id}_")
    if pet.id is not None:
        cleanup.register_pet(pet.id)

    result = api.pet.add_pet(pet)

    if pet.id is None and result.status == 200:
        cleanup.register_pet(result.json()["id"])  # server-generated id, registered before any assertion (C9)
    assert result.status == 200, result
    created = result.validate().parse()
    if pet.id is None:
        assert isinstance(created.id, int)
        assert created.id > 0
    else:
        assert created.id == pet.id
    assert created.name == pet.name
    assert created.photo_urls == pet.photo_urls
    assert created.category is None
    assert created.status is None
    assert created.tags in (None, [])


@allure.id("PET-02")
@pytest.mark.regression
@pytest.mark.writes
@allure.story("addPet")
@allure.title("Create a pet with every field, then GET it (round trip)")
@deviation_link("DEV-01")
@pytest.mark.parametrize(
    ("status", "tag_count"),
    [(PetStatus.available, None), (PetStatus.pending, 3), (PetStatus.sold, None)],
    ids=["available-1-tag", "pending-3-tags", "sold-1-tag"],
)
def test_create_pet_with_every_field_round_trip(
    api: PetstoreClient, cleanup: CleanupRegistry, run_id: str, status: PetStatus, tag_count: int | None
) -> None:
    overrides: dict[str, Any] = {"status": status}
    if tag_count is not None:
        overrides["tags"] = [
            Tag(id=new_id(), name=f"qa_{run_id}_{secrets.token_hex(4)}") for _ in range(tag_count)
        ]
    pet = build_pet(**overrides)
    assert pet.id is not None
    cleanup.register_pet(pet.id)

    added = api.pet.add_pet(pet)
    assert added.status == 200, added
    assert added.validate().parse() == pet

    got = api.pet.get_pet_by_id(pet.id)
    assert got.status == 200, got
    assert got.validate().parse() == pet


@allure.id("PET-03")
@pytest.mark.regression
@pytest.mark.writes
@allure.story("addPet")
@allure.title("Create a pet with an XML body")
@deviation_link("DEV-01")
@deviation_link("DEV-10")
@pytest.mark.parametrize("accept", [XML, JSON], ids=["xml-in-xml-out", "xml-in-json-out"])
def test_create_pet_with_xml_body(api: PetstoreClient, cleanup: CleanupRegistry, accept: str) -> None:
    pet = build_pet()
    assert pet.id is not None
    cleanup.register_pet(pet.id)

    added = api.pet.add_pet(pet, content_type=XML, accept=accept)
    assert added.status == 200, added
    assert added.headers["content-type"].startswith(accept)
    # Parsed values only, never element names or order (DEV-10, C12).
    assert added.validate().parse() == pet

    got = api.pet.get_pet_by_id(pet.id, accept=accept)
    assert got.status == 200, got
    assert got.headers["content-type"].startswith(accept)
    assert got.validate().parse() == pet


@allure.id("PET-06")
@pytest.mark.regression
@pytest.mark.writes
@allure.story("addPet")
@allure.title("Robustness: Unicode, a 10,000-character name, injection strings")
@deviation_link("DEV-01")
@pytest.mark.parametrize(
    "suffix",
    ["Ünï💡日本語", None, "'; DROP TABLE pet;--", "<script>alert(1)</script>"],
    ids=["unicode", "long-10000", "sql-injection", "html-script"],
)
def test_create_pet_with_unusual_name(
    api: PetstoreClient, cleanup: CleanupRegistry, run_id: str, suffix: str | None
) -> None:
    prefix = f"qa_{run_id}_"
    name = prefix + suffix if suffix is not None else prefix.ljust(10_000, "x")
    if suffix is None:
        assert len(name) == 10_000
    pet = build_pet(name=name)
    assert pet.id is not None
    cleanup.register_pet(pet.id)

    added = api.pet.add_pet(pet)
    assert added.status == 200, added
    created = added.validate().parse()
    assert created.name == name

    got = api.pet.get_pet_by_id(pet.id)
    assert got.status == 200, got
    stored = got.validate().parse()
    assert stored.name == name
    assert stored == created
