# Test cases: Store (STO-01 .. STO-12)

Implemented in **M3.3** (`tests/store/`). Read `docs/test-cases/README.md` first (conventions C1..C15, constants
`K.*`). Client: `api.store.*` (`src/petstore/client/store.py`); orders are built with
`build_order(pet_id, **overrides)` (random id, quantity 1..5, `ship_date` = now UTC with millisecond precision,
`status=placed`, `complete=False`).

DEV-13 (owner, G1): there is **no** client- or request-side range check of `orderId`; tests use random 64-bit order
IDs, which the spec's `maximum: 10` would reject.

---

## STO-01: Inventory response schema

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Contract | `smoke` (existing test); read-only | `api` | yes: `test_get_inventory` covers the only variant |

`get_inventory()` → 200, `validate()` (object whose values are int32). Fully covered by the smoke test; **M3.3 adds no
test.** The `Accept: application/xml` → 406 variant is a proposed new scenario (README P-02), not part of STO-01 until
approved. Public: meaningful (the smoke test runs there; E: Q7-public).

---

## STO-02: Inventory `sold` count rises after a pet is set to sold (local only)

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Round-trip | `regression`, `writes`; `deviation_link("DEV-02")` | `api`, `pet_factory`, `settings` | no |

This is the **only** spec that asserts a count on a shared collection (C7), so it carries two guards:

1. `@pytest.mark.local_only` (M3.1b, G3 Q-02): skipped on every environment except `local`.
2. At the start of the test body, `if os.environ.get("PYTEST_XDIST_WORKER_COUNT", "1") != "1": pytest.skip("STO-02 needs WORKERS=1 (DEV-27, exact counts)")`.

With one worker, tests run one at a time in random order and each test's cleanup finishes in its own teardown, so
**no other test writes between steps 2 and 4**. The rule below is therefore exact, not a lower bound.

- **Given** `pet = pet_factory()` (status `available`) — created **before** the first inventory read.
- **When / Then**, in order:
  1. (Given above.)
  2. `before = api.store.get_inventory()` → `status == 200`, `validate()`, `parse()` → `dict[str, int]`.
  3. `api.pet.update_pet(pet.model_copy(update={"status": PetStatus.sold}))` → `status == 200`, `validate()`.
  4. `after = api.store.get_inventory()` → `status == 200`, `validate()`, `parse()`.
  5. `after.get("sold", 0) == before.get("sold", 0) + 1` **and**
     `after.get("available", 0) == before.get("available", 0) - 1`.

E: Q7-local (inventory counts the pets by status), Q2-local (PUT /pet 200).

---

## STO-03: Place an order with each status

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Equivalence partitioning | `regression`, `writes` | `api`, `pet_factory`, `cleanup` | yes: `test_place_order[placed]` covers row `placed` |

- **Given** `pet = pet_factory()`; `order = build_order(pet.id, status=<row>)`; `cleanup.register_order(order.id)`.
- **When** `api.store.place_order(order)`, then `api.store.get_order_by_id(order.id)`.
- **Then** POST: `status == 200`, `validate()`, `parse() == order`. GET: `status == 200`, `validate()`, `parse() == order`.

| Row | status | Expected | DEV |
| --- | --- | --- | --- |
| `placed` | `placed` | 200, `== order` | none (smoke: **do not re-implement**; the smoke test has no GET) |
| `approved` | `approved` | 200, `== order`; GET `== order` | link DEV-13 (random order id > 10) |
| `delivered` | `delivered` | same | link DEV-13 |

E: Q6-local (place and GET an order with a random 64-bit id).

---

## STO-04: shipDate formats × complete (pairwise)

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Pairwise | `regression`, `writes` | `api`, `pet_factory`, `cleanup` | no |

Two factors: shipDate format (4 levels) × complete (2 levels). With two factors, pairwise coverage is the full
product: 8 rows.

- **Given** `pet = pet_factory()`; `order_id = new_id()`; `cleanup.register_order(order_id)`; a **mapping** body
  (so the exact shipDate text is sent): `{"id": order_id, "petId": pet.id, "quantity": 1, "status": "placed",
  "complete": <row>, "shipDate": <row>}` (key omitted for `absent`).
- **When** `api.store.place_order(body)`, then `api.store.get_order_by_id(order_id)`.
- **Then** both: `status == 200`; `validate()` (the validator checks `shipDate` is RFC 3339 date-time);
  `o = parse()`; `o.complete == <row>`; `o.ship_date` equals the sent **instant** (compare aware datetimes:
  `datetime.fromisoformat(sent.replace("Z", "+00:00"))`; the server may re-render the offset, e.g. `Z` →
  `+00:00`); for `absent`, `o.ship_date is None`.

