# Test cases: Pet (PET-01 .. PET-28)

Implemented in **M3.2** (`tests/pet/`). Read `docs/test-cases/README.md` first: the conventions (C1..C15), the
shared constants (`K.*`) and the check order are defined there and used below without repeating them.

Spec: `openapi/swagger.json` 1.0.9. Client: `api.pet.*` (`src/petstore/client/pet.py`). "E:" = evidence file under
`docs/evidence/`. "Not probed" = no evidence exists; see the README's open questions.

---

## PET-01: Create a pet with only the required fields (name, photoUrls)

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Equivalence partitioning | `regression`, `writes`; `deviation_link("DEV-01")` | `api`, `cleanup`, `run_id` | yes: `test_create_pet_with_required_fields` covers row `with-id` |

Spec: POST /pet (addPet) documents only 405; the server answers 200 + Pet (DEV-01, link only, override row DEV-01).

- **Given** a body built with `build_pet(category=None, tags=None, status=None, **row overrides)`; for rows that
  send an `id`, `cleanup.register_pet(id)` **before** the call.
- **When** `api.pet.add_pet(body)` (JSON, default `Accept`).
- **Then** `status == 200`; `validate()`; `created = parse()`; `created.name == body.name`,
  `created.photo_urls == body.photo_urls`; `created.category is None` and `created.status is None`;
  `created.tags in (None, [])` (the server adds `"tags": []`, E: Q1-local).

| Row | Input (beyond required name `qa_<run_id>_<faker first name>`) | Expected status | Expected body | DEV |
| --- | --- | --- | --- | --- |
| `with-id` | `id = new_id()`, `photoUrls` = 1 URL | 200 | as above, `created.id == id` | link DEV-01 (smoke: **do not re-implement**) |
| `no-id` | `id=None` (field omitted), `photoUrls` = 1 URL | 200 | `created.id` is an int > 0 (server-generated); `cleanup.register_pet(created.id)` right after the response, **before** any assertion | link DEV-01 |
| `photo-urls-empty` | `id = new_id()`, `photoUrls = []` | 200 | `created.photo_urls == []` | link DEV-01 |
| `photo-urls-three` | `id = new_id()`, `photoUrls` = 3 distinct `https://example.com/qa/<n>.png` | 200 | `created.photo_urls` equal, same order | link DEV-01 |

Evidence: Q1-local (with id), M2.6/415-text-plain-local setup (`photoUrls: []` → 200). `no-id`: E: Q5-local
(`"id": null` → 200 with a generated id); a body with `id` omitted was not probed (open question Q-03).

---

## PET-02: Create a pet with every field, then GET it (round trip)

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Round-trip | `regression`, `writes`; `deviation_link("DEV-01")` | `api`, `cleanup` | no |

- **Given** `pet = build_pet(status=<row status>, tags=<row tags>)` (random id, category, unique tag(s), 1 photo URL);
  `cleanup.register_pet(pet.id)`.
- **When** `api.pet.add_pet(pet)`, then `api.pet.get_pet_by_id(pet.id)`.
- **Then** add: `status == 200`, `validate()`, `parse() == pet` (every field). GET: `status == 200`, `validate()`,
  `parse() == pet`.

| Row | status | tags | Expected | DEV |
| --- | --- | --- | --- | --- |
| `available-1-tag` | `available` | builder default (1 tag) | 200, 200; both bodies `== pet` | link DEV-01 |
| `pending-3-tags` | `pending` | 3 tags `Tag(id=new_id(), name=f"qa_{run_id}_{token_hex(4)}")` | same | link DEV-01 |
| `sold-1-tag` | `sold` | builder default | same | link DEV-01 |

E: Q1-local, PET-17-18-formupdate-local (full pet round trip).

---

## PET-03: Create a pet with an XML body

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Equivalence partitioning (request and response media types) | `regression`, `writes`; `deviation_link("DEV-01")`, `deviation_link("DEV-10")` | `api`, `cleanup` | no |

