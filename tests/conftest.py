import pytest

from petstore.config import Settings, available_envs, load_settings


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--env", default="local", choices=available_envs(), help="Target environment")


@pytest.fixture(scope="session")
def settings(pytestconfig: pytest.Config) -> Settings:
    """Settings for ``--env`` (``config/<env>.yaml``; ``PETSTORE_BASE_URL`` overrides ``base_url``)."""
    env: str = pytestconfig.getoption("--env")
    return load_settings(env)
