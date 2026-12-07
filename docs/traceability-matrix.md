# Traceability matrix (M1.3)

Spec: `openapi/swagger.json` (1.0.9, pinned in M1.2). Catalogue: `docs/test-plan-catalogue.md` section 6 (59 IDs: 52 plus PET-25..28 and USR-14 after G1, STO-12 after G3,
and CON-01 after M4.1).

## Totals

| Measure | Value |
| --- | --- |
| Operations covered (at least one scenario) | **20/20** |
| Documented responses mapped to a scenario | **34/36** (N = 36, recounted for 1.0.9 in `docs/spec-diff.md`; 29/36 before G1) |
| Gaps (documented response, no scenario) | **2** (400 on GET and DELETE /user/{username}: no trigger exists, DEV-26). G1 approved PET-25..28 and USR-14 for the other 5 |
| Undocumented responses the catalogue expects | **13** (406 on GET /store/inventory added at G3) |
| Catalogue IDs | **59** (CON-01 added at M4.1: all 20 operations, see section 3) |
| Catalogue IDs that map to nothing documented | **4** (PET-01, PET-23, NFR-01, NFR-02; PET-03, PET-18 and PET-21 reach documented responses through their read-back GETs, M6.2b) |
| Run-time response coverage (coverage report, G4) | **observed** x/36 and **covered** y/36, gated on y (below) |

Note: since G1, PET-27 covers the only documented response of POST /pet/{petId} (405), so all 20 operations have
at least one documented response mapped.

**Targeted coverage (G4, 2026-12-06).** The coverage report (`make coverage`, `src/petstore/utils/coverage_report.py`)
reads section 1 of this file. A documented (operation, status) pair is **covered** when a test observes it in the
run, **or** when a `known_issue` test whose `allure.id` is listed for that pair in section 1 called that operation
in the run ("targeted by a known issue", shown with its DEV-ID). The report gives both numbers, "observed x/36" and
"covered (observed or targeted by a known issue) y/36"; `--fail-under-responses` and the `*_meets_target` fields use
y. `GAP` rows can never be targeted: the two DEV-26 rows stay uncovered. Expected on a full regression run:
observed 21/36, covered 34/36.

CON-01 is deliberately not listed in section 1: it fuzzes every operation with positive data and targets no
particular response (it does not write coverage records; its `known_issue` item, `GET /user/login` under DEV-23,
must not mark a pair as targeted).

## 1. Response matrix (documented operation–response pairs)

