"""``PetApi``: the 8 ``/pet`` operations."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Final

from pydantic import TypeAdapter

from petstore.client.base import DEFAULT, JSON, ApiKey, ResourceApi, multi, to_json_bytes
from petstore.client.result import Result
from petstore.models import ApiResponse, Pet
from petstore.utils.xml import is_xml, pet_to_xml

PetBody = Pet | Mapping[str, Any] | str | bytes
"""A Pet body: the model (sent as XML when ``content_type`` is XML, else JSON), a mapping (sent as JSON), or
``str``/``bytes`` sent as-is (malformed JSON, hand-written XML)."""

FileUpload = bytes | tuple[str, bytes, str]
"""``uploadFile`` content: raw bytes (sent as ``upload.bin``), or ``(filename, content, content_type)``."""

_PET: Final = TypeAdapter(Pet)
_PETS: Final = TypeAdapter(list[Pet])
_API_RESPONSE: Final = TypeAdapter(ApiResponse)


class PetApi(ResourceApi):
    """Operations under ``/pet``. Every method returns a lazily parsed :class:`Result`.

    Common keyword arguments: ``accept`` (Accept header, JSON by default), ``content_type`` (Content-Type
    of JSON body operations) and ``api_key`` (``DEFAULT``: send ``settings.api_key`` only where the spec's
    security is ``api_key``; a string: send it; ``None``: omit it). IDs accept ``int | str`` so negative
    tests can send non-numeric or overflowing values; the client never range-checks.
    """

    def add_pet(
        self, body: PetBody, *, accept: str = JSON, content_type: str = JSON, api_key: ApiKey = DEFAULT
    ) -> Result[Pet]:
        """``POST /pet`` (addPet). The server answers 200 with the Pet (DEV-01). With ``content_type=XML`` a
        ``Pet`` is sent as the spec's XML (:func:`~petstore.utils.xml.pet_to_xml`); pass ``accept=XML`` too to
        get XML back (PET-03)."""
        return self._http.request(
            "POST",
            "/pet",
            operation_id="addPet",
            adapter=_PET,
            headers=self._headers(accept=accept, content_type=content_type, api_key=api_key),
            content=_pet_body(body, content_type),
        )

    def update_pet(
        self, body: PetBody, *, accept: str = JSON, content_type: str = JSON, api_key: ApiKey = DEFAULT
    ) -> Result[Pet]:
        """``PUT /pet`` (updatePet). The server answers 200 with the Pet (DEV-02). XML as in
        :meth:`add_pet`."""
        return self._http.request(
            "PUT",
            "/pet",
            operation_id="updatePet",
            adapter=_PET,
            headers=self._headers(accept=accept, content_type=content_type, api_key=api_key),
            content=_pet_body(body, content_type),
        )

    def find_pets_by_status(
        self, status: str | Sequence[str] | None, *, accept: str = JSON, api_key: ApiKey = DEFAULT
    ) -> Result[list[Pet]]:
        """``GET /pet/findByStatus``. Several values are sent repeated (``status=a&status=b``, ``multi``;
        DEV-20); ``None`` omits the parameter (PET-12)."""
        return self._http.request(
            "GET",
            "/pet/findByStatus",
            operation_id="findPetsByStatus",
            adapter=_PETS,
            params=multi("status", status),
            headers=self._headers(accept=accept, api_key=api_key),
        )

    def find_pets_by_tags(
        self, tags: str | Sequence[str] | None, *, accept: str = JSON, api_key: ApiKey = DEFAULT
    ) -> Result[list[Pet]]:
        """``GET /pet/findByTags`` (deprecated). Repeated ``tags`` parameters; ``None`` omits it (PET-26)."""
        return self._http.request(
            "GET",
            "/pet/findByTags",
            operation_id="findPetsByTags",
            adapter=_PETS,
            params=multi("tags", tags),
            headers=self._headers(accept=accept, api_key=api_key),
        )

    def get_pet_by_id(
        self, pet_id: int | str, *, accept: str = JSON, api_key: ApiKey = DEFAULT
    ) -> Result[Pet]:
        """``GET /pet/{petId}`` (getPetById). Spec security: ``api_key``, sent by default."""
        return self._http.request(
            "GET",
            "/pet/{petId}",
            operation_id="getPetById",
            adapter=_PET,
            path_params={"petId": pet_id},
            headers=self._headers(accept=accept, api_key=api_key, secured=True),
        )

    def update_pet_with_form(
        self,
        pet_id: int | str,
        *,
        name: str | None = None,
        status: str | None = None,
        accept: str = JSON,
        api_key: ApiKey = DEFAULT,
    ) -> Result[ApiResponse]:
        """``POST /pet/{petId}`` (updatePetWithForm), ``application/x-www-form-urlencoded``.

        ``None`` fields are not sent; ``status`` is not checked against the enum (PET-27).
        """
        form = {key: value for key, value in (("name", name), ("status", status)) if value is not None}
        return self._http.request(
            "POST",
            "/pet/{petId}",
            operation_id="updatePetWithForm",
            adapter=_API_RESPONSE,
            path_params={"petId": pet_id},
            headers=self._headers(
                accept=accept, api_key=api_key, content_type="application/x-www-form-urlencoded"
            ),
            data=form,
        )

    def delete_pet(
        self, pet_id: int | str, *, accept: str = JSON, api_key: ApiKey = DEFAULT
    ) -> Result[ApiResponse]:
        """``DELETE /pet/{petId}`` (deletePet). The optional ``api_key`` header is sent only if given."""
        return self._http.request(
            "DELETE",
            "/pet/{petId}",
            operation_id="deletePet",
            adapter=_API_RESPONSE,
            path_params={"petId": pet_id},
            headers=self._headers(accept=accept, api_key=api_key),
        )

    def upload_file(
        self,
        pet_id: int | str,
        *,
        file: FileUpload | None = None,
        additional_metadata: str | None = None,
        accept: str = JSON,
        api_key: ApiKey = DEFAULT,
    ) -> Result[ApiResponse]:
        """``POST /pet/{petId}/uploadImage`` (uploadFile), ``multipart/form-data``.

        ``file=None`` sends no file part (PET-23, DEV-25).
        """
        parts: dict[str, Any] = {}
        if additional_metadata is not None:
            parts["additionalMetadata"] = (None, additional_metadata)
        if isinstance(file, bytes):
            parts["file"] = ("upload.bin", file, "application/octet-stream")
        elif file is not None:
            parts["file"] = file
        return self._http.request(
            "POST",
            "/pet/{petId}/uploadImage",
            operation_id="uploadFile",
            adapter=_API_RESPONSE,
            path_params={"petId": pet_id},
            headers=self._headers(accept=accept, api_key=api_key),
            files=parts or None,
        )


def _pet_body(body: PetBody, content_type: str) -> bytes:
    """A ``Pet`` model as XML when ``content_type`` is XML; everything else as :func:`to_json_bytes` does."""
    if isinstance(body, Pet) and is_xml(content_type):
        return pet_to_xml(body).encode("utf-8")
    return to_json_bytes(body)
