# Test Plan snapshot: spec inventory, scenario catalogue, open spec questions

Copied from the Test Plan tab (rev 20, 2026-12-02) of https://claude.ai/artifact/WL8G4CYMbQXRhaH8M5x9wB
so that agents without Docs access can use it. The doc is the source of truth; if they differ, the doc wins.
Sections 1, 6 and 11 only.

## 1. Spec inventory (public spec 1.0.7, base path `/v2`; the local image serves 1.0.9 at `/api`)

20 operations, 36 documented operation–response pairs (the status-code coverage baseline).
Auth schemes: `api_key` (header) and `petstore_auth` (OAuth2 implicit).

| # | Method | Path | Auth | Documented responses | Priority |
| --- | --- | --- | --- | --- | --- |
| 1 | POST | /pet | petstore_auth | 405 | P1 |
| 2 | PUT | /pet | petstore_auth | 400, 404, 405 | P1 |
| 3 | GET | /pet/findByStatus | petstore_auth | 200, 400 | P1 |
| 4 | GET | /pet/findByTags (deprecated) | petstore_auth | 200, 400 | P3 |
| 5 | GET | /pet/{petId} | api_key | 200, 400, 404 | P1 |
| 6 | POST | /pet/{petId} (form update) | petstore_auth | 405 | P2 |
| 7 | DELETE | /pet/{petId} | petstore_auth | 400, 404 | P1 |
| 8 | POST | /pet/{petId}/uploadImage | petstore_auth | 200 | P2 |
| 9 | GET | /store/inventory | api_key | 200 | P2 |
| 10 | POST | /store/order | none | 200, 400 | P1 |
| 11 | GET | /store/order/{orderId} | none | 200, 400, 404 | P1 |
| 12 | DELETE | /store/order/{orderId} | none | 400, 404 | P1 |
| 13 | POST | /user | none | default | P1 |
| 14 | POST | /user/createWithArray | none | default | P2 |
| 15 | POST | /user/createWithList | none | default | P2 |
| 16 | GET | /user/login | none | 200, 400 | P1 |
| 17 | GET | /user/logout | none | default | P2 |
| 18 | GET | /user/{username} | none | 200, 400, 404 | P1 |
| 19 | PUT | /user/{username} | none | 400, 404 | P1 |
| 20 | DELETE | /user/{username} | none | 400, 404 | P1 |

Priorities: P1 = core CRUD, smoke and regression. P2 = secondary paths, regression. P3 = deprecated, smoke only.

## 6. Scenario catalogue (59 IDs: 52 plus PET-25..28 and USR-14, added at G1 on 2026-12-03, STO-12, added at G3 on 2026-12-05, and CON-01, added at M4.1 on 2026-12-06)

G3 (2026-12-05) applied P-01..P-11 from `docs/test-cases/README.md`. "Smoke only" IDs get no M3 test: the smoke test covers their only variant.

