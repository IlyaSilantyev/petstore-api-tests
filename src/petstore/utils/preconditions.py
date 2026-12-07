"""``expect_status(result, 200)``: a precondition check inside a ``known_issue`` test (M6.2 MAJ-2).

A ``known_issue`` test is a strict ``xfail(raises=AssertionError)``: any ``AssertionError`` counts as the
documented deviation. A plain ``assert result.status == 200`` on a step that comes **before** the deviation
step would therefore turn an unrelated failure (the login answering 500, say) into an expected xfail. This
helper raises :class:`~petstore.errors.PreconditionFailed` instead, which is not an ``AssertionError``, so the
test **fails**::

    @known_issue("DEV-23")
    def test_login_body_is_a_string(api, user_factory):
        user = user_factory()
        result = expect_status(api.user.login_user(user.username, user.password), 200)  # precondition
        result.validate()  # the deviation step: a plain assertion

Never use it for the deviation step itself: that one must stay an assertion, or the xfail can never match.
Outside ``known_issue`` tests a plain ``assert`` is fine.
"""

from __future__ import annotations

from petstore.client.result import Result
from petstore.errors import PreconditionFailed
from petstore.utils.attachments import mask_body
from petstore.utils.schema import SchemaViolation, UndocumentedResponse

__all__ = ["expect_status"]


def expect_status[T](result: Result[T], status: int, *, validate: bool = False) -> Result[T]:
    """Return ``result`` when its status is ``status``; else raise :class:`PreconditionFailed`.

    The message holds the result (operation, method, path, status) and its masked body. With
    ``validate=True`` the body is also checked against the spec (rule 6), and a schema failure or an
    undocumented response is raised as :class:`PreconditionFailed` too, like the factories do (G2 F5).
    """
    if result.status != status:
        body = mask_body(result.raw.content, result.headers.get("content-type"))
        raise PreconditionFailed(f"precondition: {result!r}, expected status {status}; body: {body}")
    if validate:
        try:
            result.validate()
        except (SchemaViolation, UndocumentedResponse) as error:
            raise PreconditionFailed(f"precondition: {result!r}: {error}") from error
    return result
