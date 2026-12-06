"""The checks of the contract stage: "contract = what the suites use".

========================================  ==========================================================
Schemathesis built-in                     In this stage
========================================  ==========================================================
``not_a_server_error``                    kept: any 5xx is a failure (no override row ever covers one)
``status_code_conformance``               replaced by :func:`spec_and_overrides`
``response_schema_conformance``           replaced by :func:`spec_and_overrides`
``content_type_conformance``              wrapped by :func:`content_type_when_body`: only when there is
                                          a body (DEV-09 allows an empty 4xx body with no Content-Type)
``response_headers_conformance``          kept
``ignored_auth`` (ST401)                  off: DEV-11 (security not enforced; PET-21, STO-11 cover it)
``negative_data_rejection``,              off: the stage generates positive data only; the negative
``positive_data_acceptance``              behaviour is covered by the ``negative`` suites (DEV-14..22)
stateful and other checks                 off (no stateful phase; no response-time limit here, NFR)
========================================  ==========================================================

:func:`spec_and_overrides` runs :func:`petstore.utils.schema.validate_response`, the contract the suites
use: the pinned spec, the G1 override rows (DEV-01..09) and the DEV-09 error-body rule. Both of its errors
become a check failure (an ``AssertionError``): ``UndocumentedResponse`` is a ``ContractError`` the suites
keep apart from assertions, but for a fuzzer an undocumented status is a finding like any other.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final

import httpx
from pydantic import TypeAdapter
from schemathesis.checks import not_a_server_error
from schemathesis.specs.openapi.checks import content_type_conformance, response_headers_conformance

from petstore.client.result import Result
from petstore.utils.schema import SchemaViolation, UndocumentedResponse, validate_response

if TYPE_CHECKING:
    from schemathesis import Case as AnyCase
    from schemathesis import CheckContext, CheckFunction, Response

    Case = AnyCase[Any]

UNDOCUMENTED: Final = "undocumented response"
SCHEMA_VIOLATION: Final = "schema violation"
_ANY: Final = TypeAdapter[Any](Any)


def to_result(case: Case, response: Response) -> Result[Any]:
    """Wrap a Schemathesis response as the client's :class:`~petstore.client.result.Result`."""
    request = httpx.Request(response.request.method or case.method, response.request.url or "")
    headers = [(name, value) for name, values in response.headers.items() for value in values]
    raw = httpx.Response(response.status_code, headers=headers, content=response.content, request=request)
    operation_id = str(case.operation.definition.raw.get("operationId", case.operation.label))
    return Result(raw, adapter=_ANY, operation_id=operation_id, path_template=case.operation.path)


def spec_and_overrides(ctx: CheckContext, response: Response, case: Case) -> bool | None:
    """Status and body against the spec plus the G1 overrides (rule 6), exactly as the suites validate."""
    try:
        validate_response(to_result(case, response))
    except UndocumentedResponse as error:
        raise AssertionError(f"{UNDOCUMENTED}: {error}") from None
    except SchemaViolation as error:
        raise AssertionError(f"{SCHEMA_VIOLATION}: {error}") from None
    return None


def content_type_when_body(ctx: CheckContext, response: Response, case: Case) -> bool | None:
    """Schemathesis' ``content_type_conformance``, skipped for an empty body (DEV-09: e.g. DELETE /pet/{id}
    and DELETE /user/{username} answer a second delete with ``404`` and no body and no Content-Type)."""
    if not response.content:
        return None
    return content_type_conformance(ctx, response, case)


CHECKS: Final[tuple[CheckFunction, ...]] = (
    not_a_server_error,
    spec_and_overrides,
    content_type_when_body,
    response_headers_conformance,
)
"""The checks every contract example runs, in this order."""