### Pet
| ID | Operation | Scenario | Technique | Expected | Priority |
| --- | --- | --- | --- | --- | --- |
| PET-01 | POST /pet | Create with only required fields (name, photoUrls) | Equivalence partitioning | 200; body equals request; schema valid | P1 |
| PET-02 | POST /pet | Create with every field (category, tags, status) | Round-trip | 200; GET returns identical pet | P1 |
| PET-03 | POST /pet | Create with an XML body | Equivalence partitioning | 200 with XML response | P2 |
| PET-04 | POST /pet | Missing name or photoUrls | Negative | 405 per spec (actual to confirm) | P1 |
| PET-05 | POST /pet | Malformed JSON; wrong types; null values; wrong Content-Type | Negative | 400 or 405, never 500; wrong Content-Type → 415 | P1 |
| PET-06 | POST /pet | Unicode, 10,000-character name, injection strings | Robustness | Stored as sent, or rejected cleanly | P2 |
| PET-07 | PUT /pet | Full update of an existing pet | Round-trip | 200; GET shows the changes | P1 |
| PET-08 | PUT /pet | Update a pet that does not exist | Error guessing | 404 | P1 |
| PET-09 | PUT /pet | Invalid ID (string, overflow) | Boundary values | 400 | P2 |
| PET-10 | GET /pet/findByStatus | Each status: available, pending, sold | Equivalence partitioning | 200; every item has that status | P1 |
| PET-11 | GET /pet/findByStatus | Several statuses in one call | Pairwise | 200; union of the statuses | P2 |
| PET-12 | GET /pet/findByStatus | Invalid or empty status | Negative | 400 per spec (likely 200 []) | P2 |
| PET-13 | GET /pet/findByTags | Find by an existing tag | Smoke | 200; our pet is included (smoke only) | P3 |
| PET-14 | GET /pet/{petId} | Existing pet | Equivalence partitioning | 200; schema valid | P1 |
| PET-15 | GET /pet/{petId} | Pet does not exist | Negative | 404 with error body | P1 |
| PET-16 | GET /pet/{petId} | ID 0, -1, non-numeric, int64 overflow | Boundary values | 0, -1, int64 max → 404; non-numeric, overflow → 400 (known_issue DEV-14) | P2 |
| PET-17 | POST /pet/{petId} | Form update of name and status | State transitions | 200; GET shows new values | P2 |
| PET-18 | POST /pet/{petId} | Form update of a pet that does not exist | Negative | 404 | P2 |
| PET-19 | DELETE /pet/{petId} | Delete, then GET | State transitions | 200, then 404 | P1 |
| PET-20 | DELETE /pet/{petId} | Delete twice; delete an ID that does not exist | Error guessing | 404 | P1 |
| PET-21 | DELETE /pet/{petId} | api_key header absent, valid, invalid | Decision tables | Matches the auth matrix | P2 |
| PET-22 | POST /pet/{petId}/uploadImage | PNG and JPG with additionalMetadata | Equivalence partitioning | 200; ApiResponse schema | P2 |
| PET-23 | POST /pet/{petId}/uploadImage | No file, empty file, text file, pet does not exist | Negative | 4xx, never 500 | P2 |
| PET-24 | Pet lifecycle | available → pending → sold → delete | State transitions | Each state visible in findByStatus | P1 |
| PET-25 | PUT /pet | Name or photoUrls missing, or a wrong-typed field, on an existing pet; wrong Content-Type | Negative | 405 per spec; known_issue DEV-17 (missing fields, bogus status), DEV-16 (wrong-typed field); wrong Content-Type → 415 | P2 |
| PET-26 | GET /pet/findByTags | No `tags` parameter or an empty value | Negative | 400 per spec; known_issue DEV-21 | P3 |
| PET-27 | POST /pet/{petId} | Form update with an invalid status or a non-numeric petId | Negative | 405 per spec, also for a non-numeric petId (the only documented error); known_issue DEV-17, DEV-14 | P2 |
| PET-28 | DELETE /pet/{petId} | Non-numeric or int64-overflow ID | Boundary values | 400; known_issue DEV-14 | P2 |

### Store
| ID | Operation | Scenario | Technique | Expected | Priority |
| --- | --- | --- | --- | --- | --- |
| STO-01 | GET /store/inventory | Response schema | Contract | 200; map of string → int32 (smoke only) | P1 |
| STO-02 | GET /store/inventory | Count rises after a pet is set to sold (local only) | Round-trip | sold count + 1 | P2 |
| STO-03 | POST /store/order | Place an order with each status | Equivalence partitioning | 200; body equals request | P1 |
| STO-04 | POST /store/order | shipDate formats; complete true or false | Pairwise | 200; date stored as ISO 8601 | P2 |
| STO-05 | POST /store/order | Quantity 0, negative, overflow | Boundary values | 400 per spec | P2 |
| STO-06 | POST /store/order | Malformed body, missing fields; wrong Content-Type | Negative | 400; wrong Content-Type → 415 | P1 |
| STO-07 | GET /store/order/{orderId} | IDs 1 and 10 (valid boundaries): the image's seed orders (local only), plus an order the test creates | Boundary values | 200 when the order exists | P1 |
| STO-08 | GET /store/order/{orderId} | IDs 0, 11, -1, non-numeric | Boundary values | 0, -1 → 400 (known_issue DEV-13); 11 → 404; non-numeric → 400 (known_issue DEV-14) | P1 |
| STO-09 | DELETE /store/order/{orderId} | Delete, then GET | State transitions | 200, then 404 (smoke only) | P1 |
| STO-10 | DELETE /store/order/{orderId} | Delete twice; non-numeric ID | Error guessing | 404 or 400 | P2 |
| STO-11 | GET /store/inventory | api_key header absent, valid, invalid | Decision tables | Matches the auth matrix | P2 |
| STO-12 | GET /store/inventory | `Accept: application/xml` (the operation produces JSON only) | Negative | 406 (undocumented, accepted under DEV-09) | P3 |

