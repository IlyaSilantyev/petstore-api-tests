# Test-case specs (M3.1)

Specs for all 58 catalogue IDs (57, plus STO-12 added at G3) (`docs/test-plan-catalogue.md` section 6). The test-implementer agents code from these
files without asking questions: M3.2 `pet.md`, M3.3 `store.md`, M3.4 `user.md`, M3.5 `e2e-nfr.md` (E2E only; NFR is
M4). Status: **approved at G3 (2026-12-05)** with P-01..P-11; see "G3 decisions" below. M3.2–M3.4 start after
the framework step M3.1b (`local_only` marker, `UndocumentedResponse` no longer an `AssertionError`, the 406 row).

Sources: `openapi/swagger.json` (1.0.9), `docs/known-deviations.md` (28 DEVs; "Actual" and "Test impact" are
binding), `docs/test-writing-guide.md` (G2 rules), `docs/evidence/`, `src/petstore/utils/schema_overrides.py`,
`src/petstore/client/`, `tests/smoke/`.

## Index

Markers: `S` smoke, `R` regression, `N` negative, `E` e2e, `KI` known_issue, `W` writes. `RO` = has a read-only test
(no `W`), runnable on `public`. "Smoke" = a test in `tests/smoke/` already covers one variant (C14).

| ID | Title | Pri | Markers (M3 tests) | known_issue DEV (rows) | Implemented in | Smoke |
| --- | --- | --- | --- | --- | --- | --- |
| PET-01 | Create a pet with only the required fields | P1 | R W | - | M3.2 | yes |
| PET-02 | Create a pet with every field, round trip | P1 | R W | - | M3.2 | no |
| PET-03 | Create a pet with an XML body | P2 | R W | - | M3.2 | no |
| PET-04 | POST /pet with name or photoUrls missing | P1 | N W KI | DEV-17 (3) | M3.2 | no |
| PET-05 | POST /pet malformed, wrong types, nulls, text/plain | P1 | N W KI | DEV-16 (3), DEV-17 (1) | M3.2 | no |
| PET-06 | Unicode, 10,000-char name, injection strings | P2 | R W | - | M3.2 | no |
| PET-07 | Full update (PUT /pet), round trip | P1 | R W | - | M3.2 | no |
| PET-08 | PUT /pet for a pet that does not exist | P1 | N W KI | DEV-15 (1) | M3.2 | no |
| PET-09 | PUT /pet with an invalid ID | P2 | N W KI | DEV-16 (3) | M3.2 | no |
| PET-10 | findByStatus for each status | P1 | R W | - | M3.2 | yes |
| PET-11 | findByStatus with several statuses | P2 | R W KI | DEV-20 (5) | M3.2 | no |
| PET-12 | findByStatus invalid, empty, missing | P2 | N KI RO | DEV-19 (3) | M3.2 | no |
| PET-13 | findByTags with an existing tag | P3 | (smoke only) S W | - | M2.5 (done; no M3 test) | yes |
| PET-14 | GET an existing pet | P1 | R W | - | M3.2 | yes |
| PET-15 | GET a pet that does not exist | P1 | N RO | - | M3.2 | no |
| PET-16 | GET with boundary and invalid IDs | P2 | N KI RO | DEV-14 (3) | M3.2 | no |
| PET-17 | Form update of name and status | P2 | R W | - | M3.2 | no |
| PET-18 | Form update of a pet that does not exist | P2 | N W | - | M3.2 | no |
| PET-19 | Delete a pet, then GET it | P1 | R W | - | M3.2 | yes |
| PET-20 | Delete twice; delete an unknown ID | P1 | N W | - | M3.2 | no |
| PET-21 | DELETE /pet api_key absent, valid, invalid | P2 | N W KI | DEV-11 (2) | M3.2 | no |
| PET-22 | Upload PNG and JPG with metadata | P2 | R W | - | M3.2 | no |
| PET-23 | Upload: no file, empty, text, unknown pet | P2 | N W KI | DEV-25 (4) | M3.2 | no |
| PET-24 | Lifecycle available → pending → sold → delete | P1 | R W | - | M3.2 | no |
| PET-25 | PUT /pet invalid body on an existing pet | P2 | N W KI | DEV-17 (3), DEV-16 (1) | M3.2 | no |
| PET-26 | findByTags with no or empty `tags` | P3 | N KI RO | DEV-21 (2) | M3.2 | no |
| PET-27 | Form update: invalid status, non-numeric petId | P2 | N W KI | DEV-17 (1), DEV-14 (1) | M3.2 | no |
| PET-28 | DELETE /pet non-numeric or overflow ID | P2 | N W KI | DEV-14 (3) | M3.2 | no |
| STO-01 | Inventory response schema | P1 | (smoke only) S RO | - | M2.5 (done; no M3 test) | yes |
| STO-02 | Inventory sold count rises (local only) | P2 | R W | - | M3.3 | no |
| STO-03 | Place an order with each status | P1 | R W | - | M3.3 | yes |
| STO-04 | shipDate formats × complete | P2 | R W | - | M3.3 | no |
| STO-05 | Quantity 0, negative, overflow | P2 | R N W KI | DEV-18 (2), DEV-16 (1) | M3.3 | no |
| STO-06 | Malformed body, missing fields, wrong types | P1 | N W KI | DEV-18 (2), DEV-16 (1) | M3.3 | no |
| STO-07 | GET orders 1 and 10; own order | P1 | R W; T1 local-only read | - | M3.3 | no |
| STO-08 | GET orders 0, 11, -1, non-numeric | P1 | N KI RO | DEV-13 (2), DEV-14 (1) | M3.3 | no |
| STO-09 | Delete an order, then GET | P1 | (smoke only) S W | - | M2.5 (done; no M3 test) | yes |
| STO-10 | Delete twice; non-numeric ID | P2 | N W KI | DEV-14 (1) | M3.3 | no |
| STO-11 | Inventory api_key absent, valid, invalid | P2 | N KI RO | DEV-11 (2) | M3.3 | no |
| STO-12 | Inventory with `Accept: application/xml` → 406 | P3 | N RO | - | M3.3 | no |
| USR-01 | Create a user with all fields, then GET | P1 | R W | - | M3.4 | yes |
| USR-02 | POST /user invalid bodies | P1 | R N W KI | DEV-16 (1) | M3.4 | no |
| USR-03 | createWithArray 1 and 5; invalid bodies | P2 | R N W KI | DEV-28 (2) | M3.4 | no |
| USR-04 | createWithList 1, 5, empty; invalid bodies | P2 | R N W KI | DEV-28 (2) | M3.4 | no |
| USR-05 | GET an existing user | P1 | R W | - | M3.4 | no |
| USR-06 | GET a user that does not exist | P1 | N RO | - | M3.4 | no |
| USR-07 | Special characters in the username | P2 | R W; N RO | - | M3.4 | no |
| USR-08 | Update user fields | P1 | R W | - | M3.4 | no |
| USR-09 | PUT a user that does not exist | P2 | N W KI | DEV-24 (1) | M3.4 | no |
| USR-10 | Delete, then GET; delete twice | P1 | N W | - | M3.4 | yes |
| USR-11 | Log in with valid credentials | P1 | R W KI | DEV-23 (2) | M3.4 | no |
| USR-12 | Log in: wrong password, unknown user, no params | P2 | N W KI; RO | DEV-22 (4) | M3.4 | no |
| USR-13 | Log out after login | P2 | R W; RO | - | M3.4 | no |
| USR-14 | PUT /user malformed or wrong-typed body | P2 | N W KI | DEV-16 (1) | M3.4 | no |
| E2E-01 | User → login → pet → order → inventory → clean up | P1 | E W | - | M3.5 | no |
| E2E-02 | Pet sold out across resources | P2 | E W | - | M3.5 | no |
| NFR-01 | Smoke p95 < 800 ms locally (soft) | P3 | S (session report) | - | M4 | n/a |
| NFR-02 | k6 load smoke, local only (optional) | P3 | none (k6) | - | M4 | n/a |