| Row | shipDate sent | complete | Expected | Evidence |
| --- | --- | --- | --- | --- |
| `z-millis-false` | `"2026-12-02T10:00:00.000Z"` | `false` | 200; instant 2026-12-02T10:00:00Z | Q6-local (returned `+00:00`) |
| `z-millis-true` | `"2026-12-02T10:00:00.000Z"` | `true` | same | not probed |
| `z-seconds-false` | `"2026-12-02T10:00:00Z"` | `false` | same instant | not probed |
| `z-seconds-true` | `"2026-12-02T10:00:00Z"` | `true` | same instant | not probed |
| `offset-false` | `"2026-12-02T12:00:00.000+02:00"` | `false` | instant 2026-12-02T10:00:00Z | not probed |
| `offset-true` | `"2026-12-02T12:00:00.000+02:00"` | `true` | same | not probed |
| `absent-false` | (key omitted) | `false` | 200; `ship_date is None` | STO-05-06 (`{"id"}` only → no shipDate) |
| `absent-true` | (key omitted) | `true` | same | not probed |

No DEV. Unprobed rows follow the spec (`format: date-time`, `complete: boolean`); see Q-10.

---

## STO-05: Order quantity 0, negative, overflow

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Boundary values | `negative`, `writes` (invalid rows); `regression` for the valid boundary row; per-row DEV | `api`, `pet_factory`, `cleanup` | no |

