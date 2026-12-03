"""Unit-test fixtures: a client wired to a scripted ``httpx.MockTransport``. No network calls."""

from __future__ import annotations

from collections.abc import Iterator

import httpx
import pytest
from mock_sut import UNIT_SETTINGS, MockSut

from petstore.client import PetstoreClient


@pytest.fixture
def sut() -> MockSut:
    return MockSut()


@pytest.fixture
def api(sut: MockSut) -> Iterator[PetstoreClient]:
    with PetstoreClient(UNIT_SETTINGS, transport=httpx.MockTransport(sut)) as client:
        yield client
