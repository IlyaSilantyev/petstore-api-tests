"""CON-01: contract fuzzing. Every operation conforms to the spec and the approved overrides.

One pytest item per operation (Schemathesis ``parametrize``: 20 of 20 operations of ``openapi/swagger.json``,
loaded from the file, never from the server). Positive data only; the checks are in
:mod:`petstore.contract.checks` (``validate_response`` judges status and body, so the approved DEV-01..09
responses are not violations). ``CONTRACT_MODE`` / ``CONTRACT_SEED`` / ``CONTRACT_MAX_EXAMPLES`` select
the stage (:mod:`petstore.contract.profile`): ``make contract`` is the fixed-seed gating stage,
``make contract-explore`` the random-seed one that writes ``reports/contract/findings.md``. Known
deviations a fixed-seed operation reproduces are marked in ``tests/contract/conftest.py``
(:data:`petstore.contract.known.FIXED_KNOWN_ISSUES`).

Every 200 that creates a pet, order or user is registered with ``cleanup`` **before** the checks run, so it is
deleted at teardown even when the example fails (rule 5; :mod:`petstore.contract.created`).
"""

import allure
import pytest
from hypothesis import seed
from schemathesis import Case

from petstore.config import Settings
from petstore.contract.runner import PROFILE, SCHEMA, call_and_check, expected_deviation
from petstore.data import CleanupRegistry

pytestmark = [allure.feature("Contract")]


@allure.id("CON-01")
@pytest.mark.contract
@pytest.mark.writes
@allure.story("Schemathesis fuzzing")
@allure.title("Contract fuzzing: every operation conforms to the spec and approved overrides")
@SCHEMA.parametrize()
@PROFILE.hypothesis_settings()
@seed(PROFILE.seed)
def test_operation_conforms(case: Case, fuzz_target: Settings, cleanup: CleanupRegistry) -> None:
    call_and_check(case, fuzz_target, register=cleanup.register, expected_dev=expected_deviation(case))