## Conventions

**C1 Markers.** Positive tests: `regression`. Negative tests: `negative`. Cross-resource flows: `e2e`. M3 never adds
`smoke`. `known_issue("DEV-xx")` (from `petstore.utils.known_issues`) adds the `known_issue` marker, a strict
`xfail(raises=AssertionError)` and the ticket link; apply it to the test, or to one row with
`pytest.param(..., marks=known_issue("DEV-xx").marks)`. **One DEV per test or row** (guide). `deviation_link("DEV-xx")`
is a link only, for a passing test whose DEV says "link, not known_issue" (DEV-01..10, 13 for random order IDs, 26).
`writes` on every test that uses `pet_factory`, `order_factory`, `user_factory`, `resources` or `cleanup`, or calls
any POST/PUT/DELETE (collection fails otherwise).

**C2 Tests per ID.** One test function, or one parametrised function, per ID, unless the spec names several
(`T1`, `T2`, …: different fixtures, markers, read-only vs writes, or the DEV-23 split). Every function carries the
same `@allure.id`. Parametrise with the row ids given (`ids=[...]`). `@allure.title` = the spec heading.

**C3 Check order.** `assert result.status == <expected>, result` first (for a set: `in (...)`; for "4xx":
`400 <= result.status <= 499`); then `result.validate()`; then the body checks. In a known-issue test the first
assertion is the **spec** behaviour; never assert the actual (buggy) behaviour.