- **Given** `pet = build_pet()` (all fields, status `available`); `cleanup.register_pet(pet.id)`.
- **When** `api.pet.add_pet(pet, content_type=XML, accept=<row accept>)` (the client serialises the `Pet` model as
  the spec's XML, `pet_to_xml`; `XML` from `petstore.client`), then `api.pet.get_pet_by_id(pet.id, accept=<row accept>)`.
- **Then** each response: `status == 200`; `headers["content-type"]` starts with the row's media type; `validate()`
  (decodes by Content-Type, C12); `parse() == pet`. Compare **parsed values**, never XML element names or order
  (DEV-10: the server writes `<tags><tag>`, and orders elements differently from the request).

| Row | Request Content-Type | Accept | Expected | DEV |
| --- | --- | --- | --- | --- |
| `xml-in-xml-out` | `application/xml` | `application/xml` | 200 XML, `parse() == pet` (add and GET) | links DEV-01, DEV-10 |
| `xml-in-json-out` | `application/xml` | `application/json` | 200 JSON, `parse() == pet` (add and GET) | links DEV-01, DEV-10 |

E: PET-03-xml-local, M2.6/xml-responses-local. `xml-in-json-out` was not probed (Q-04); the spec lists both media
types in `consumes` and `produces`, so 200 JSON is the spec expectation.

---

## PET-04: POST /pet with name or photoUrls missing

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Negative | `negative`, `writes`; every row `known_issue("DEV-17")` | `api`, `cleanup` | no |

Spec: `Pet.required = [name, photoUrls]`; POST /pet → `405 Invalid input`. Actual: 200 and the pet is stored without
the field (DEV-17).

- **Given** `pet_id = new_id()`; `cleanup.register_pet(pet_id)` before the call (the server stores it, DEV-17).
  The body is a **plain mapping** (the model refuses it) with **no `status`** (C6, DEV-17 rule).
- **When** `api.pet.add_pet(body)`.
- **Then** (spec) `status == 405`; `validate()` (documented 405, no schema → C4 error-body rule).

| Row | Body | Spec | Actual | DEV |
| --- | --- | --- | --- | --- |
| `no-name` | `{"id": pet_id, "photoUrls": ["https://example.com/qa/1.png"]}` | 405 | 200, stored without name | `known_issue("DEV-17")` |
| `no-photo-urls` | `{"id": pet_id, "name": f"qa_{run_id}_nophoto"}` | 405 | 200, stored with `photoUrls: []` | `known_issue("DEV-17")` |
| `neither` | `{"id": pet_id}` | 405 | 200 | `known_issue("DEV-17")` |

E: PET-04-local (`{"id", "status": "available"}` → 200; our rows send no status), Q5-local.

---

## PET-05: POST /pet with malformed JSON, wrong types, null values or the wrong Content-Type

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Negative | `negative`, `writes`; per-row DEV below | `api`, `cleanup`, `run_id` | no |

Spec: only `405 Invalid input`. Catalogue: "400 or 405, never 500". Overrides accept 400 and 415 on POST /pet (DEV-01
rows). For every row with a numeric `id`, `cleanup.register_pet(id)` before the call. No row sends a valid `status`.

- **When** `api.pet.add_pet(body, content_type=<row>)` with `body` a `str` (sent as-is) or a mapping.
- **Then** `status in (400, 405)` unless the row says otherwise; `validate()`.

| Row | Body (Content-Type `application/json` unless stated) | Expected (spec) | Actual | DEV |
| --- | --- | --- | --- | --- |
| `malformed` | `f'{{"id": {pet_id}, "name": "qa_{run_id}_bad",'` (truncated) | 400 or 405 | 400 `bad input` | none (passes; link DEV-01) |
| `id-string` | `{"id": "abc", "name": f"qa_{run_id}_bad", "photoUrls": ["u"]}` | 400 or 405 | 500 | `known_issue("DEV-16")` |
| `id-overflow` | `{"id": K.INT64_OVERFLOW_20 (as a JSON number), "name": ..., "photoUrls": ["u"]}` | 400 or 405 | 500 | `known_issue("DEV-16")` |
| `name-int-photourls-string` | `{"id": pet_id, "name": 123, "photoUrls": "notalist"}` | 400 or 405 | 500 | `known_issue("DEV-16")` |
| `all-null` | `{"id": null, "name": null, "photoUrls": null}` | **405** (required fields null) | 200, stored with a generated id | `known_issue("DEV-17")`; if `status == 200`, `cleanup.register_pet(result.json()["id"])` **before** asserting |
| `text-plain` | valid pet JSON (`build_pet(status=None)` dumped) with `content_type="text/plain"` | **415** | 415 `{"code":415,"type":"unknown"}` | none (passes; override DEV-01, link DEV-09) |

`K.INT64_OVERFLOW_20` in a mapping is a Python int (`99999999999999999999`); `json.dumps` writes it as a JSON number.
E: Q5-local (all rows except `text-plain`), PET-04-local and M2.6/415-text-plain-local (`text-plain`).
`name-int-photourls-string` reproduces the evidence body exactly (two wrong types; which one triggers the 500 is not
known, Q-05).

---

## PET-06: Robustness: Unicode, a 10,000-character name, injection strings

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Robustness (error guessing) | `regression`, `writes`; `deviation_link("DEV-01")` | `api`, `cleanup`, `run_id` | no |

Spec: `name` is any string. Catalogue: stored as sent, or rejected cleanly. Evidence: stored as sent, so the
expectation is **stored as sent**.

- **Given** `pet = build_pet(name=<row>)`; `cleanup.register_pet(pet.id)`.
- **When** `api.pet.add_pet(pet)`, then `api.pet.get_pet_by_id(pet.id)`.
- **Then** both `status == 200`, `validate()`, `parse().name == <row name>` (exact, code-point equal), and the
  GET `parse() == ` the add `parse()`.

| Row | name | Expected | DEV |
| --- | --- | --- | --- |
| `unicode` | `f"qa_{run_id}_Ünï💡日本語"` | 200, stored as sent | link DEV-01 |
| `long-10000` | `f"qa_{run_id}_"` padded with `"x"` to **exactly 10,000** characters | 200, `len(name) == 10000` | link DEV-01 |
| `sql-injection` | `f"qa_{run_id}_'; DROP TABLE pet;--"` | 200, stored as sent | link DEV-01 |
| `html-script` | `f"qa_{run_id}_<script>alert(1)</script>"` | 200, stored as sent | link DEV-01 |

E: PET-06-robustness-local (Unicode + emoji + SQL + `<script>` in one name, and a 10,000-character name). The JSON
response escapes the emoji as a surrogate pair (`💡`); a JSON decoder joins it, so equality holds.

---

## PET-07: Full update of an existing pet (PUT /pet)

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Round-trip | `regression`, `writes`; `deviation_link("DEV-02")` | `api`, `pet_factory`, `run_id` | no |

- **Given** `pet = pet_factory()` (status `available`); `updated = pet.model_copy(update={...})` with **every**
  field except `id` changed to explicit unique values (do not rely on Faker; it is reseeded per test, M2.6 OQ 5):
  `name=f"qa_{run_id}_renamed_{token_hex(4)}"`, `photo_urls=["https://example.com/qa/updated.png"]`,
  `category=Category(id=new_id(), name="qa_updated")`, `tags=[Tag(id=new_id(), name=f"qa_{run_id}_{token_hex(4)}")]`,
  `status=PetStatus.pending`.
- **When** `api.pet.update_pet(updated, content_type=<row>, accept=<row>)`, then `api.pet.get_pet_by_id(pet.id, accept=<row>)`.
- **Then** PUT: `status == 200`, `validate()`, `parse() == updated`. GET: `status == 200`, `validate()`, `parse() == updated`.

| Row | Content-Type / Accept | Expected | DEV |
| --- | --- | --- | --- |
| `json` | JSON / JSON | 200 Pet == updated; GET == updated | link DEV-02 |
| `xml` | `XML` / `XML` | 200 XML Pet, `parse() == updated`; GET XML == updated | link DEV-02 |

E: Q2-local (JSON), M2.6/xml-responses-local (XML PUT and GET).

---

## PET-08: PUT /pet for a pet that does not exist

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Error guessing | `negative`, `writes`; `known_issue("DEV-15")` | `api`, `cleanup` | no |

Spec: `404 Pet not found`. Actual: 200 and the pet is created (upsert, DEV-15).

- **Given** `pet = build_pet()` (valid, random id never created); `cleanup.register_pet(pet.id)` **before** the call
  (DEV-15 test impact: the call creates the pet).
- **When** `api.pet.update_pet(pet)`.
- **Then** (spec) `status == 404`; `validate()`; then `api.pet.get_pet_by_id(pet.id).status == 404` (nothing created).
- Handling: `known_issue("DEV-15")`. Actual 200 (E: Q2-local).

---

## PET-09: PUT /pet with an invalid ID (string, overflow)

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Boundary values | `negative`, `writes`; every row `known_issue("DEV-16")` | `api`, `run_id` | no |

Spec: `400 Invalid ID supplied`. Actual: 500 (DEV-16). No row can create a pet (the id cannot be parsed), so no
cleanup registration is possible or needed.

- **When** `api.pet.update_pet(body)` with a mapping body `{"id": <row>, "name": f"qa_{run_id}_badid", "photoUrls": ["u"]}`.
- **Then** (spec) `status == 400`; `validate()`.

| Row | id | Spec | Actual | DEV |
| --- | --- | --- | --- | --- |
| `string` | `"abc"` | 400 | 500 | `known_issue("DEV-16")` |
| `overflow-20-digits` | `K.INT64_OVERFLOW_20` (JSON number) | 400 | 500 | `known_issue("DEV-16")` |
| `int64-max-plus-1` | `K.INT64_MAX_PLUS_1` (JSON number, 2^63) | 400 | not probed; DEV-16 covers "int64 overflow id" | `known_issue("DEV-16")` (Q-06) |

E: PET-09-putpet-invalid-local (rows 1 and 2).

---

## PET-10: findByStatus for each status

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Equivalence partitioning | `regression`, `writes` | `api`, `pet_factory` | yes: `test_find_pets_by_status[available]` covers row `available` |

- **Given** `pet = pet_factory(status=<row>)`.
- **When** `api.pet.find_pets_by_status(<row>.value)` (one value).
- **Then** `status == 200`; `validate()`; `found = parse()`; **every item** has `status == <row>`
  (`{p.status for p in found} <= {<row>}`); `pet in found`. Never assert a count (C7).

| Row | status | Expected | DEV |
| --- | --- | --- | --- |
| `available` | `available` | 200, rule holds, our pet present | none (smoke: **do not re-implement**) |
| `pending` | `pending` | same | none |
| `sold` | `sold` | same | none |

DEV-27 (500 under concurrent writes) does not apply at `WORKERS=1` (C8). E: PET-11-multistatus-local (single
status `pending`).

---

## PET-11: findByStatus with several statuses in one call

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Pairwise | `regression`, `writes`; every row `known_issue("DEV-20")` | `api`, `pet_factory` | no |

Spec: `status` is `type: array, collectionFormat: multi` → `?status=a&status=b`, result = union. The client sends
`multi` (owner decision G1). Actual: only the first value is honoured (DEV-20).

- **Given** one pet per status in the row: `pet_factory(status=s)` for each `s`.
- **When** `api.pet.find_pets_by_status([s1, s2, ...])` (list → repeated parameters).
- **Then** `status == 200`; `validate()`; every item's status is in the row's set; **every one of our pets** is in
  `found`.

| Row | statuses (sent in this order) | Spec | Actual | DEV |
| --- | --- | --- | --- | --- |
| `available+pending` | `["available", "pending"]` | union, both pets | only `available` | `known_issue("DEV-20")` |
| `available+sold` | `["available", "sold"]` | union | only `available` | `known_issue("DEV-20")` |
| `pending+sold` | `["pending", "sold"]` | union | only `pending` | `known_issue("DEV-20")` |
| `sold+pending` | `["sold", "pending"]` (order swapped) | union | only `sold` | `known_issue("DEV-20")` |
| `all-three` | `["available", "pending", "sold"]` | union | only `available` | `known_issue("DEV-20")` |

The per-item rule passes even today; the presence assertion for the second (and third) pet is what fails. E:
PET-11-multistatus-local, Q4-local (rows `pending+sold`, `sold+pending` probed; the others follow the same rule).

---

## PET-12: findByStatus with an invalid, empty or missing status

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Negative | `negative`; every row `known_issue("DEV-19")`; **read-only** (no `writes`) | `api`, `run_id` | no |

Spec: `400 Invalid status value`; `status` is required, enum available/pending/sold. Actual: 200 `[]` (DEV-19).

- **When** `api.pet.find_pets_by_status(<row>)`.
- **Then** (spec) `status == 400`; `validate()`.

| Row | status argument | Sent as | Spec | Actual | DEV |
| --- | --- | --- | --- | --- | --- |
| `bogus` | `f"qa_{run_id}_bogus"` (unique, so no stored pet matches) | `?status=qa_…_bogus` | 400 | 200 `[]` | `known_issue("DEV-19")` |
| `empty` | `""` | `?status=` | 400 | 200 `[]` | `known_issue("DEV-19")` |
| `missing` | `None` | no parameter | 400 | 200 `[]` | `known_issue("DEV-19")` |

Public: meaningful (E: Q4-public, `bogus` → 200 `[]`). E: Q4-local.

---

## PET-13: findByTags with an existing tag

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P3 | Smoke | `smoke`, `writes` (existing test) | `api`, `pet_factory`, `run_id` | yes: `test_find_pets_by_tag` covers the only variant |

Fully covered by the smoke test (create a pet with a tag unique to the test, `find_pets_by_tags(tag.name)` → 200,
`validate()`, our pet in the result). P3 = deprecated, smoke only (catalogue section 1). **M3.2 adds no test.**
The negative variants are PET-26.

---

## PET-14: GET an existing pet

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Equivalence partitioning | `regression`, `writes` | `api`, `pet_factory` | yes: `test_get_existing_pet` covers row `full-json` |

- **Given** `pet = pet_factory(**row overrides)` (the factory returns the server's representation).
- **When** `api.pet.get_pet_by_id(pet.id, accept=<row>)`.
- **Then** `status == 200`; Content-Type starts with the row's media type; `validate()`; `parse() == pet`.

| Row | Pet | Accept | Expected | DEV |
| --- | --- | --- | --- | --- |
| `full-json` | builder defaults | JSON | 200, `== pet` | none (smoke: **do not re-implement**) |
| `minimal-json` | `category=None, tags=None, status=None` | JSON | 200, `== pet` (`tags == []` on both sides) | none |
| `full-xml` | builder defaults | `XML` | 200 `application/xml`, `parse() == pet` | none |

E: Q1-local, M2.6/xml-responses-local (XML GET).

---

## PET-15: GET a pet that does not exist

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Negative | `negative`; **read-only** | `api` | no |

- **Given** `pet_id = new_id()` (never created).
- **When** `api.pet.get_pet_by_id(pet_id, accept=<row>)`.
- **Then** `status == 404`; `validate()` (documented 404 → ApiResponse, C4); the body is **non-empty** (catalogue:
  "with error body"). Do not assert `code`, `type` or `message` values (not in the spec; DEV-09).

| Row | Accept | Expected | DEV |
| --- | --- | --- | --- |
| `json` | JSON | 404, non-empty ApiResponse | link DEV-09 |
| `xml` | `XML` | 404, `application/xml` `<apiResponse>`, validates | link DEV-09 |

Public: meaningful (E: Q7-public, random id → 404). E: PET-15-local, M2.6/xml-responses-local (`/pet/0` XML).

---

## PET-16: GET /pet/{petId} with boundary and invalid IDs

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Boundary values | `negative`; **read-only**; per-row DEV | `api` | no |

Spec: `petId` is `integer int64` with **no minimum**, so 0, -1 and 2^63-1 are valid IDs → `404` when no such pet;
non-numeric and overflowing values are invalid → `400`.

- **When** `api.pet.get_pet_by_id(<row>)` (the client accepts `int | str` and never range-checks).
- **Then** as in the table; `validate()` after the status assertion; for DEV-14 rows also
  `"Exception" not in result.text` (C11).

| Row | petId | Spec | Actual | DEV |
| --- | --- | --- | --- | --- |
| `zero` | `0` | 404 | 404 `Pet not found` | none (passes) |
| `minus-one` | `-1` | 404 | 404 | none (passes) |
| `int64-max` | `K.INT64_MAX` | 404 | not probed (Q-06) | none |
| `non-numeric` | `"abc"` | 400, no "Exception" | 404 `NumberFormatException` | `known_issue("DEV-14")` |
| `overflow-20-digits` | `K.INT64_OVERFLOW_20` | 400, no "Exception" | 404 `NumberFormatException` | `known_issue("DEV-14")` |
| `int64-max-plus-1` | `K.INT64_MAX_PLUS_1` | 400, no "Exception" | not probed; DEV-14 covers overflow | `known_issue("DEV-14")` |

Public: meaningful (E: PET-16-getpet-ids-public, `abc`). E: PET-16-getpet-ids-local.

---

## PET-17: Form update of name and status (state transitions)

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | State transitions | `regression`, `writes`; `deviation_link("DEV-03")` | `api`, `pet_factory`, `run_id` | no |

Spec: POST /pet/{petId} (updatePetWithForm), `application/x-www-form-urlencoded`, documents only 405; the server
answers 200 + ApiResponse (DEV-03, override row).

- **Given** `pet = pet_factory(status=<from>)`; `new_name = f"qa_{run_id}_form_{token_hex(4)}"`.
- **When** `api.pet.update_pet_with_form(pet.id, name=<row>, status=<row>)` (`None` fields are not sent).
- **Then** `status == 200`; `validate()`. Then `got = api.pet.get_pet_by_id(pet.id)` → 200, `validate()`; the fields
  sent have the new values; the fields not sent are unchanged; every other field equals `pet`.

| Row | from | form fields sent | Expected GET | DEV |
| --- | --- | --- | --- | --- |
| `available-to-pending` | available | `name=new_name, status="pending"` | name new, status pending | link DEV-03 |
| `pending-to-sold` | pending | `name=new_name, status="sold"` | name new, status sold | link DEV-03 |
| `sold-to-available` | sold | `name=new_name, status="available"` | name new, status available | link DEV-03 |
| `name-only` | available | `name=new_name` | name new, status still available | link DEV-03 |
| `status-only` | available | `status="sold"` | name unchanged, status sold | link DEV-03 |

E: PET-17-18-formupdate-local (name + status available → sold). The other transitions and the single-field rows
were not probed separately; the spec makes both fields optional (Q-07).

---

## PET-18: Form update of a pet that does not exist

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Negative | `negative`, `writes`; `deviation_link("DEV-03")` | `api`, `cleanup`, `run_id` | no |

Spec: only 405 documented; the 404 is undocumented and accepted by the DEV-03 override row.

- **Given** `pet_id = new_id()`; `cleanup.register_pet(pet_id)` (defensive: a POST that wrongly creates must not leak).
- **When** `api.pet.update_pet_with_form(pet_id, name=f"qa_{run_id}_ghost")`.
- **Then** `status == 404`; `validate()`; then `api.pet.get_pet_by_id(pet_id).status == 404` (nothing created).

E: PET-17-18-formupdate-local (404 `not found`). The follow-up GET was not probed; a 404 per spec implies nothing
was stored.

---

## PET-19: Delete a pet, then GET it

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | State transitions | `regression`, `writes`; `deviation_link("DEV-04")` | `api`, `pet_factory` | yes: `test_delete_pet_then_get` covers row `get-404` |

- **Given** `pet = pet_factory(status=available)` (with its unique tag).
- **When** `api.pet.delete_pet(pet.id)` → `status == 200`, `validate()` (ApiResponse, DEV-04 override); then the row's read.
- **Then** as in the table.

| Row | Read after delete | Expected | DEV |
| --- | --- | --- | --- |
| `get-404` | `get_pet_by_id(pet.id)` | 404, `validate()` | link DEV-04 (smoke: **do not re-implement**) |
| `gone-from-collections` | `find_pets_by_status("available")` and `find_pets_by_tags(pet.tags[0].name)` | both 200, `validate()`; `pet.id not in {p.id for p in found}` for each | link DEV-04 |

E: PET-19-20-delete-local, PET-13-findByTags-local.

---

## PET-20: Delete twice; delete an ID that does not exist

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Error guessing | `negative`, `writes`; `deviation_link("DEV-09")` | `api`, `pet_factory` | no |

- **When / Then** per row. The 404 body is **empty** today; C4 accepts an empty body or an ApiResponse; do not assert
  either shape.

| Row | Steps | Expected | DEV |
| --- | --- | --- | --- |
| `twice` | `pet = pet_factory()`; `delete_pet(pet.id)` → 200 `validate()`; `delete_pet(pet.id)` again | second call 404, `validate()` | link DEV-09 |
| `never-existed` | `delete_pet(new_id())` | 404, `validate()` | link DEV-09 |

E: PET-19-20-delete-local (second delete → 404 empty body).

---

## PET-21: DELETE /pet/{petId} with the api_key header absent, valid, invalid

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Decision table | `negative`, `writes`; per-row DEV | `api`, `pet_factory`, `settings` | no |

Decision table (DEV-11 "Test impact" is binding): absent or invalid key → rejected with **401 or 403**; valid key →
200. Neither 401 nor 403 is documented and no override row exists, so the rejection rows check the body with the
C5 manual error-body rule instead of `validate()`.

- **Given** `pet = pet_factory()`.
- **When** `api.pet.delete_pet(pet.id, api_key=<row>)` (`None` = header omitted; `delete_pet` sends no key by
  default because its spec security is `petstore_auth`, so the valid row must pass the key explicitly).
- **Then** as in the table.

| Row | api_key | Expected (spec, per DEV-11) | Actual | DEV |
| --- | --- | --- | --- | --- |
| `absent` | `None` | `status in (401, 403)`; C5 body rule; then `get_pet_by_id(pet.id).status == 200` (not deleted) | 200, pet deleted | `known_issue("DEV-11")` |
| `invalid` | `"wrong-key"` | same | 200, pet deleted | `known_issue("DEV-11")` |
| `valid` | `settings.api_key` (`special-key`) | 200, `validate()`; GET → 404 | 200 | none (passes; link DEV-04) |

E: Q7-local (all three → 200). See open question Q-08 (the spec's security for deletePet is OAuth2, not api_key).

---

## PET-22: Upload a PNG or JPG with additionalMetadata

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Equivalence partitioning | `regression`, `writes` | `api`, `pet_factory`, `run_id` | no |

Spec: POST /pet/{petId}/uploadImage, `multipart/form-data`, documented 200 → `ApiResponse`.

- **Given** `pet = pet_factory()`; file content from the README constants: `K.PNG_1X1` (bytes decoded from base64)
  or `K.JPEG_1X1` (asset `tests/pet/assets/pixel.jpg`, see README).
- **When** `api.pet.upload_file(pet.id, file=(filename, content, media_type), additional_metadata=<row>)`.
- **Then** `status == 200`; `validate()`. Do not assert the `message` text (its format is not in the spec). Then
  `get_pet_by_id(pet.id)` → 200 and `parse() == pet` (the spec does not say an upload changes the pet; evidence shows
  it does not).

| Row | file | additionalMetadata | Expected | DEV |
| --- | --- | --- | --- | --- |
| `png-with-metadata` | `("qa_pixel.png", K.PNG_1X1, "image/png")` | `f"qa_{run_id}_meta"` | 200 ApiResponse | none |
| `jpg-with-metadata` | `("qa_pixel.jpg", K.JPEG_1X1, "image/jpeg")` | `f"qa_{run_id}_meta"` | 200 ApiResponse | none |
| `png-no-metadata` | `("qa_pixel.png", K.PNG_1X1, "image/png")` | `None` (part omitted) | 200 ApiResponse | none |

E: PET-22-23-upload-local (PNG with metadata). JPG and no-metadata were not probed separately (both are valid per
spec; `additionalMetadata` is optional).

---

## PET-23: Upload with no file, an empty file, a text file, or to a pet that does not exist

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Negative | `negative`, `writes`; every row `known_issue("DEV-25")` | `api`, `pet_factory`, `cleanup` | no |

Catalogue and DEV-25: a 4xx, never 500. Actual: 200 for every row. uploadFile documents only 200 and there is no
4xx override row, so after the status assertion apply the C5 manual error-body rule, not `validate()`.

- **Given** `pet = pet_factory()` (rows 1 to 3); for `unknown-pet`, `pet_id = new_id()` and
  `cleanup.register_pet(pet_id)`.
- **When** `api.pet.upload_file(pet_id, file=<row>, additional_metadata=<row>)`.
- **Then** (spec) `400 <= status <= 499`; C5 body rule; for `unknown-pet` also `get_pet_by_id(pet_id).status == 404`.

| Row | file | additionalMetadata | Spec | Actual | DEV |
| --- | --- | --- | --- | --- | --- |
| `no-file` | `None` | `f"qa_{run_id}_meta"` | 4xx | 200 "Uploaded null, 0 bytes" | `known_issue("DEV-25")` |
| `empty-file` | `("qa_empty.png", b"", "image/png")` | `None` | 4xx | 200 | `known_issue("DEV-25")` |
| `text-file` | `("qa.txt", b"hello\n", "text/plain")` | `None` | 4xx | 200 | `known_issue("DEV-25")` |
| `unknown-pet` | `("qa_pixel.png", K.PNG_1X1, "image/png")` on `new_id()` | `None` | 4xx (404 expected) | 200; pet still not found | `known_issue("DEV-25")` |

E: PET-22-23-upload-local.

---

## PET-24: Pet lifecycle available → pending → sold → delete

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | State transitions | `regression`, `writes`; `deviation_link("DEV-02")`, `deviation_link("DEV-04")` | `api`, `pet_factory` | no |

Each findByStatus call sends **one** status, so DEV-20 (multi) does not apply. Per-item rule and presence only (C7).

- **Given** `pet = pet_factory(status=available)`.
- **When / Then**, in order:
  1. `find_pets_by_status("available")` → 200, `validate()`, every item `available`, `pet in found`.
  2. `update_pet(pet.model_copy(update={"status": pending}))` → 200, `validate()`, `parse().status == pending`.
  3. `find_pets_by_status("pending")` → 200, `validate()`, every item `pending`, our pet (with status pending) in
     found; `find_pets_by_status("available")` → our id **not** in the result.
  4. Same with `sold`: update → 200; `find_pets_by_status("sold")` contains it; `"pending"` does not.
  5. `delete_pet(pet.id)` → 200, `validate()`; `find_pets_by_status("sold")` → our id not in the result;
     `get_pet_by_id(pet.id)` → 404, `validate()`.

E: Q1-local, Q2-local, PET-11-multistatus-local, PET-19-20-delete-local.

---

## PET-25: PUT /pet on an existing pet with name or photoUrls missing, a wrong-typed field, or the wrong Content-Type

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Negative | `negative`, `writes`; per-row DEV | `api`, `pet_factory`, `run_id` | no |

Spec: PUT /pet → `405 Validation exception` for an invalid Pet. Actual: 200 and the pet is overwritten (DEV-17), or
500 for a wrong-typed field (DEV-16). One DEV per row (guide).

- **Given** `pet = pet_factory(status=None)` (no status: after an invalid PUT the stored pet is invalid, DEV-17 rule).
- **When** `api.pet.update_pet(body, content_type=<row>)` with a mapping body built on `pet.id`; no row sends a
  valid status.
- **Then** (spec) `status == <row>`; `validate()`; then `get_pet_by_id(pet.id)` → 200 and `parse() == pet`
  (unchanged).

| Row | Body | Spec | Actual | DEV |
| --- | --- | --- | --- | --- |
| `no-name` | `{"id": pet.id, "photoUrls": pet.photo_urls}` | 405 | 200, name wiped | `known_issue("DEV-17")` |
| `no-photo-urls` | `{"id": pet.id, "name": pet.name}` | 405 | 200 | `known_issue("DEV-17")` |
| `status-bogus` | `{"id": pet.id, "name": pet.name, "photoUrls": pet.photo_urls, "status": f"qa_{run_id}_bogus"}` | 405 | 200, stored (not probed on PUT; DEV-17 covers PUT) | `known_issue("DEV-17")` |
| `photourls-string` | `{"id": pet.id, "name": pet.name, "photoUrls": "notalist"}` | 405 | 500 (not probed on PUT; DEV-16 lists PUT /pet) | `known_issue("DEV-16")` |
| `text-plain` | `pet` dumped as JSON, `content_type="text/plain"` | **415** | 415 | none (passes; override DEV-09, link DEV-09) |

E: PET-09-putpet-invalid-local (`{"id", "status": "sold"}` → 200 without name and photoUrls), M2.6/415-text-plain-local.
Catalogue change proposed: PET-25 also cites DEV-16 (P-03).

---

## PET-26: findByTags with no `tags` parameter or an empty value

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P3 | Negative | `negative`; every row `known_issue("DEV-21")`; **read-only** | `api` | no |

Spec: `tags` required; `400 Invalid tag value`. Actual: 200 `[]` (DEV-21).

- **When** `api.pet.find_pets_by_tags(<row>)`. **Then** (spec) `status == 400`; `validate()`.

| Row | tags argument | Spec | Actual | DEV |
| --- | --- | --- | --- | --- |
| `missing` | `None` (no parameter) | 400 | 200 `[]` | `known_issue("DEV-21")` |
| `empty` | `""` (`?tags=`) | 400 | 200 `[]` | `known_issue("DEV-21")` |

Public: read-only and safe, but not probed there. E: PET-13-findByTags-local.

---

## PET-27: Form update with an invalid status or a non-numeric petId

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Negative | `negative`, `writes`; per-row DEV | `api`, `pet_factory`, `run_id` | no |

Spec: updatePetWithForm documents only `405 Invalid input`, so 405 is the spec answer for both rows (matrix: PET-27
covers that 405). Status is a free string in the form, but the Pet's status enum applies to the stored pet.

| Row | Given | When | Then (spec) | Actual | DEV |
| --- | --- | --- | --- | --- | --- |
| `status-bogus` | `pet = pet_factory(status=None)` | `update_pet_with_form(pet.id, status=f"qa_{run_id}_bogus")` | `status == 405`; `validate()`; GET → `parse() == pet` (unchanged) | 200, stored | `known_issue("DEV-17")` |
| `petid-non-numeric` | none | `update_pet_with_form("abc", name=f"qa_{run_id}_x")` | `status == 405`; `validate()`; `"Exception" not in result.text` | 404 `NumberFormatException` | `known_issue("DEV-14")` |

The `status-bogus` row stores a unique bogus status, never a valid one (guide, DEV-17). E:
PET-17-18-formupdate-local. See Q-09 (DEV-14 says "assert 400"; the spec documents only 405 here).

---

## PET-28: DELETE /pet/{petId} with a non-numeric or int64-overflow ID

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Boundary values | `negative`, `writes` (DELETE call); every row `known_issue("DEV-14")` | `api` | no |

Spec: `400 Invalid ID supplied`. Actual: 404 with a `NumberFormatException` message (DEV-14).

- **When** `api.pet.delete_pet(<row>)`. **Then** (spec) `status == 400`; `validate()`; `"Exception" not in result.text`.

| Row | petId | Spec | Actual | DEV |
| --- | --- | --- | --- | --- |
| `non-numeric` | `"abc"` | 400 | 404 `NumberFormatException` | `known_issue("DEV-14")` |
| `overflow-20-digits` | `K.INT64_OVERFLOW_20` | 400 | not probed on DELETE (probed on GET) | `known_issue("DEV-14")` |
| `int64-max-plus-1` | `K.INT64_MAX_PLUS_1` | 400 | not probed | `known_issue("DEV-14")` |

E: PET-19-20-delete-local (`abc`), PET-16-getpet-ids-local (overflow on GET). Nothing can be deleted by these IDs,
so no cleanup registration.