One status per row. `Scenario IDs` is `GAP` when no catalogue ID exercises the response; the proposal is in Notes.
Notes start with the operationId. Since M6.2b the IDs follow the tests: a scenario is listed when one of its tests
gets the status on a regression run (read-back GETs included; factory and cleanup calls excluded), or when its
`known_issue` test targets the pair. A call inside a `known_issue` test does not list the scenario for the
deviating status it gets (PET-12's `200 []` on findByStatus is DEV-19, not a findByStatus 200 scenario).

| Method | Path | Status | Scenario IDs | Notes |
| --- | --- | --- | --- | --- |
| POST | /pet | 405 | PET-04, PET-05 | addPet; "Invalid input". PET-05 accepts 400 or 405. PET-06 (robustness) never targets 405: the server stores its bodies (200, section 2) |
| PUT | /pet | 400 | PET-09 | updatePet; "Invalid ID supplied" |
| PUT | /pet | 404 | PET-08 | updatePet; "Pet not found" |
| PUT | /pet | 405 | PET-25 | updatePet; "Validation exception". Approved at G1 as PET-25: PUT /pet with name or photoUrls missing, or a wrong-typed field, on an existing pet → 405 per spec |
| GET | /pet/findByStatus | 200 | PET-10, PET-11, PET-19, PET-24, E2E-02 | findPetsByStatus |
| GET | /pet/findByStatus | 400 | PET-12 | findPetsByStatus; "Invalid status value" (Q4) |
| GET | /pet/findByTags | 200 | PET-13, PET-19 | findPetsByTags; deprecated |
| GET | /pet/findByTags | 400 | PET-26 | findPetsByTags; "Invalid tag value". Approved at G1 as PET-26: findByTags with no `tags` parameter or an empty value → 400 per spec (P3, deprecated) |
| GET | /pet/{petId} | 200 | PET-14, PET-02, PET-03, PET-06, PET-07, PET-17, PET-22, PET-25 | getPetById; api_key security |
| GET | /pet/{petId} | 400 | PET-16 | getPetById; "Invalid ID supplied" (non-numeric, overflow) |
| GET | /pet/{petId} | 404 | PET-15, PET-16, PET-18, PET-19, PET-21, PET-24, E2E-01 | getPetById; "Pet not found" |
| POST | /pet/{petId} | 405 | PET-27 | updatePetWithForm; "Invalid input". Approved at G1 as PET-27: form update of an existing pet with an invalid `status` value or a non-numeric petId → 405 per spec |
| DELETE | /pet/{petId} | 400 | PET-28 | deletePet; "Invalid ID supplied". Approved at G1 as PET-28: DELETE /pet/{petId} with a non-numeric or int64-overflow ID → 400 |
| DELETE | /pet/{petId} | 404 | PET-20 | deletePet; "Pet not found" |
| POST | /pet/{petId}/uploadImage | 200 | PET-22 | uploadFile; ApiResponse schema |
| GET | /store/inventory | 200 | STO-01, STO-02, STO-11, E2E-01 | getInventory; api_key security; map string → int32 |
| POST | /store/order | 200 | STO-03, STO-04, STO-05, E2E-01, E2E-02 | placeOrder |
| POST | /store/order | 400 | STO-05, STO-06 | placeOrder; "Invalid Order" |
| GET | /store/order/{orderId} | 200 | STO-07, STO-03, STO-04, E2E-01, E2E-02 | getOrderById; orderId 1..10 per spec (DEV-13) |
| GET | /store/order/{orderId} | 400 | STO-08 | getOrderById; "Invalid ID supplied" |
| GET | /store/order/{orderId} | 404 | STO-08, STO-09, E2E-01 | getOrderById; "Order not found" |
| DELETE | /store/order/{orderId} | 400 | STO-10 | deleteOrder; non-numeric ID |
| DELETE | /store/order/{orderId} | 404 | STO-10 | deleteOrder; delete twice |
| POST | /user | default | USR-01, USR-02, USR-07, E2E-01 | createUser; `default` = "successful operation" (DEV-08) |
| POST | /user/createWithArray | default | USR-03 | createUsersWithArrayInput |
| POST | /user/createWithList | default | USR-04 | createUsersWithListInput |
| GET | /user/login | 200 | USR-11, USR-13, E2E-01 | loginUser; headers X-Rate-Limit, X-Expires-After |
| GET | /user/login | 400 | USR-12 | loginUser; "Invalid username/password supplied" (Q3) |
| GET | /user/logout | default | USR-13, E2E-01 | logoutUser |
| GET | /user/{username} | 200 | USR-05, USR-01, USR-02, USR-03, USR-04, USR-07, USR-08, USR-14, E2E-01 | getUserByName |
| GET | /user/{username} | 400 | GAP | getUserByName; "Invalid username supplied". Dropped at G1 (the 400 cannot be produced, DEV-26). Was NEW-USR-1: GET /user/{username} with a whitespace-only or overlong username → 400 per spec (could be folded into USR-07) |
| GET | /user/{username} | 404 | USR-06, USR-03, USR-04, USR-07, USR-10, E2E-01 | getUserByName; "User not found" |
| PUT | /user/{username} | 400 | USR-14 | updateUser; "Invalid user supplied". Approved at G1 as USR-14: PUT /user/{username} with a malformed or wrong-typed body → 400 |
| PUT | /user/{username} | 404 | USR-09 | updateUser; "User not found" |
| DELETE | /user/{username} | 400 | GAP | deleteUser; "Invalid username supplied". Dropped at G1 (the 400 cannot be produced, DEV-26). Was NEW-USR-3: DELETE /user/{username} with a whitespace-only or overlong username → 400 |
| DELETE | /user/{username} | 404 | USR-10 | deleteUser; delete twice |

## 2. Undocumented responses the catalogue expects

Codes that catalogue scenarios expect but the spec does not document. M1.4 confirms them with evidence
(see `docs/known-deviations.md`).

| Method | Path | Status | Scenario IDs | Notes |
| --- | --- | --- | --- | --- |
| POST | /pet | 200 | PET-01, PET-02, PET-03, PET-06, PET-24, E2E-01 | Q1; DEV-01 |
| POST | /pet | 400 | PET-05 | Q5; malformed JSON |
| PUT | /pet | 200 | PET-07, PET-24, STO-02, E2E-02 | Q2; DEV-02 |
| POST | /pet/{petId} | 200 | PET-17 | DEV-03 |
| POST | /pet/{petId} | 404 | PET-18 | Pet does not exist |
| DELETE | /pet/{petId} | 200 | PET-19, PET-24 | DEV-04 |
| DELETE | /pet/{petId} | 401/403 | PET-21 | Auth matrix; Q7 |
| POST | /pet/{petId}/uploadImage | 4xx | PET-23 | No file, wrong type, pet does not exist |
| GET | /store/inventory | 401/403 | STO-11 | Auth matrix (api_key) |
| GET | /store/inventory | 406 | STO-12 | `Accept: application/xml`; DEV-09 (G3, P-02) |
| DELETE | /store/order/{orderId} | 200 | STO-09 | DEV-05 |
| PUT | /user/{username} | 200 | USR-08 | Q2; DEV-06 |
| DELETE | /user/{username} | 200 | USR-10 | Q2; DEV-07 |

The four `default`-only operations (POST /user, createWithArray, createWithList, logout) are not listed: `default`
formally documents every status code, so their actual codes are recorded in M1.4 under DEV-08.

## 3. Reverse map: catalogue ID → operations and responses

`(u)` marks an undocumented response. **FLAG** = maps to no documented response.

| ID | Operations and responses | Flag |
| --- | --- | --- |
| PET-01 | POST /pet 200 (u) | **FLAG** |
| PET-02 | POST /pet 200 (u); GET /pet/{petId} 200 | |
| PET-03 | POST /pet 200 (u), XML; GET /pet/{petId} 200 | |
| PET-04 | POST /pet 405 | |
| PET-05 | POST /pet 405 (or 400 (u)) | |
| PET-06 | POST /pet 405 or 200 (u); GET /pet/{petId} 200 | |
| PET-07 | PUT /pet 200 (u); GET /pet/{petId} 200 | |
| PET-08 | PUT /pet 404 | |
| PET-09 | PUT /pet 400 | |
| PET-10 | GET /pet/findByStatus 200 | |
| PET-11 | GET /pet/findByStatus 200 | |
| PET-12 | GET /pet/findByStatus 400 | |
| PET-13 | GET /pet/findByTags 200 | |
| PET-14 | GET /pet/{petId} 200 | |
| PET-15 | GET /pet/{petId} 404 | |
| PET-16 | GET /pet/{petId} 400, 404 | |
| PET-17 | POST /pet/{petId} 200 (u); GET /pet/{petId} 200 | |
| PET-18 | POST /pet/{petId} 404 (u); GET /pet/{petId} 404 | |
| PET-19 | DELETE /pet/{petId} 200 (u); GET /pet/{petId} 404; GET /pet/findByStatus 200; GET /pet/findByTags 200 | |
| PET-20 | DELETE /pet/{petId} 404 | |
| PET-21 | DELETE /pet/{petId} 200 (u) / 401/403 (u); GET /pet/{petId} 404 | |
| PET-22 | POST /pet/{petId}/uploadImage 200; GET /pet/{petId} 200 | |
| PET-23 | POST /pet/{petId}/uploadImage 4xx (u) | **FLAG** |
| PET-24 | POST /pet 200 (u); PUT /pet 200 (u); GET /pet/findByStatus 200; DELETE /pet/{petId} 200 (u); GET /pet/{petId} 404 | |
| PET-25 | PUT /pet 405; GET /pet/{petId} 200 | added at G1; known_issue (DEV-17) |
| PET-26 | GET /pet/findByTags 400 | added at G1; known_issue (DEV-21) |
| PET-27 | POST /pet/{petId} 405 | added at G1; known_issue (DEV-17, DEV-14) |
| PET-28 | DELETE /pet/{petId} 400 | added at G1; known_issue (DEV-14) |
| STO-01 | GET /store/inventory 200 | |
| STO-02 | GET /store/inventory 200; PUT /pet 200 (u) | |
| STO-03 | POST /store/order 200; GET /store/order/{orderId} 200 | |
| STO-04 | POST /store/order 200; GET /store/order/{orderId} 200 | |
| STO-05 | POST /store/order 400 (200 at the int32-max boundary) | |
| STO-06 | POST /store/order 400 | |
| STO-07 | GET /store/order/{orderId} 200 | |
| STO-08 | GET /store/order/{orderId} 400, 404 | |
| STO-09 | DELETE /store/order/{orderId} 200 (u); GET /store/order/{orderId} 404 | |
| STO-10 | DELETE /store/order/{orderId} 400, 404 | |
| STO-11 | GET /store/inventory 200 (401/403 (u)) | |
| STO-12 | GET /store/inventory 406 (u) | added at G3 |
| USR-01 | POST /user default; GET /user/{username} 200 | |
| USR-02 | POST /user default (4xx); GET /user/{username} 200 | |
| USR-03 | POST /user/createWithArray default; GET /user/{username} 200, 404 | |
| USR-04 | POST /user/createWithList default; GET /user/{username} 200, 404 | |
| USR-05 | GET /user/{username} 200 | |
| USR-06 | GET /user/{username} 404 | |
| USR-07 | POST /user default; GET /user/{username} 200, 404 (whitespace-only: DEV-26) | |
| USR-08 | PUT /user/{username} 200 (u); GET /user/{username} 200 | |
| USR-09 | PUT /user/{username} 404 | |
| USR-10 | DELETE /user/{username} 200 (u), 404; GET /user/{username} 404 | |
| USR-11 | GET /user/login 200 | |
| USR-12 | GET /user/login 400 | |
| USR-13 | GET /user/login 200; GET /user/logout default | |
| USR-14 | PUT /user/{username} 400; GET /user/{username} 200 | added at G1 |
| E2E-01 | POST /user default; GET /user/login 200; POST /pet 200 (u); POST /store/order 200; GET /store/inventory 200; GET /store/order/{orderId} 200, 404; GET /pet/{petId} 404; GET /user/{username} 200, 404; GET /user/logout default; DELETE /pet/{petId}, /store/order/{orderId}, /user/{username} 200 (u) | |
| E2E-02 | POST /store/order 200; GET /store/order/{orderId} 200; PUT /pet 200 (u); GET /pet/findByStatus 200 | |
| NFR-01 | Response time of the smoke tests (no specific response) | **FLAG** (non-functional, expected) |
| CON-01 | All 20 operations (Schemathesis, positive data): whatever documented or overridden response each example gets; not listed in section 1 (no targeted response) | added at M4.1; `GET /user/login` known_issue (DEV-23) in the fixed stage |
| NFR-02 | k6 load smoke, local only (no specific response) | **FLAG** (non-functional, expected) |