**C4 `validate()` and error bodies (DEV-09).** `validate()` checks the status against the spec plus the override rows
and the body against the schema. For every documented or overridden 4xx it accepts an **empty** body or an
`ApiResponse`; do not assert `code == status`, nor `code`/`type`/`message` values (not in the spec).

**C5 Manual error-body rule** for statuses that are neither documented nor overridden (401/403 in PET-21 and STO-11,
any 4xx from uploadFile in PET-23): do **not** call `validate()` (it raises `UndocumentedResponse`); instead
`if result.text: validate_instance(result.json(), "#/definitions/ApiResponse")`
(`from petstore.utils.schema import validate_instance`). See Q-17.

**C6 Data.** IDs `new_id()`, usernames `new_username()`, names `f"qa_{run_id}_…"`, uniqueness via
`secrets.token_hex(4)`; never Faker for a value that must differ (pytest-randomly reseeds Faker per test). **Invalid
pets** (DEV-17) never carry `available`, `pending` or `sold`: no status, or `f"qa_{run_id}_bogus"`. Bodies the models
refuse are plain mappings or `str` (sent as-is).

**C7 Shared collections** (findByStatus, findByTags, inventory): assert our own data's presence/absence and per-item
rules, **never counts**. Only exception: STO-02 (`local_only` marker, `WORKERS=1` guard, exact before/after rule).

**C8 One worker (DEV-27).** M3 suites run with `WORKERS=1`. No spec depends on parallel execution, and every test
stays parallel-safe (own data, no shared IDs). A 500 on a collection read is never retried (rule 4) and is not a
known issue (intermittent).

**C9 Cleanup first.** Register every resource a call **may** create before the call, including calls the spec says
must be rejected (DEV-15, 17, 18, 24 store them anyway). A server-generated id is registered right after the
response, before any assertion.

**C10 Public.** `writes` tests are skipped on `public` at collection. Read-only tests that are meaningful for the M5
public monitor: PET-12, PET-15, PET-16, PET-26, STO-01 (smoke), STO-08, STO-11, STO-12, USR-06, USR-07 T2, USR-12 T2,
USR-13 T2. STO-07 T1 is read-only but local only (seed data). Known-issue rows xfail there too (DEV-11, 13, 14, 19, 22
were confirmed on public).

**C11 DEV-14 rows** assert `status == 400` (or 405 for PET-27, Q-09), then `validate()`, then
`"Exception" not in result.text`, all in the same known-issue test.

**C12 XML.** Send a `Pet` model with `content_type=XML`; ask for XML with `accept=XML` (`from petstore.client import
XML`). `validate()` and `parse()` decode by Content-Type; compare parsed values, never element names (DEV-10).

