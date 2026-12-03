"""``UserApi``: the 8 ``/user`` operations."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Final

from pydantic import TypeAdapter

from petstore.client.base import DEFAULT, JSON, ApiKey, ResourceApi, to_json_bytes
from petstore.client.result import Result
from petstore.models import ApiResponse, User

UserBody = User | Mapping[str, Any] | str | bytes
"""A User body: the model, a raw mapping (sent as JSON), or ``str``/``bytes`` sent as-is."""

UserListBody = Sequence[User | Mapping[str, Any]] | str | bytes
"""A User array body: models and/or mappings (sent as a JSON array), or ``str``/``bytes`` sent as-is."""

_USER: Final = TypeAdapter(User)
_LOGIN: Final = TypeAdapter(str)
_API_RESPONSE: Final = TypeAdapter(ApiResponse)


class UserApi(ResourceApi):
    """Operations under ``/user``. Keyword arguments as in :class:`petstore.client.pet.PetApi`.

    Usernames are percent-encoded into the path as given (no trimming or validation).
    """

    def create_user(
        self, body: UserBody, *, accept: str = JSON, content_type: str = JSON, api_key: ApiKey = DEFAULT
    ) -> Result[ApiResponse]:
        """``POST /user`` (createUser). Spec: ``default`` only; server sends 200 + ApiResponse (DEV-08)."""
        return self._create("/user", "createUser", body, accept, content_type, api_key)

    def create_users_with_array_input(
        self, body: UserListBody, *, accept: str = JSON, content_type: str = JSON, api_key: ApiKey = DEFAULT
    ) -> Result[ApiResponse]:
        """``POST /user/createWithArray`` (createUsersWithArrayInput)."""
        return self._create(
            "/user/createWithArray", "createUsersWithArrayInput", body, accept, content_type, api_key
        )

    def create_users_with_list_input(
        self, body: UserListBody, *, accept: str = JSON, content_type: str = JSON, api_key: ApiKey = DEFAULT
    ) -> Result[ApiResponse]:
        """``POST /user/createWithList`` (createUsersWithListInput)."""
        return self._create(
            "/user/createWithList", "createUsersWithListInput", body, accept, content_type, api_key
        )

    def login_user(
        self, username: str | None, password: str | None, *, accept: str = JSON, api_key: ApiKey = DEFAULT
    ) -> Result[str]:
        """``GET /user/login`` (loginUser). ``None`` omits a parameter (DEV-22). The password is masked
        in attachments and logs. The spec body is a string but the server sends an object (DEV-23): use
        ``json()``."""
        params = [
            (key, value)
            for key, value in (("username", username), ("password", password))
            if value is not None
        ]
        return self._http.request(
            "GET",
            "/user/login",
            operation_id="loginUser",
            adapter=_LOGIN,
            params=params,
            headers=self._headers(accept=accept, api_key=api_key),
        )

    def logout_user(self, *, accept: str = JSON, api_key: ApiKey = DEFAULT) -> Result[ApiResponse]:
        """``GET /user/logout`` (logoutUser)."""
        return self._http.request(
            "GET",
            "/user/logout",
            operation_id="logoutUser",
            adapter=_API_RESPONSE,
            headers=self._headers(accept=accept, api_key=api_key),
        )

    def get_user_by_name(
        self, username: str, *, accept: str = JSON, api_key: ApiKey = DEFAULT
    ) -> Result[User]:
        """``GET /user/{username}`` (getUserByName)."""
        return self._http.request(
            "GET",
            "/user/{username}",
            operation_id="getUserByName",
            adapter=_USER,
            path_params={"username": username},
            headers=self._headers(accept=accept, api_key=api_key),
        )

    def update_user(
        self,
        username: str,
        body: UserBody,
        *,
        accept: str = JSON,
        content_type: str = JSON,
        api_key: ApiKey = DEFAULT,
    ) -> Result[ApiResponse]:
        """``PUT /user/{username}`` (updateUser). The server answers 200 + ApiResponse (DEV-06)."""
        return self._http.request(
            "PUT",
            "/user/{username}",
            operation_id="updateUser",
            adapter=_API_RESPONSE,
            path_params={"username": username},
            headers=self._headers(accept=accept, content_type=content_type, api_key=api_key),
            content=to_json_bytes(body),
        )

    def delete_user(
        self, username: str, *, accept: str = JSON, api_key: ApiKey = DEFAULT
    ) -> Result[ApiResponse]:
        """``DELETE /user/{username}`` (deleteUser). The server answers 200 + ApiResponse (DEV-07)."""
        return self._http.request(
            "DELETE",
            "/user/{username}",
            operation_id="deleteUser",
            adapter=_API_RESPONSE,
            path_params={"username": username},
            headers=self._headers(accept=accept, api_key=api_key),
        )

    def _create(
        self,
        path: str,
        operation_id: str,
        body: UserBody | UserListBody,
        accept: str,
        content_type: str,
        api_key: ApiKey,
    ) -> Result[ApiResponse]:
        return self._http.request(
            "POST",
            path,
            operation_id=operation_id,
            adapter=_API_RESPONSE,
            headers=self._headers(accept=accept, content_type=content_type, api_key=api_key),
            content=to_json_bytes(body),
        )
