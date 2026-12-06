"""The shared constants ``K.*`` of ``docs/test-cases/README.md``: boundary values and upload fixtures used by
every suite (``from petstore.data.constants import K``)."""

import base64
from pathlib import Path
from typing import Final

ASSETS: Final = Path(__file__).resolve().parent / "assets"
"""Binary fixtures shipped with the package (``src/petstore/data/assets/``)."""


class K:
    """Boundary values and upload fixtures named in the test-case specs."""

    INT64_MAX: Final = 9223372036854775807
    INT64_MAX_PLUS_1: Final = 9223372036854775808
    INT64_OVERFLOW_20: Final = 99999999999999999999
    """The evidence value (20 digits)."""
    INT32_MAX: Final = 2147483647
    INT32_MAX_PLUS_1: Final = 2147483648
    PNG_1X1: Final = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
    )
    """A 1x1 PNG."""
    JPEG_1X1: Final = (ASSETS / "pixel.jpg").read_bytes()
    """A baseline 1x1 JPEG (``src/petstore/data/assets/pixel.jpg``, 777 bytes)."""
