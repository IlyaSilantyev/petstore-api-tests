"""GET /pet/{petId} (getPetById): PET-14 (rows beyond smoke), PET-15, PET-16."""

from typing import Any

import allure
import pytest

from petstore.client import JSON, XML, PetstoreClient
from petstore.data import PetFactory, new_id
from petstore.data.constants import K
from petstore.utils.known_issues import deviation_link, known_issue

pytestmark = [allure.feature("Pet")]


@allure.id("PET-14")
@pytest.mark.regression
@pytest.mark.writes
@allure.story("getPetById")
@allure.title("GET an existing pet")
@pytest.mark.parametrize(
    ("overrides", "accept"),
    [
        # Row `full-json` is the smoke test test_get_existing_pet (C14).
        ({"category": None, "tags": None, "status": None}, JSON),
        ({}, XML),
    ],
    ids=["minimal-json", "full-xml"],
)
def test_get_existing_pet(
    api: PetstoreClient, pet_factory: PetFactory, overrides: dict[str, Any], accept: str
) -> None:
    pet = pet_factory(**overrides)  # the server's representation (tags == [] for minimal-json)
    assert pet.id is not None

    result = api.pet.get_pet_by_id(pet.id, accept=accept)

    assert result.status == 200, result
    assert result.headers["content-type"].startswith(accept)
    assert result.validate().parse() == pet


@allure.id("PET-15")
@pytest.mark.negative
@allure.story("getPetById")
@allure.title("GET a pet that does not exist")
@deviation_link("DEV-09")
@pytest.mark.parametrize("accept", [JSON, XML], ids=["json", "xml"])
def test_get_unknown_pet(api: PetstoreClient, accept: str) -> None:
    result = api.pet.get_pet_by_id(new_id(), accept=accept)

    assert result.status == 404, result
    result.validate()
    assert result.headers["content-type"].startswith(accept)
    assert result.text, "the 404 has an error body (catalogue); its values are not in the spec (DEV-09)"


@allure.id("PET-16")
@pytest.mark.negative
@allure.story("getPetById")
@allure.title("GET /pet/{petId} with boundary and invalid IDs")
@pytest.mark.parametrize(
    ("pet_id", "expected"),
    [
        pytest.param(0, 404, id="zero"),
        pytest.param(-1, 404, id="minus-one"),
        pytest.param(K.INT64_MAX, 404, id="int64-max"),
        pytest.param("abc", 400, marks=known_issue("DEV-14").marks, id="non-numeric"),
        pytest.param(K.INT64_OVERFLOW_20, 400, marks=known_issue("DEV-14").marks, id="overflow-20-digits"),
        pytest.param(K.INT64_MAX_PLUS_1, 400, marks=known_issue("DEV-14").marks, id="int64-max-plus-1"),
    ],
)
def test_get_pet_with_boundary_ids(api: PetstoreClient, pet_id: int | str, expected: int) -> None:
    result = api.pet.get_pet_by_id(pet_id)

    assert result.status == expected, result
    result.validate()
    if expected == 400:  # DEV-14 rows (C11)
        assert "Exception" not in result.text
