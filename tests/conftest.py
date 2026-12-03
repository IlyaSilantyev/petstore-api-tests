"""Shared fixtures. Logic lives in ``src/petstore`` (unit-tested there); these fixtures only wire it up.

- ``settings`` / ``run_id`` / ``api``: session scope (one ``PetstoreClient`` per xdist worker).
- ``cleanup``: a ``CleanupRegistry``; deletes everything registered, newest first, even when the test fails.
- ``pet_factory`` / ``order_factory`` / ``user_factory``: build, create, validate, register, return the model
  (on ``public``, also wait until a GET returns it).
"""

from collections.abc import Iterator

import pytest

from petstore.client import PetstoreClient
from petstore.config import Settings, available_envs, load_settings
from petstore.data import CleanupRegistry, OrderFactory, PetFactory, ResourceFactory, UserFactory
from petstore.data import run_id as current_run_id


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--env", default="local", choices=available_envs(), help="Target environment")


@pytest.fixture(scope="session")
def settings(pytestconfig: pytest.Config) -> Settings:
    """Settings for ``--env`` (``config/<env>.yaml``; ``PETSTORE_BASE_URL`` overrides ``base_url``)."""
    env: str = pytestconfig.getoption("--env")
    return load_settings(env)


@pytest.fixture(scope="session")
def run_id() -> str:
    """``RUN_ID`` if set, else one value per session shared by all xdist workers (``petstore.data.ids``)."""
    return current_run_id()


@pytest.fixture(scope="session")
def api(settings: Settings) -> Iterator[PetstoreClient]:
    """The API client for ``--env``; one per worker process."""
    with PetstoreClient(settings) as client:
        yield client


@pytest.fixture
def cleanup(api: PetstoreClient) -> Iterator[CleanupRegistry]:
    """``register_pet(id)``, ``register_order(id)``, ``register_user(username)``: deleted after the test,
    pass or fail. Failures become one ``CleanupWarning`` and never change the test's result."""
    registry = CleanupRegistry.for_client(api)
    yield registry
    registry.close()


@pytest.fixture
def resources(api: PetstoreClient, cleanup: CleanupRegistry) -> ResourceFactory:
    """The factory behind ``pet_factory``, ``order_factory`` and ``user_factory`` (shares ``cleanup``).

    On ``--env public`` each create is followed by polling (10 s) until a GET returns the resource.
    """
    return ResourceFactory(api, cleanup)


@pytest.fixture
def pet_factory(resources: ResourceFactory) -> PetFactory:
    """``pet_factory(**overrides) -> Pet``: created, validated and cleaned up."""
    return resources.pet


@pytest.fixture
def order_factory(resources: ResourceFactory) -> OrderFactory:
    """``order_factory(pet_id=None, **overrides) -> Order``; creates a pet when ``pet_id`` is ``None``."""
    return resources.order


@pytest.fixture
def user_factory(resources: ResourceFactory) -> UserFactory:
    """``user_factory(**overrides) -> User`` (the model sent): created, validated and cleaned up."""
    return resources.user
