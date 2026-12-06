"""The shared constants ``K`` (``src/petstore/data/constants.py``, M3.4b)."""

import pytest

from petstore.data.constants import K

pytestmark = pytest.mark.unit


def test_integer_boundaries() -> None:
    assert K.INT64_MAX == 2**63 - 1
    assert K.INT64_MAX_PLUS_1 == 2**63
    assert int("9" * 20) == K.INT64_OVERFLOW_20
    assert K.INT32_MAX == 2**31 - 1
    assert K.INT32_MAX_PLUS_1 == 2**31


def test_image_fixtures_are_real_images() -> None:
    assert K.PNG_1X1.startswith(b"\x89PNG\r\n\x1a\n")
    assert K.JPEG_1X1.startswith(b"\xff\xd8\xff")
    assert K.JPEG_1X1.endswith(b"\xff\xd9")
    assert len(K.JPEG_1X1) <= 1024
