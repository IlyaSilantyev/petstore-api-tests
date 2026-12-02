import pytest

import petstore


@pytest.mark.unit
def test_package_version_is_set() -> None:
    assert petstore.__version__ == "0.1.0"