**C13 Strict xfail.** When a DEV is fixed, the spec assertion passes and the strict xfail fails the run (XPASS): the
intended signal. Since M3.1b (Q-17), `UndocumentedResponse` is **not** an `AssertionError`: if a fix answers a status with no
documented or override entry, the known-issue test **fails** instead of xfailing. So in a known-issue test, assert
the status first, then call `validate()`.

**C14 Smoke-covered rows.** Rows marked "smoke: do not re-implement" exist in `tests/smoke/`; the implementer adds only
the other rows, in `tests/<resource>/`.

**C15 Unprobed rows.** Rows marked "not probed" follow the spec. If the first local run disagrees, the implementer
stops and reports the request and response (a new deviation needs the owner and a DEV entry, rule 7); it never marks
a row known_issue with a DEV that does not describe the behaviour.

### Constants (`K.*`)

Import them with `from petstore.data.constants import K` (moved there in M3.4b from `tests/pet/`).

| Name | Value |
| --- | --- |
| `K.INT64_MAX` | `9223372036854775807` |
| `K.INT64_MAX_PLUS_1` | `9223372036854775808` |
| `K.INT64_OVERFLOW_20` | `99999999999999999999` (the evidence value) |
| `K.INT32_MAX` | `2147483647` |
| `K.INT32_MAX_PLUS_1` | `2147483648` |
| `K.PNG_1X1` | `base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")` (1×1 PNG) |
| `K.JPEG_1X1` | bytes of `src/petstore/data/assets/pixel.jpg`: any baseline 1×1 JPEG ≤ 1 KB (starts `FF D8 FF`, ends `FF D9`), committed by M3.2 |

Path IDs may be passed as `int` or `str`; body IDs above int64 are Python ints in a mapping (`json.dumps` writes them
as JSON numbers).

## Proposed catalogue changes (not applied; owner decides at G3)

| # | Change | Reason |
| --- | --- | --- |
| P-01 | Keep NEW-USR-1/3 dropped; exercise DEV-26 as passing rows USR-07 T2 `whitespace-only` (GET → 404) and USR-10 `whitespace-only` (DELETE → 404), both `deviation_link("DEV-26")`; change DEV-26's scenario IDs from NEW-USR-1/3 to USR-07, USR-10. The two matrix 400 rows stay GAP. | DEV-26 lists dropped IDs; the 404 behaviour is now asserted somewhere. |
| P-02 | New **STO-12**: GET /store/inventory with `Accept: application/xml` → 406 (getInventory produces JSON only). Negative, P3, read-only. Needs an override row (406, citing DEV-09) approved first. | Seen at G2 (M2.6 OQ 4, `xml-responses-local.txt`); correct but undocumented, so no test can `validate()` it today. |
| P-03 | PET-25 Expected: "405 per spec; known_issue DEV-17 (missing fields, bogus status), DEV-16 (wrong-typed field)". Add PET-25 and STO-05 to DEV-16's scenario IDs. | One DEV per row: a wrong-typed field is the 500 of DEV-16, not DEV-17. STO-05's int32 overflow row is DEV-16 too. |
| P-04 | STO-07: IDs 1 and 10 read the image's seed orders (local-only read rows, T1) plus an own-order row (T2). Alternative: drop the seed rows and keep T2 only. | Rule 5 (tests create their data) vs the catalogue's boundary IDs, which only seed orders can satisfy (tests never create orders 1..10). |
| P-05 | USR-02 Expected: "malformed and wrong types → 4xx (400), text/plain → 415; missing optional fields → 200 (User has no required fields); never 500". Never send a body without `username`. | The spec has no required User fields (M1.4); `{}` creates an undeletable user. |
| P-06 | PET-13, STO-01, STO-09: "smoke only" (no M3 test). | The smoke test covers each one's only variant; PET-13 is P3 (deprecated, smoke only). |
| P-07 | Scenario text of PET-05, PET-25, STO-06, USR-02, USR-03, USR-04, USR-14 adds "wrong Content-Type → 415"; add these IDs to DEV-09's scenario IDs. | Brief point 6; the 415 override rows (M2.6) now have scenarios. |
| P-08 | USR-03 / USR-04 scenario text adds "malformed JSON, object instead of array, non-JSON body". | DEV-28 rows and the DEV-09 400 rows (M2.6 OQ 3). |
| P-09 | USR-07 Expected: "a created user is returned by its name (200); an unknown name → 404". | "Correct user or 404" is ambiguous for a user the test created. |
| P-10 | PET-16 Expected: "0, -1, int64 max → 404; non-numeric, overflow → 400 (known_issue DEV-14)". STO-08 Expected: "0, -1 → 400 (known_issue DEV-13); 11 → 404; non-numeric → 400 (known_issue DEV-14)". | The spec has no minimum on petId; DEV-13's test impact fixes 11 → 404. |
| P-11 | PET-27 non-numeric petId row expects **405** (the only documented error of updatePetWithForm); align DEV-14's "Test impact" ("assert 400") for that operation. | Spec vs DEV text conflict (Q-09). |

