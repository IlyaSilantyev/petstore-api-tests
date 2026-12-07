# Test cases: end-to-end and non-functional (E2E-01, E2E-02, NFR-01, NFR-02)

E2E-01 and E2E-02 are implemented in **M3.5** (`tests/e2e/`). NFR-01's session-wide timing collector and NFR-02 are
implemented in **M4**, not M3.5 (brief point 9; G2 deferral F17). Read `docs/test-cases/README.md` first
(conventions C1..C15).

Each E2E step is an assertion of the flow under test, so the steps call the client directly (not the factories) and
register every resource with `cleanup` **before** the call that creates it; the `cleanup` fixture still deletes
everything if a step fails.

---

## E2E-01: Create user → log in → create pet → place order → check inventory → clean up

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | State transitions | `e2e`, `writes`; `deviation_link` DEV-01, DEV-04, DEV-05, DEV-07, DEV-08, DEV-13, DEV-23 | `api`, `cleanup` | no |

DEV-23 split (brief point 1): the login response is **not** validated here (guide comment); the body mismatch is
asserted once, by USR-11 T2 (Q-15).

Steps (each **Then** must hold before the next step runs):

1. **Create user.** `user = build_user()`; `cleanup.register_user(user.username)`; `create_user(user)` → 200,
   `validate()`. `get_user_by_name(user.username)` → 200, `validate()`, `parse() == user`.
2. **Log in.** `login = login_user(user.username, user.password)` → 200; `X-Rate-Limit` present and `int(...) > 0`;
   `X-Expires-After` non-empty. No `validate()` on the login response (DEV-23 comment).
3. **Create pet.** `pet = build_pet(status=PetStatus.available)`; `cleanup.register_pet(pet.id)`; `add_pet(pet)` →
   200, `validate()`, `parse() == pet`.
4. **Place order.** `order = build_order(pet.id, status=OrderStatus.placed)`; `cleanup.register_order(order.id)`;
   `place_order(order)` → 200, `validate()`, `parse() == order`. `get_order_by_id(order.id)` → 200, `validate()`,
   `parse() == order` (random id > 10, DEV-13).
5. **Check inventory.** `get_inventory()` → 200, `validate()`; `inv.get("available", 0) >= 1` (our pet is available;
   a presence rule, not a count, C7). Do not assert that the order changed the pet's status: the spec does not say
   it does.
6. **Clean up (asserted).** In order: `delete_order(order.id)` → 200, `validate()`; `get_order_by_id` → 404.
   `delete_pet(pet.id)` → 200, `validate()`; `get_pet_by_id` → 404. `logout_user()` → 200, `validate()`.
   `delete_user(user.username)` → 200, `validate()`; `get_user_by_name` → 404. (The `cleanup` fixture then finds
   them gone: 404 counts as already deleted.)

Evidence: every step's status and body shape is in Q1-local, Q2-user-local, Q3-local, Q6-local, Q7-local,
STO-09-10-delete-order-local, PET-19-20-delete-local, USR-13-logout-local.

---

## E2E-02: Pet sold out: order placed → pet set to sold → findByStatus=sold includes the pet

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | State transitions | `e2e`, `writes`; `deviation_link("DEV-02")` | `api`, `pet_factory`, `cleanup` | no |

Every findByStatus call sends **one** status (DEV-20 does not apply).

1. **Given** `pet = pet_factory(status=PetStatus.available)`.
2. `order = build_order(pet.id, status=OrderStatus.placed)`; `cleanup.register_order(order.id)`; `place_order(order)`
   → 200, `validate()`, `parse() == order`.
3. `sold = pet.model_copy(update={"status": PetStatus.sold})`; `update_pet(sold)` → 200, `validate()`,
   `parse() == sold`.
4. `find_pets_by_status("sold")` → 200, `validate()`; every item `sold`; `sold in found`.
5. `find_pets_by_status("available")` → 200, `validate()`; `pet.id not in {p.id for p in found}`.
6. `get_order_by_id(order.id)` → 200, `validate()`, `parse() == order` (the order is unaffected by the pet's status).

Evidence: Q2-local, Q6-local, PET-11-multistatus-local.

---

## NFR-01: Response time of the smoke suite: p95 under 800 ms locally (soft)

| Priority | Technique | Markers | Implemented in | Smoke test |
| --- | --- | --- | --- | --- |
| P3 | Soft assertion | `smoke` (it measures the smoke run) | **M4** (session-wide timing collector) | n/a |

Requirements (implemented in M4.3, `src/petstore/utils/nfr.py`):
- **Population:** the elapsed time of every request sent by a test's **own** calls during a run selected with
  `-m smoke` (the 10 smoke tests); factory (setup) and cleanup calls are excluded, as coverage does (G2 decision C6
  and C5). The time is the one `BaseClient._record` already measures (`perf_counter` around `send`); a retried
  attempt (502/503/504) counts as its own sample.
- **Statistic:** p95 by the nearest-rank method over all samples of the session (all xdist workers merged).
- **Threshold:** p95 < **800 ms**, `ENV=local` only; on any other environment the check is reported as "not
  applicable".
- **Soft:** a breach never fails the run. It is reported as a warning in the terminal summary and an Allure
  attachment `NFR-01 response times` (sample count, p50, p95, max, the five slowest requests as
  `METHOD path-template -> status (ms)`), and recorded so the trend can be read across runs.
- **Minimum sample:** fewer than 10 samples → report "insufficient samples", no verdict (lowered from 20 at G4,
  M4.5).
- The report carries `NFR-01` as its ID so the coverage and traceability tools can find it; how that fits the
  collection rule (one `@allure.id` per **test item**) is an M4 design point (Q-16).

---

## NFR-02: Optional k6 load smoke: 5 virtual users for 1 minute (local only)

| Priority | Technique | Markers | Implemented in | Smoke test |
| --- | --- | --- | --- | --- |
| P3 | Load smoke | none (not pytest) | **M4**, optional | n/a |

Requirements (implemented in M4.4, `perf/k6/`):
- **Target:** `local` only; the script refuses any other base URL (CLAUDE.md rule 2: never load-test the public site).
- **Load:** 5 VUs, 60 s, no ramp; think time 0.
- **Requests (read-only mix):** `GET /pet/{id}` and `GET /store/order/{id}` for one pet and one order created in k6
  `setup()` (random 64-bit IDs, `qa_<RUN_ID>_` name) and deleted in `teardown()`; `GET /store/inventory`;
  `GET /pet/findByStatus?status=available`. **No writes during the load phase:** concurrent pet writes make
  collection reads return 500 (DEV-27), which would break the 0 % error target for a known reason.
- **Thresholds (load phase only, `{phase:load}`; G4, M4.5):** `http_req_failed` rate == 0; `http_req_duration`
  p(95) < 500 ms; plus `http_reqs` count > 0 so an empty load phase cannot pass. Setup and teardown requests are
  reported, never gated. A breach fails the k6 run but the job is non-gating until the owner decides otherwise.
- **Output:** `reports/k6/summary.json` (uploaded as a CI artifact) and `reports/k6/summary.md` (written to the
  job summary). Not in the Allure report.
