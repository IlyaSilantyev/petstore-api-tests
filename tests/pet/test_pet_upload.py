"""POST /pet/{petId}/uploadImage (uploadFile): PET-22, PET-23."""

import allure
import pytest

from petstore.client import PetstoreClient
from petstore.data import CleanupRegistry, PetFactory, new_id
from petstore.data.constants import K
from petstore.utils.known_issues import known_issue
from petstore.utils.schema import validate_instance

pytestmark = [allure.feature("Pet")]

PNG = ("qa_pixel.png", K.PNG_1X1, "image/png")
JPG = ("qa_pixel.jpg", K.JPEG_1X1, "image/jpeg")


@allure.id("PET-22")
@pytest.mark.regression
@pytest.mark.writes
@allure.story("uploadFile")
@allure.title("Upload a PNG or JPG with additionalMetadata")
@pytest.mark.parametrize(
    ("file", "with_metadata"),
    [(PNG, True), (JPG, True), (PNG, False)],
    ids=["png-with-metadata", "jpg-with-metadata", "png-no-metadata"],
)
def test_upload_image(
    api: PetstoreClient,
    pet_factory: PetFactory,
    run_id: str,
    file: tuple[str, bytes, str],
    with_metadata: bool,
) -> None:
    pet = pet_factory()
    assert pet.id is not None

    result = api.pet.upload_file(
        pet.id, file=file, additional_metadata=f"qa_{run_id}_meta" if with_metadata else None
    )

    assert result.status == 200, result
    result.validate()  # the message text's format is not in the spec
    got = api.pet.get_pet_by_id(pet.id)
    assert got.status == 200, got
    assert got.validate().parse() == pet


@allure.id("PET-23")
@pytest.mark.negative
@pytest.mark.writes
@allure.story("uploadFile")
@allure.title("Upload with no file, an empty file, a text file, or to a pet that does not exist")
@known_issue("DEV-25")
@pytest.mark.parametrize(
    ("file", "with_metadata", "unknown_pet"),
    [
        (None, True, False),
        (("qa_empty.png", b"", "image/png"), False, False),
        (("qa.txt", b"hello\n", "text/plain"), False, False),
        (PNG, False, True),
    ],
    ids=["no-file", "empty-file", "text-file", "unknown-pet"],
)
def test_upload_invalid(
    api: PetstoreClient,
    pet_factory: PetFactory,
    cleanup: CleanupRegistry,
    run_id: str,
    file: tuple[str, bytes, str] | None,
    with_metadata: bool,
    unknown_pet: bool,
) -> None:
    if unknown_pet:
        pet_id = new_id()
        cleanup.register_pet(pet_id)
    else:
        pet = pet_factory()
        assert pet.id is not None
        pet_id = pet.id

    result = api.pet.upload_file(
        pet_id, file=file, additional_metadata=f"qa_{run_id}_meta" if with_metadata else None
    )

    assert 400 <= result.status <= 499, result
    # uploadFile documents only 200 and has no 4xx override: manual error-body rule (C5), not validate().
    if result.text:
        validate_instance(result.json(), "#/definitions/ApiResponse")
    if unknown_pet:
        got = api.pet.get_pet_by_id(pet_id)
        assert got.status == 404, got
        got.validate()