## Open questions for G3

- **Q-01** Unprobed rows (C15) in PET-01, 03, 09, 16, 17, 22, 25, 28, STO-04, 05, 10, USR-01, 07, 12: accept that
  M3.x records their first-run responses under `docs/evidence/M3.x/` and stops on any disagreement?
- **Q-02** STO-02 is kept local-only and single-worker with runtime `pytest.skip` guards (`settings.name`,
  `PYTEST_XDIST_WORKER_COUNT`) because no `local_only` marker exists (G2 F17 deferred it to this brief) and
  implementers cannot edit `src/`. Accept, or add a `local_only` marker in the framework first?
- **Q-03** PET-01 `no-id`: a body with `id` omitted was not probed (only `"id": null`).
- **Q-04** PET-03 `xml-in-json-out` not probed.
- **Q-05** PET-05 `name-int-photourls-string` sends two wrong types (the evidence body); split it after a probe?
- **Q-06** Overflow rows assigned by DEV description, not probed with that exact value: PET-09/16/28
  `int64-max-plus-1`, PET-16 `int64-max` (expects 404), PET-28 `overflow-20-digits` on DELETE, STO-05
  `int32-max-plus-1` (DEV-16, provisional) and `int32-max` (expects 200).
- **Q-07** PET-17 transitions other than available → sold, and single-field form updates, not probed.
- **Q-08** PET-21: deletePet's spec security is `petstore_auth` (OAuth2); `api_key` is only an optional header. The
  decision table follows DEV-11's test impact (valid key → 200), but per spec any call without an OAuth2 token should
  be rejected, valid key or not. Confirm the table.
- **Q-09** PET-27 `petid-non-numeric`: spec 405 (only documented error) vs DEV-14 "assert 400". The spec is used (P-11).
- **Q-10** STO-04: only `…000Z` was probed; the other shipDate forms and `complete: true` were not.
- **Q-11** STO-05/06: `Order` has no `minimum` on quantity and no `required` list, so 400 for quantity 0/-1 and for
  `{"id"}` rests on DEV-18 (owner-approved product defect), not on a schema rule. Confirm; quantity 0 not probed.
- **Q-12** USR-01 `username-only` probed only with an `id`.
- **Q-13** USR-07 T1: creating and reading users with special characters was never probed; rows may reveal new
  deviations.
- **Q-14** USR-08: what PUT with a different `username` in the body should do is not in the spec; not specified.
- **Q-15** DEV-23 split: USR-13 T1 and E2E-01 skip `validate()` on login (with the comment and link) but do **not**
  repeat the login-body known-issue test, which exists once (USR-11 T2) for the identical request. Confirm, or add a
  known-issue test under each ID.
- **Q-16** NFR-01 is a session report, not a test item; the collection rule (one `@allure.id` per item) and coverage
  need an M4 design decision.
- **Q-17** Framework (M4 or later): 401/403 and uploadFile 4xx have no override rows (C5 workaround), and a DEV fixed
  with an undocumented status keeps xfailing via `UndocumentedResponse` (C13). Options: pre-approved override rows
  for the spec-expected statuses, or a known-issue variant that fails on `UndocumentedResponse`.