Spec: `400 Invalid Order`. **Note:** `Order.quantity` is `integer int32` with no `minimum`, so 0 and negatives are
schema-valid; the 400 for them rests on the catalogue and DEV-18 (owner-approved product defect "quantity ... not
validated"). Owner to confirm at G3 (Q-11). int32 overflow violates the format.

- **Given** `pet = pet_factory()`; `order_id = new_id()`; `cleanup.register_order(order_id)` before the call
  (DEV-18: invalid orders are stored).
- **When** `api.store.place_order({"id": order_id, "petId": pet.id, "quantity": <row>, "status": "placed", "complete": False})`.
- **Then** as in the table; `validate()` after the status assertion.

Split into two test functions (C2): `test_place_order_quantity_valid_boundary` (`regression`, row `int32-max`) and
`test_place_order_quantity_invalid` (`negative`, the other rows).

| Row | quantity | Spec | Actual | DEV |
| --- | --- | --- | --- | --- |
| `zero` | `0` | 400 | not probed (Q-11) | `known_issue("DEV-18")` |
| `minus-one` | `-1` | 400 | 200, stored (probed with -5) | `known_issue("DEV-18")` |
| `int32-max` | `K.INT32_MAX` (2147483647) | **200**, `parse().quantity == K.INT32_MAX` | not probed | none |
| `int32-max-plus-1` | `K.INT32_MAX_PLUS_1` (2147483648) | 400 | not probed; DEV-16 covers numeric overflow (500) | `known_issue("DEV-16")` (Q-06) |

E: STO-05-06-order-invalid-local (`quantity: -5` → 200 stored).

---

## STO-06: Place an order with a malformed body, missing fields, wrong types or the wrong Content-Type

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Negative | `negative`, `writes`; per-row DEV | `api`, `cleanup`, `run_id` | no |

Spec: `400 Invalid Order`. **Note:** `Order` has no `required` list; the 400 for missing fields rests on DEV-18
(Q-11). For every row with an `id`, `cleanup.register_order(id)` before the call.

- **When** `api.store.place_order(body, content_type=<row>)` (`str` bodies are sent as-is).
- **Then** (spec) `status == <row>`; `validate()`.

| Row | Body (Content-Type JSON unless stated) | Spec | Actual | DEV |
| --- | --- | --- | --- | --- |
| `malformed` | `f'{{"id": {order_id},'` (truncated) | 400 | 400 `bad input` | none (passes) |
| `only-id` | `{"id": order_id}` | 400 | 200, stored with petId 0, quantity 0 | `known_issue("DEV-18")` |
| `status-bogus` | `{"id": order_id, "petId": new_id(), "quantity": 1, "status": f"qa_{run_id}_bogus"}` | 400 | 200, stored | `known_issue("DEV-18")` |
| `quantity-string` | `{"id": order_id, "petId": new_id(), "quantity": "many"}` | 400 | 500 | `known_issue("DEV-16")` |
| `text-plain` | a valid order JSON (`build_order(new_id())`), `content_type="text/plain"` | **415** | 415 (Jersey `MessageException` in `message`) | none (passes; override DEV-09, link DEV-09) |

No row sends `{}`: it would store an order with id 0 (DEV-18 defaults) that other tests could see. E:
STO-05-06-order-invalid-local, M2.6/415-text-plain-local.

---

## STO-07: GET orders at the valid ID boundaries 1 and 10, and an order the test created

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Boundary values | see the two functions below | | no |

Spec: `orderId` `minimum: 1, maximum: 10` → 200 when the order exists. IDs 1 and 10 exist only as the image's
**seed orders**; tests never create orders with those IDs (rule 5: random IDs). So:

**T1 `test_get_seed_order_at_boundary`** (`regression`; read-only; **local only**: `@pytest.mark.local_only`, because seed orders 1 and 10 exist only in the local image).
- **When** `api.store.get_order_by_id(<row>)`. **Then** `status == 200`; `validate()`; `parse().id == <row>`.

| Row | orderId | Expected | DEV |
| --- | --- | --- | --- |
| `min-1` | `1` | 200, `id == 1` | none |
| `max-10` | `10` | 200, `id == 10` | none |

**T2 `test_get_own_order`** (`regression`, `writes`; `deviation_link("DEV-13")`; fixtures `api`, `order_factory`).
- **Given** `order = order_factory()` (random 64-bit id, outside the documented range).
- **When** `api.store.get_order_by_id(order.id)`. **Then** `status == 200`; `validate()`; `parse() == order`.

E: Q6-local (1 and 10 → 200; a created random-id order → 200). See P-04 (seed dependency).

---

## STO-08: GET /store/order/{orderId} with IDs 0, 11, -1 and non-numeric

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Boundary values | `negative`; **read-only**; per-row DEV | `api` | no |

Spec: outside 1..10 → `400 Invalid ID supplied`. DEV-13 test impact (binding): 0 and -1 assert 400 (known_issue);
**11 → 404** when no such order exists (accepted). Non-numeric → DEV-14.

- **When** `api.store.get_order_by_id(<row>)`. **Then** as in the table; `validate()` after the status assertion.

| Row | orderId | Expected | Actual | DEV |
| --- | --- | --- | --- | --- |
| `zero` | `0` | 400 | 404 `Order not found` | `known_issue("DEV-13")` |
| `minus-one` | `-1` | 400 | 404 | `known_issue("DEV-13")` |
| `eleven` | `11` | 404 (no order 11 exists: tests use random IDs) | 404 | none (passes; link DEV-13) |
| `non-numeric` | `"abc"` | 400; `"Exception" not in result.text` | 404 `NumberFormatException` | `known_issue("DEV-14")` |

Public: meaningful (E: Q6-public, 11 → 404). E: Q6-local.

---

## STO-09: Delete an order, then GET it

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | State transitions | `smoke`, `writes`; `deviation_link("DEV-05")` (existing test) | `api`, `order_factory` | yes: `test_delete_order_then_get` covers the only variant |

`order_factory()` → `delete_order(order.id)` → 200 + ApiResponse (DEV-05) → `get_order_by_id` → 404. Fully covered by
the smoke test; **M3.3 adds no test.** Delete twice is STO-10.

---

## STO-10: Delete an order twice; delete with a non-numeric ID

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Error guessing | `negative`, `writes`; per-row DEV | `api`, `order_factory` | no |

| Row | Steps | Expected (spec) | Actual | DEV |
| --- | --- | --- | --- | --- |
| `twice` | `order = order_factory()`; `delete_order(order.id)` → 200, `validate()`; `delete_order(order.id)` | second: 404, `validate()` | 404 `Order Not Found` | none (passes; link DEV-05) |
| `never-existed` | `delete_order(new_id())` | 404, `validate()` | not probed separately (same path as `twice`) | none |
| `non-numeric` | `delete_order("abc")` | 400, `validate()`, `"Exception" not in result.text` | 404 `NumberFormatException` | `known_issue("DEV-14")` |

E: STO-09-10-delete-order-local.

---

## STO-11: GET /store/inventory with the api_key header absent, valid, invalid

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Decision table | `negative`; **read-only**; per-row DEV | `api`, `settings` | no |

Spec: getInventory security is `api_key` (header). Decision table per DEV-11 (binding): absent or invalid →
rejected with **401 or 403**; valid → 200. 401/403 are undocumented with no override row, so rejection rows use the
C5 manual error-body rule instead of `validate()`.

- **When** `api.store.get_inventory(api_key=<row>)` (`DEFAULT` sends `settings.api_key`; `None` omits the header).
- **Then** as in the table.

| Row | api_key | Expected | Actual | DEV |
| --- | --- | --- | --- | --- |
| `absent` | `None` | `status in (401, 403)`; C5 body rule | 200 | `known_issue("DEV-11")` |
| `invalid` | `"wrong-key"` | same | 200 | `known_issue("DEV-11")` |
| `valid` | `settings.api_key` (`special-key`) | 200; `validate()` | 200 | none (passes) |

Public: meaningful (E: Q7-public, no key → 200). E: Q7-local.

## STO-12: GET /store/inventory with `Accept: application/xml` → 406 (added at G3, P-02)

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P3 | Negative (content negotiation) | `negative`; **read-only** | `api` | no |

getInventory `produces` only `application/json`, so a request that accepts only XML must be refused with 406. The 406
is undocumented and accepted under DEV-09 by the override row added in M3.1b (evidence
`docs/evidence/M2.6/xml-responses-local.txt`: `406`, XML body `<apiResponse><type>unknown</type></apiResponse>`).

- **When** `api.store.get_inventory(accept=XML)` (`from petstore.client import XML`).
- **Then** `status == 406`, then `validate()` (decodes the XML body by Content-Type; an empty body is also accepted).
  Do not assert `type` or `message` values (C4).

No variants. Public: meaningful (read-only), not probed on public; if the first public run differs, report it (C15).
