"""What a fuzzed call created, so the stage can delete it at teardown (CLAUDE.md rule 5).

:func:`created_resources` maps one (operation, request body, response) to the ``(kind, key)`` pairs to
register with :class:`petstore.data.CleanupRegistry`. Only a ``200`` creates anything:

- ``addPet``, ``updatePet`` (an upsert, DEV-15): the pet ``id`` from the response body, else from the request;
- ``placeOrder``: the order ``id`` from the response body, else from the request;
- ``createUser``, ``createUsersWithArrayInput``, ``createUsersWithListInput``: each ``username`` sent;
- ``updateUser`` (an upsert, DEV-24): the path ``username`` and the body ``username``.

What cannot be cleaned is left out (:func:`is_deletable_username`), so the registry does not warn about
it: a user sent without a ``username`` or with a blank one has no ``/user/{username}`` path to delete it by
(DEV-26); a username with a NUL character (Jetty answers any ``%00`` in a path with an HTML
``400 Bad Message``) or one whose encoded path exceeds the server's URI limit (about 8 KiB; ``414``/``400``)
cannot be addressed either, nor can ``.`` and ``..`` (dot segments: ``/user/.`` becomes ``/user/``, ``405``).
Leaving them is acceptable only because the stage runs on a disposable local container (rule 2).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final, Literal
from urllib.parse import quote

Kind = Literal["pet", "order", "user"]
Created = tuple[Kind, int | str]

PET_CREATES: Final = frozenset({"addPet", "updatePet"})
ORDER_CREATES: Final = frozenset({"placeOrder"})
USER_CREATES: Final = frozenset({"createUser", "createUsersWithArrayInput", "createUsersWithListInput"})
USER_UPSERT: Final = "updateUser"
DOT_SEGMENTS: Final = frozenset({".", ".."})
"""Usernames the URL normalises away, so ``/user/{username}`` does not reach them."""
MAX_ENCODED_USERNAME: Final = 8000
"""Longest percent-encoded username a ``DELETE /user/{username}`` can carry (Jetty's 8 KiB request line)."""


def is_deletable_username(value: object) -> bool:
    """A non-blank string without NUL whose encoded path fits the URI limit: anything else cannot be deleted
    through ``DELETE /user/{username}``."""
    if not isinstance(value, str) or not value.strip() or value in DOT_SEGMENTS or "\x00" in value:
        return False
    return len(quote(value, safe="")) <= MAX_ENCODED_USERNAME


def created_resources(
    operation_id: str,
    status: int,
    *,
    request_body: Any = None,
    response_body: Any = None,
    path_parameters: Mapping[str, Any] | None = None,
) -> list[Created]:
    """The resources one call created (empty unless the status is 200)."""
    if status != 200:
        return []
    if operation_id in PET_CREATES:
        return [("pet", key) for key in _ids(response_body, request_body)]
    if operation_id in ORDER_CREATES:
        return [("order", key) for key in _ids(response_body, request_body)]
    users: list[Any] = []
    if operation_id in USER_CREATES:
        bodies = request_body if isinstance(request_body, list) else [request_body]
        users = [body.get("username") for body in bodies if isinstance(body, dict)]
    elif operation_id == USER_UPSERT:
        users = [(path_parameters or {}).get("username")]
        if isinstance(request_body, dict):
            users.append(request_body.get("username"))
    unique = dict.fromkeys(user for user in users if is_deletable_username(user))
    return [("user", user) for user in unique]


def _ids(*bodies: Any) -> list[int]:
    """The first integer ``id`` among the bodies (response first), as a one-item list."""
    for body in bodies:
        if isinstance(body, dict):
            value = body.get("id")
            if isinstance(value, int) and not isinstance(value, bool):
                return [value]
    return []
