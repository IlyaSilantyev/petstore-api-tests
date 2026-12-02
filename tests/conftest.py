import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--env", default="local", choices=["local", "public"], help="Target environment")