### User
| ID | Operation | Scenario | Technique | Expected | Priority |
| --- | --- | --- | --- | --- | --- |
| USR-01 | POST /user | Create a user with all fields | Round-trip | 200; GET returns the same user | P1 |
| USR-02 | POST /user | Missing fields, wrong types, malformed JSON; wrong Content-Type | Negative | Malformed and wrong types → 400; wrong Content-Type → 415; missing optional fields → 200 (User has no required fields); never 500. Never send a body without `username` | P1 |
| USR-03 | POST /user/createWithArray | Create 1 and 5 users; malformed JSON, object instead of array, non-JSON body; wrong Content-Type | Equivalence partitioning | 200; each user readable; malformed JSON or an object instead of an array → any 4xx (known_issue DEV-28); non-JSON → 400; wrong Content-Type → 415 | P2 |
| USR-04 | POST /user/createWithList | Create 1 and 5 users; empty list; malformed JSON, object instead of array, non-JSON body; wrong Content-Type | Boundary values | 200; empty list handled; malformed JSON or an object instead of an array → any 4xx (known_issue DEV-28); non-JSON → 400; wrong Content-Type → 415 | P2 |
| USR-05 | GET /user/{username} | Existing user | Equivalence partitioning | 200; schema valid | P1 |
| USR-06 | GET /user/{username} | User does not exist | Negative | 404 | P1 |
| USR-07 | GET /user/{username} | Special characters and URL encoding in the username | Robustness | A created user is returned by its name (200); an unknown name → 404 | P2 |
| USR-08 | PUT /user/{username} | Update fields | Round-trip | 200; GET shows the changes | P1 |
| USR-09 | PUT /user/{username} | User does not exist | Negative | 404 per spec | P2 |
| USR-10 | DELETE /user/{username} | Delete, then GET; delete twice | State transitions | 200, then 404 | P1 |
| USR-11 | GET /user/login | Valid credentials | Equivalence partitioning | 200; X-Rate-Limit and X-Expires-After headers present | P1 |
| USR-12 | GET /user/login | Wrong password; unknown user | Negative | 400 per spec (likely 200: known_issue) | P2 |
| USR-13 | GET /user/logout | Log out after login | State transitions | 200 | P2 |
| USR-14 | PUT /user/{username} | Malformed or wrong-typed body; wrong Content-Type | Negative | 400; wrong Content-Type → 415 | P2 |

### Contract (added at M4.1, owner-approved 2026-12-06)
| ID | Operation | Scenario | Technique | Expected | Priority |
| --- | --- | --- | --- | --- | --- |
| CON-01 | all 20 operations | Schemathesis fuzzing of the pinned spec, positive data (fixed seed gating, random seed exploratory) | Property-based (fuzzing) | No 5xx; every response conforms to the spec plus the approved overrides; known deviations strict xfail | P1 |

### End-to-end and non-functional
| ID | Flow | Technique | Expected | Priority |
| --- | --- | --- | --- | --- |
| E2E-01 | Create user → log in → create pet → place order → check inventory → clean up | State transitions | Each step consistent with the previous one | P1 |
| E2E-02 | Pet sold out: order placed → pet set to sold → findByStatus=sold includes the pet | State transitions | Consistent across resources | P2 |
| NFR-01 | Response time on smoke tests | Soft assertion | p95 under 800 ms locally | P3 |
| NFR-02 | Optional k6 smoke: 5 virtual users for 1 minute (local only) | Load smoke | Error rate 0%; p95 under 500 ms | P3 |

## 11. Spec deviations to confirm in Phase 0 (M1.4; answered, evidence in docs/progress/M1.4.md)

- [x] Q1. POST /pet documents only 405. What does a valid create actually return (expected 200)? Answered: 200 with the Pet (DEV-01).
- [x] Q2. PUT /pet and the user write operations document no success code. Confirm the actual codes. Answered: every write returns 200; PUT on a missing pet or user creates it (DEV-02..08, 15, 24).
- [x] Q3. GET /user/login with wrong credentials: 400 per spec, or 200 with a session string? Answered: 200 with a session string, local and public (DEV-22).
- [x] Q4. GET /pet/findByStatus with an invalid status: 400 per spec, or 200 with an empty list? Answered: 200 with an empty list, local and public (DEV-19).
- [x] Q5. Malformed JSON on POST /pet: 400 or 405, or a 500 error? Answered: malformed 400, wrong types 500, nulls 200 (DEV-16, 17).
- [x] Q6. GET /store/order/{orderId} with ID 11 or higher: what does it actually return? Answered: 404, local and public; 0 and -1 too (DEV-13, 14).
- [x] Q7. Is api_key enforced on GET /pet/{petId} and DELETE /pet/{petId}, or ignored? Answered: ignored (DEV-11).
- [x] Q8. Does the Docker image behave the same as the public site for all of the above? Answered: yes, for everything probed on both sides.