- **Q-18** PET-11: the spec's description says "comma separated strings" while `collectionFormat` is `multi`; the
  client sends `multi` (G1). No csv row is specified (csv gives the union today, E: PET-11-multistatus-local).

## G3 decisions (owner, 2026-12-05)

- **P-01..P-11 accepted** as written (P-04 with the seed-order rows; P-02 with a 406 override row citing DEV-09).
  Applied by the lead to the catalogue, `docs/known-deviations.md` and `docs/traceability-matrix.md`.
- **Q-01, Q-06, Q-11:** accepted. Unprobed rows follow the spec; the implementer saves first-run evidence under
  `docs/evidence/M3.x/` and stops and reports on any disagreement (C15).
- **Q-02:** a `local_only` marker (M3.1b) replaces the `settings.name` guards in STO-02 and STO-07 T1. STO-02 keeps
  its worker-count guard.
- **Q-08:** keep the DEV-11 table; the OAuth2 note stays in PET-21.
- **Q-09:** PET-27 asserts the spec's 405 (P-11).
- **Q-15:** no extra login-body known-issue tests; USR-11 T2 covers it once.
- **Q-16:** NFR-01's design is settled in M4.
- **Q-17:** fixed in the framework (M3.1b): `UndocumentedResponse` is no longer an `AssertionError` (C13). No
  401/403 or uploadFile 4xx rows; C5 stays.
- **Q-18:** keep `multi` (DEV-20, G1).
- Other questions (Q-03..Q-05, Q-07, Q-10, Q-12..Q-14): the spec writer's suggestion stands; unprobed rows are
  covered by the Q-01 rule.

## Status

- **IDs specified: 58/58.** 53 get M3 tests (PET 27, STO 10, USR 14, E2E 2; STO-12 added at G3); 3 are fully covered by existing smoke
  tests (PET-13, STO-01, STO-09; P-06); NFR-01 and NFR-02 are specified for M4.
- **Counts by marker (IDs whose specified tests carry it; smoke = existing tests plus NFR-01):**

  | Marker | IDs |
  | --- | --- |
  | `smoke` | 11 (10 existing + NFR-01 in M4) |
  | `regression` | 26 |
  | `negative` | 30 |
  | `e2e` | 2 |
  | `known_issue` | 25 IDs, 64 rows/tests |
  | `writes` | 45 IDs with an M3 write test (+ PET-13, STO-09 smoke) |
  | read-only | 13 IDs with a read-only test (12 public-meaningful, C10; STO-07 T1 local only) |

- **known_issue rows/tests by DEV (64 in total, 15 DEVs):**

  | DEV | Rows | IDs |
  | --- | --- | --- |
  | DEV-11 | 4 | PET-21 (2), STO-11 (2) |
  | DEV-13 | 2 | STO-08 |
  | DEV-14 | 9 | PET-16 (3), PET-27 (1), PET-28 (3), STO-08 (1), STO-10 (1) |
  | DEV-15 | 1 | PET-08 |
  | DEV-16 | 11 | PET-05 (3), PET-09 (3), PET-25 (1), STO-05 (1), STO-06 (1), USR-02 (1), USR-14 (1) |
  | DEV-17 | 8 | PET-04 (3), PET-05 (1), PET-25 (3), PET-27 (1) |
  | DEV-18 | 4 | STO-05 (2), STO-06 (2) |
  | DEV-19 | 3 | PET-12 |
  | DEV-20 | 5 | PET-11 |
  | DEV-21 | 2 | PET-26 |
  | DEV-22 | 4 | USR-12 |
  | DEV-23 | 2 | USR-11 (T2, T3) |
  | DEV-24 | 1 | USR-09 |
  | DEV-25 | 4 | PET-23 |
  | DEV-28 | 4 | USR-03 (2), USR-04 (2) |

  Link-only (`deviation_link`): DEV-01, 02, 03, 04, 05, 06, 07, 08, 09, 10, 13, 23, 26. No test for DEV-12 (docs only)
  or DEV-27 (handled by `WORKERS=1`, C8).
- **Open questions:** Q-01 .. Q-18 above; proposed catalogue changes P-01 .. P-11.
