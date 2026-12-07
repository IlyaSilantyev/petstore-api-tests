# Test-writing guide

Short rules for writing suite tests (`tests/<suite>/`). CLAUDE.md's hard rules apply first; this guide adds the
patterns agreed at gate G2 (2026-12-04, `docs/progress/M2.6.md`). The collection hook in `tests/conftest.py` and
ruff enforce the mechanical parts, so a broken rule fails `make verify` or collection, not review.

## Every test

- Exactly one `@allure.id("PET-01")` (pattern `^(PET|STO|USR|E2E|NFR|CON)-\d{2}$`) and at least one suite marker
  (`smoke`, `regression`, `negative`, `contract`, `e2e`, `known_issue`). Checked at collection.
- A test that writes (it uses `pet_factory`, `order_factory`, `user_factory`, `resources` or `cleanup`, or calls
  any POST/PUT/DELETE operation) carries `@pytest.mark.writes`. On a `read_only` environment (`public`) these
  tests are skipped at collection, and the factories refuse to write. The fixture part is checked at collection;
  a direct write call without `cleanup` breaks rule 5 anyway.
- A test that only makes sense against the local container (it depends on seed data or on exact counts of a
  shared collection) carries `@pytest.mark.local_only`; it is skipped at collection on every other environment.
  It is not a suite marker, so the test still needs one (M3.1b, Q-02).
- Reach the API only through `api.pet`, `api.store`, `api.user`. Ruff bans `httpx` and `petstore.client.base`
  under `tests/` (except `tests/unit`), and `time.sleep` everywhere, `tests/unit` and `src/` included (rule 1:
  use `poll_until`).
- Validate every response body: `result.validate()` (rule 6). It works for JSON and XML bodies.
- Test order is random (`pytest-randomly`; the seed is printed at the end of the run, replay with
  `--randomly-seed=<n>`). Never depend on another test's data.

## Preconditions only through factories

Create what a test needs with the factories (or build + `cleanup.register_*` when the create call *is* the
thing under test, as in PET-01). Factory calls are tagged `setup` and excluded from coverage (decision C6), and
a factory failure raises `PreconditionFailed` / `CreateFailed`, which are **not** `AssertionError`s: inside a
`known_issue` test a broken precondition fails the test instead of passing as the expected xfail (F5).

## Known issues: one deviation per test

- A `known_issue("DEV-xx")` test asserts the spec's behaviour for exactly one deviation. If a scenario hits two
  deviations, split it into two tests.
- In a known-issue test, assert the status first, then call `validate()`. A status that neither the spec nor an
  override documents raises `UndocumentedResponse`, which is not an `AssertionError` (M3.1b, Q-17): the test
  then **fails** instead of xfailing, because the server changed to something no DEV describes.
- Every **precondition** that comes before the deviation step uses
  `expect_status(result, 200)` from `petstore.utils.preconditions` (M6.2 MAJ-2), never a plain `assert`. The
  xfail is `raises=AssertionError`, so a plain-`assert` precondition that fails (a login answering 500, say) would
  be counted as the known issue. `expect_status` raises `petstore.errors.PreconditionFailed` (not an
  `AssertionError`), with the result and its masked body in the message, so the test **fails**. Pass
  `validate=True` when the precondition response's body must also match the spec (a schema failure then fails
  the test too). Never use it for the deviation step itself: that one stays a plain assertion.
- Where a DEV's "Test impact" says "link, not known_issue", assert the real behaviour and add
  `@deviation_link("DEV-xx")`.

### Pattern: login (DEV-23, decision C3)

The login body is an object where the spec says string, and `X-Expires-After` is not a date-time. Split it:

```python
@allure.id("USR-11")
@pytest.mark.regression
@pytest.mark.writes
@deviation_link("DEV-23")
def test_login_flow_and_headers(api: PetstoreClient, user_factory: UserFactory) -> None:
    user = user_factory()
    result = api.user.login_user(user.username, user.password)
    assert result.status == 200, result
    assert int(result.headers["X-Rate-Limit"]) > 0
    # No validate() on the login body only: it is an object, the spec says string (DEV-23); the body is
    # asserted against the spec in test_login_body_is_a_string (known_issue DEV-23).
    assert api.user.logout_user().validate().status == 200


@allure.id("USR-11")
@pytest.mark.regression
@pytest.mark.writes
@known_issue("DEV-23")
def test_login_body_is_a_string(api: PetstoreClient, user_factory: UserFactory) -> None:
    user = user_factory()
    result = expect_status(api.user.login_user(user.username, user.password), 200)  # precondition
    result.validate()  # the deviation step
```

Only the login response skips `validate()`, always with the comment and the `deviation_link("DEV-23")`.

## Invalid pets (DEV-17)

The server stores pets with invalid fields, and every `findByStatus` call sees them. A test that stores an
invalid pet uses **no status** or a **unique bogus one** (`f"qa_{run_id}_bogus"`), never `available`, `pending`
or `sold`, so other tests' `findByStatus` results are not polluted.

## Fixtures

- Any fixture teardown that calls the API runs inside `coverage_recorder.cleanup_phase()` (decision C5), like
  the `cleanup` fixture, so teardown calls never count as coverage. Prefer registering with `cleanup` over
  writing a new teardown.
- CI runs with `-W error::petstore.data.cleanup.CleanupWarning` (decision C2, wired in M5.1): a cleanup that
  leaves data behind fails the run there.

## Dependencies and models (decision C9)

After `uv lock --upgrade`, run `make models`. If `tests/unit/test_models.py` (the drift test) fails, the
generator output changed: treat that as a signal to review the diff, not as noise to regenerate away.

## XML

Pass `content_type=XML` to send a `Pet` as the spec's XML and `accept=XML` to get XML back. `validate()` and
`parse()` map the XML to the spec's JSON shape first (`petstore.utils.xml`); `json()` stays JSON-only. Passwords
in XML and `text/plain` bodies are masked in attachments.
