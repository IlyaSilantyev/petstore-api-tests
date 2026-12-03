"""A scripted ``httpx.MockTransport`` SUT for unit tests. No network calls."""

from __future__ import annotations

from collections.abc import Callable

import httpx

from petstore.config import Settings

UNIT_SETTINGS = Settings(
    name="unit",
    base_url="http://sut.test/api",
    spec_url="http://sut.test/api/swagger.json",
    allow_fuzzing=False,
)


class MockSut:
    """Records every request and answers from a script, then from ``handler`` (default: 200 ``{}``)."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.script: list[httpx.Response | Exception] = []
        self.handler: Callable[[httpx.Request], httpx.Response] | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.script:
            answer = self.script.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        if self.handler is not None:
            return self.handler(request)
        return httpx.Response(200, json={})

    @property
    def last(self) -> httpx.Request:
        return self.requests[-1]
