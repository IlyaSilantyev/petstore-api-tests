# Known deviations

Every difference between the pinned spec (`openapi/swagger.json`, 1.0.9) and real behaviour, or defect in the spec
itself. Tests that hit one are marked `known_issue` with the ticket link (CLAUDE.md rule 7).
Classes were proposed by the spec-analyst and approved by the owner at gate G1 (2026-12-03). Each deviation has a
GitHub issue (label `deviation` plus its class); review dates are quarterly.

- M1.2 logged the spec defects found by reading and linting (DEV-01 to DEV-13).
- M1.4 (2026-12-02) added the behavioural evidence (`docs/evidence/M1.4/`, local image 1.0.9 and a few public GETs)
  and new deviations DEV-14 to DEV-26. Public = `https://petstore.swagger.io/v2`, GET only.
- M2.5 (2026-12-04) added DEV-27, found by the smoke suite under parallel workers (not by the M1.4 probes); its
  class was approved by the owner on 2026-12-04.
- M2.6 (2026-12-04) added DEV-28, found by the G2 reviewer (F3) and confirmed locally (`docs/evidence/M2.6/`);
  ticket and class approved by the owner at G2. The 415 evidence for G2 F2 extends DEV-09.

## Summary

| ID | Title | Class | Scenario IDs | Ticket |
| --- | --- | --- | --- | --- |
| DEV-01 | POST /pet documents no success response | spec defect | PET-01..03, PET-05, PET-06, E2E-01 | [#4](https://github.com/IlyaSilantyev/petstore-api-tests/issues/4) |
| DEV-02 | PUT /pet documents no success response | spec defect | PET-07, PET-24, STO-02, E2E-02 | [#5](https://github.com/IlyaSilantyev/petstore-api-tests/issues/5) |
| DEV-03 | POST /pet/{petId} documents no success or 404 | spec defect | PET-17, PET-18 | [#6](https://github.com/IlyaSilantyev/petstore-api-tests/issues/6) |
| DEV-04 | DELETE /pet/{petId} documents no success response | spec defect | PET-19, PET-21, PET-24, E2E-01 | [#7](https://github.com/IlyaSilantyev/petstore-api-tests/issues/7) |
| DEV-05 | DELETE /store/order/{orderId} documents no success response | spec defect | STO-09, STO-10, E2E-01 | [#8](https://github.com/IlyaSilantyev/petstore-api-tests/issues/8) |
| DEV-06 | PUT /user/{username} documents no success response | spec defect | USR-08 | [#9](https://github.com/IlyaSilantyev/petstore-api-tests/issues/9) |
| DEV-07 | DELETE /user/{username} documents no success response | spec defect | USR-10, E2E-01 | [#10](https://github.com/IlyaSilantyev/petstore-api-tests/issues/10) |
| DEV-08 | User creates and logout document only `default` | spec defect | USR-01..04, USR-13, E2E-01 | [#11](https://github.com/IlyaSilantyev/petstore-api-tests/issues/11) |
| DEV-09 | No 4xx response has a schema; error bodies are inconsistent | spec defect | linked: PET-05, PET-15, PET-20, PET-25, STO-06, STO-12, USR-02..04, USR-06, USR-10, USR-14 (415: PET-05, PET-25, STO-06, USR-02..04, USR-14; 406: STO-12); uploadImage 400: CON-01 (override, no mark); every other negative test validates its error body under this deviation without a link | [#12](https://github.com/IlyaSilantyev/petstore-api-tests/issues/12) |
| DEV-10 | `$ref` sibling `xml` in Pet.tags.items | spec defect | PET-03 | [#13](https://github.com/IlyaSilantyev/petstore-api-tests/issues/13) |
| DEV-11 | Documented security (api_key, petstore_auth) is not enforced | accept as known issue | PET-21, STO-11 | [#14](https://github.com/IlyaSilantyev/petstore-api-tests/issues/14) |
| DEV-12 | 11 operations have no description | accept as known issue | none | [#15](https://github.com/IlyaSilantyev/petstore-api-tests/issues/15) |
| DEV-13 | orderId documented as 1..10; not enforced, and contradicts placeOrder | spec defect | STO-03, STO-04, STO-07, STO-08, STO-09, E2E-01, E2E-02 | [#16](https://github.com/IlyaSilantyev/petstore-api-tests/issues/16) |
| DEV-14 | Non-numeric or overflowing path IDs return 404 with a Java exception, not 400 | product defect | PET-16, STO-08, STO-10, PET-27, PET-28 | [#17](https://github.com/IlyaSilantyev/petstore-api-tests/issues/17) |
| DEV-15 | PUT /pet creates the pet when it does not exist (no 404) | product defect | PET-08 | [#18](https://github.com/IlyaSilantyev/petstore-api-tests/issues/18) |
| DEV-16 | Wrong-typed JSON fields return 500 | product defect | PET-05, PET-09, PET-25, STO-05, STO-06, USR-02, USR-14 | [#19](https://github.com/IlyaSilantyev/petstore-api-tests/issues/19) |
| DEV-17 | Pet required fields and status enum are not validated | product defect | PET-04, PET-05, PET-25, PET-27 | [#20](https://github.com/IlyaSilantyev/petstore-api-tests/issues/20) |
| DEV-18 | Order quantity, status and missing fields are not validated | product defect | STO-05, STO-06 | [#21](https://github.com/IlyaSilantyev/petstore-api-tests/issues/21) |
| DEV-19 | findByStatus with an invalid or missing status returns 200 [] | accept as known issue | PET-12 | [#22](https://github.com/IlyaSilantyev/petstore-api-tests/issues/22) |
| DEV-20 | findByStatus honours only the first value of a repeated `status` (spec: `collectionFormat: multi`) | product defect | PET-11 | [#23](https://github.com/IlyaSilantyev/petstore-api-tests/issues/23) |
| DEV-21 | findByTags with no or empty `tags` returns 200 [] | accept as known issue | PET-26 | [#24](https://github.com/IlyaSilantyev/petstore-api-tests/issues/24) |
| DEV-22 | GET /user/login accepts any credentials, even none | accept as known issue | USR-12 | [#25](https://github.com/IlyaSilantyev/petstore-api-tests/issues/25) |
| DEV-23 | GET /user/login body is an object (spec: string); X-Expires-After is not date-time | spec defect | USR-11, USR-13, E2E-01, CON-01 | [#26](https://github.com/IlyaSilantyev/petstore-api-tests/issues/26) |
| DEV-24 | PUT /user/{username} creates the user when it does not exist (no 404) | product defect | USR-09 | [#27](https://github.com/IlyaSilantyev/petstore-api-tests/issues/27) |
| DEV-25 | uploadImage accepts a missing file, any file type and a non-existent pet | product defect | PET-23 | [#28](https://github.com/IlyaSilantyev/petstore-api-tests/issues/28) |
| DEV-26 | 400 on GET and DELETE /user/{username} cannot be produced | spec defect | USR-07, USR-10 | [#29](https://github.com/IlyaSilantyev/petstore-api-tests/issues/29) |
| DEV-27 | Collection reads return 500 while pets are written concurrently | product defect | PET-10, PET-13, STO-01, USR-01, USR-10 | [#35](https://github.com/IlyaSilantyev/petstore-api-tests/issues/35) |
| DEV-28 | createWithArray and createWithList return 500 on malformed JSON (POST /user: 400) | product defect | USR-03, USR-04 | [#37](https://github.com/IlyaSilantyev/petstore-api-tests/issues/37) |

Counts: 28 deviations; classes (DEV-01 to DEV-26 approved at G1, DEV-27 by the owner on 2026-12-04, DEV-28 at G2 on 2026-12-04): **13 spec defect, 10 product defect, 5 accept as known issue**.

## Entries

### DEV-01: POST /pet documents no success response
- Operation: POST /pet        - Scenario IDs: PET-01, PET-02, PET-03, PET-05, PET-06, E2E-01
- Spec says: only `405 Invalid input`   - Actual (local): valid create → `200` with the Pet body (JSON and XML);
  malformed JSON → `400 {"code":400,"type":"unknown","message":"bad input"}`; `Content-Type: text/plain` → `415`;
  405 was never produced   - Actual (public): not probed (write)
- Evidence: docs/evidence/M1.4/Q1-local.txt, Q5-local.txt, PET-03-xml-local.txt, PET-04-local.txt; lint (docs/spec-lint.md)
- Class: spec defect (the server behaves sensibly; the spec omits 200, 400 and 415 and documents a 405 that never occurs)
- Test impact: assert 200 and validate the body against `definitions.Pet`; not known_issue for the 200 itself,
  but link DEV-01 in the test so the missing documented response is visible
- Ticket: [#4](https://github.com/IlyaSilantyev/petstore-api-tests/issues/4)        - Review date: 2027-03-03

### DEV-02: PUT /pet documents no success response
- Operation: PUT /pet        - Scenario IDs: PET-07, PET-24, STO-02, E2E-02
- Spec says: 400, 404, 405 only   - Actual (local): update → `200` with the Pet body; malformed JSON → `400 bad input`;
  404 and 405 never produced (see DEV-15, DEV-17)   - Actual (public): not probed (write)
- Evidence: docs/evidence/M1.4/Q2-local.txt, PET-09-putpet-invalid-local.txt
- Class: spec defect
- Test impact: assert 200 and validate against `definitions.Pet`; link DEV-02
- Ticket: [#5](https://github.com/IlyaSilantyev/petstore-api-tests/issues/5)        - Review date: 2027-03-03

### DEV-03: POST /pet/{petId} (form update) documents no success or 404
- Operation: POST /pet/{petId}        - Scenario IDs: PET-17, PET-18
- Spec says: only `405 Invalid input`   - Actual (local): update → `200` ApiResponse
  `{"code":200,"type":"unknown","message":"<petId>"}`; unknown pet → `404 {"code":404,"type":"unknown","message":"not found"}`;
  invalid status → 200 (DEV-17); 405 never produced   - Actual (public): not probed (write)
- Evidence: docs/evidence/M1.4/PET-17-18-formupdate-local.txt
- Class: spec defect
- Test impact: PET-17 asserts 200 + ApiResponse schema; PET-18 asserts 404; both link DEV-03
- Ticket: [#6](https://github.com/IlyaSilantyev/petstore-api-tests/issues/6)        - Review date: 2027-03-03

### DEV-04: DELETE /pet/{petId} documents no success response
- Operation: DELETE /pet/{petId}        - Scenario IDs: PET-19, PET-21, PET-24, E2E-01
- Spec says: 400, 404 only   - Actual (local): `200` ApiResponse `{"code":200,"type":"unknown","message":"<petId>"}`;
  second delete → `404` with an **empty body**   - Actual (public): not probed (write)
- Evidence: docs/evidence/M1.4/PET-19-20-delete-local.txt, Q7-local.txt
- Class: spec defect
- Test impact: assert 200 + ApiResponse schema; link DEV-04
- Ticket: [#7](https://github.com/IlyaSilantyev/petstore-api-tests/issues/7)        - Review date: 2027-03-03

### DEV-05: DELETE /store/order/{orderId} documents no success response
- Operation: DELETE /store/order/{orderId}        - Scenario IDs: STO-09, STO-10, E2E-01
- Spec says: 400, 404 only   - Actual (local): `200` ApiResponse; second delete → `404 {"code":404,"type":"unknown","message":"Order Not Found"}`
  - Actual (public): not probed (write)
- Evidence: docs/evidence/M1.4/STO-09-10-delete-order-local.txt
- Class: spec defect
- Test impact: assert 200 + ApiResponse schema; link DEV-05
- Ticket: [#8](https://github.com/IlyaSilantyev/petstore-api-tests/issues/8)        - Review date: 2027-03-03

### DEV-06: PUT /user/{username} documents no success response
- Operation: PUT /user/{username}        - Scenario IDs: USR-08
- Spec says: 400, 404 only   - Actual (local): `200` ApiResponse `{"code":200,"type":"unknown","message":"<user id>"}`,
  GET shows the change   - Actual (public): not probed (write)
- Evidence: docs/evidence/M1.4/Q2-user-local.txt
- Class: spec defect
- Test impact: assert 200 + ApiResponse schema; link DEV-06
- Ticket: [#9](https://github.com/IlyaSilantyev/petstore-api-tests/issues/9)        - Review date: 2027-03-03

### DEV-07: DELETE /user/{username} documents no success response
- Operation: DELETE /user/{username}        - Scenario IDs: USR-10, E2E-01
- Spec says: 400, 404 only   - Actual (local): `200` ApiResponse (`message` = username); second delete → `404` with an
  empty body   - Actual (public): not probed (write)
- Evidence: docs/evidence/M1.4/Q2-user-local.txt
- Class: spec defect
- Test impact: assert 200 + ApiResponse schema; link DEV-07
- Ticket: [#10](https://github.com/IlyaSilantyev/petstore-api-tests/issues/10)        - Review date: 2027-03-03

### DEV-08: User creates and logout document only `default`
- Operation: POST /user, POST /user/createWithArray, POST /user/createWithList, GET /user/logout
- Scenario IDs: USR-01, USR-02, USR-03, USR-04, USR-13, E2E-01
- Spec says: `default: successful operation` (no status code, no schema)   - Actual (local): all four → `200`
  ApiResponse (POST /user `message` = id; createWith* and logout `message` = "ok"; empty list → 200 "ok")
  - Actual (public): not probed (POST is a write; logout not needed for Q8)
- Evidence: docs/evidence/M1.4/Q2-user-local.txt, USR-13-logout-local.txt
- Class: spec defect (`default` labelled as success documents every status, including 500)
- Test impact: assert exactly 200 + ApiResponse schema (do not accept any status because of `default`); link DEV-08
- Ticket: [#11](https://github.com/IlyaSilantyev/petstore-api-tests/issues/11)        - Review date: 2027-03-03

### DEV-09: No 4xx response has a schema; error bodies are inconsistent
- Operation: all 20 operations        - Scenario IDs: PET-05, PET-15, PET-20, PET-25, STO-06, STO-12, USR-02, USR-03, USR-04, USR-06, USR-10, USR-14 (linked; 415: PET-05, PET-25, STO-06, USR-02, USR-03, USR-04, USR-14; 406: STO-12; both G3), CON-01 (uploadImage 400 override, G4; no mark). Every other negative test validates its error body under this deviation's override rows without a link
- Spec says: 23 of 36 documented responses (every 400/404/405) have no `schema`
- Actual (local): three shapes: not-found lookups `{"code":1,"type":"error","message":"Pet not found"}`; other errors
  `{"code":<status>,"type":"unknown","message":...}`; DELETE /pet and DELETE /user 404 → **empty body**
- Actual (public): same shapes for GET /pet/abc, /pet/<random>, /store/order/11
- Evidence: docs/evidence/M1.4/PET-15-local.txt, PET-16-getpet-ids-local.txt, PET-19-20-delete-local.txt, Q6-public.txt;
  docs/evidence/M2.6/415-text-plain-local.txt (G2 F2)
- Undocumented 4xx (G2 F2, M2.6): `Content-Type: text/plain` on every operation with a request body → `415` with an
  ApiResponse body (`{"code":415,"type":"unknown"}`, on the user and order operations with a Jersey `MessageException`
  text in `message`; `<apiResponse>` under `Accept: application/xml`). Accepted by override rows citing DEV-09 (POST
  /pet keeps its G2 pre-review DEV-01 row). Rows approved by the owner on 2026-12-04
- Also DEV-09 (owner, 2026-12-04): POST /user/createWithArray and /createWithList with a body that is not JSON at
  all → `400 {"code":400,"type":"unknown","message":"bad input"}` (correct behaviour, undocumented); override rows
  cite DEV-09. Evidence: docs/evidence/M2.6/DEV-28-createWith-malformed-local.txt. Truncated JSON → 500 is DEV-28
- Also DEV-09 (owner, G4 on 2026-12-06; NEW-1 of the M4.1 contract stage, CON-01): POST /pet/{petId}/uploadImage
  with a multipart body that has zero parts (only the close delimiter, or empty) → `400 {"code":400,"type":"unknown",
  "message":"org.jvnet.mimepull.MIMEParsingException: Missing start boundary"}`, whether or not the pet exists (the
  parse fails before the lookup); one empty part → 200 (DEV-25). Malformed under RFC 2046, so a 400 is reasonable;
  undocumented (the spec lists only 200). The message leaks a Java exception class name (same pattern as DEV-14).
  Override row cites DEV-09. Evidence: docs/evidence/M4.5/uploadImage-zero-parts-local.txt
- Class: spec defect (rule 6 cannot be applied to errors)
- Test impact: validate non-empty error bodies against `definitions.ApiResponse` (they match it); allow an empty body
  on any 4xx (G2 pre-review 2026-12-03, was: only on DELETE 404); do not assert `code` equals the HTTP status
- Ticket: [#12](https://github.com/IlyaSilantyev/petstore-api-tests/issues/12)        - Review date: 2027-03-03

### DEV-10: `$ref` with a sibling `xml` in Pet.tags.items
- Operation: definitions.Pet        - Scenario IDs: PET-03
- Spec says: `{"xml": {"name": "tag"}, "$ref": "#/definitions/Tag"}`; tooling ignores the sibling
- Actual (local): XML round-trip works and the server uses `<tags><tag>…</tag></tags>`   - Actual (public): not probed (write)
- Evidence: Spectral `no-$ref-siblings`; docs/evidence/M1.4/PET-03-xml-local.txt
- Class: spec defect (harmless for JSON)
- Test impact: PET-03 compares parsed XML values, not element names from a generated schema; not known_issue
- Ticket: [#13](https://github.com/IlyaSilantyev/petstore-api-tests/issues/13)        - Review date: 2027-03-03

### DEV-11: Documented security (api_key, petstore_auth) is not enforced
- Operation: GET /pet/{petId}, DELETE /pet/{petId}, GET /store/inventory (api_key); all petstore_auth operations
- Scenario IDs: PET-21, STO-11 (and every pet write)
- Spec says: api_key on getPetById and getInventory, OAuth2 implicit (authorizationUrl on the public site) on 7
  operations; no 401/403 is documented
- Actual (local): GET /pet/{id} and GET /store/inventory with no key, `wrong-key` and `special-key` → 200;
  DELETE /pet/{id} with no key, `wrong-key`, `special-key` → 200; every pet write succeeds without a token
- Actual (public): GET /pet/<random> with no key → 404 (not 401); GET /store/inventory with no key → 200
- Evidence: docs/evidence/M1.4/Q7-local.txt, Q7-public.txt
- Class: accept as known issue (sample server; no token endpoint exists, so tests cannot supply OAuth2)
- Test impact: PET-21/STO-11 assert rejection (401 or 403) of absent and invalid keys, marked known_issue; the client
  still sends `api_key: special-key` where the spec requires it
- Ticket: [#14](https://github.com/IlyaSilantyev/petstore-api-tests/issues/14)        - Review date: 2027-03-03

### DEV-12: 11 operations have no description
- Operation: see docs/spec-lint.md        - Scenario IDs: none
- Spec says: `summary` only   - Actual: n/a   - Actual (public): n/a
- Evidence: Spectral `operation-description` × 11
- Class: accept as known issue (documentation only)
- Test impact: none
- Ticket: [#15](https://github.com/IlyaSilantyev/petstore-api-tests/issues/15)        - Review date: 2027-03-03

### DEV-13: orderId documented as 1..10; not enforced, and contradicts placeOrder
- Operation: GET /store/order/{orderId}        - Scenario IDs: STO-03, STO-04, STO-07, STO-08, STO-09, E2E-01, E2E-02
- Spec says: `minimum: 1, maximum: 10`, "Other values will generate exceptions"; 400 "Invalid ID supplied"
- Actual (local): 1 and 10 (seed orders) → 200; 0, -1, 11 → `404 Order not found` (no 400, no exception);
  an order created with a random 64-bit id → 200 on GET
- Actual (public): 11 → `404 {"code":1,"type":"error","message":"Order not found"}`
- Evidence: docs/evidence/M1.4/Q6-local.txt, Q6-public.txt
- Class: spec defect (the documented range contradicts placeOrder and our random-ID rule)
- Test impact: tests create their own orders with random IDs, so **request-side validation of orderId against the
  spec must be disabled** (a spec-driven request validator would reject IDs > 10); STO-08 asserts 400 for 0 and -1 per spec, marked
  known_issue; 11 → 404 when no such order exists
- Ticket: [#16](https://github.com/IlyaSilantyev/petstore-api-tests/issues/16)        - Review date: 2027-03-03

### DEV-14: Non-numeric or overflowing path IDs return 404 with a Java exception, not 400
- Operation: GET, POST, DELETE /pet/{petId}; GET, DELETE /store/order/{orderId}
- Scenario IDs: PET-16, STO-08, STO-10, PET-27, PET-28
- Spec says: `400 Invalid ID supplied`
- Actual (local): `/pet/abc`, `/pet/99999999999999999999`, `/store/order/abc` → `404 {"code":404,"type":"unknown","message":"java.lang.NumberFormatException: For input string: \"abc\""}`
- Actual (public): GET /pet/abc → same 404 and message
- Evidence: docs/evidence/M1.4/PET-16-getpet-ids-local.txt, PET-16-getpet-ids-public.txt, STO-09-10-delete-order-local.txt, PET-17-18-formupdate-local.txt
- Class: product defect (wrong status and leaks an internal exception)
- Test impact: assert 400, marked known_issue; also assert the body does not contain "Exception" (known_issue). Exception (G3, P-11): POST /pet/{petId} (PET-27) asserts 405, its only documented error
- Ticket: [#17](https://github.com/IlyaSilantyev/petstore-api-tests/issues/17)        - Review date: 2027-03-03

### DEV-15: PUT /pet creates the pet when it does not exist (no 404)
- Operation: PUT /pet        - Scenario IDs: PET-08
- Spec says: `404 Pet not found`   - Actual (local): unknown id → `200` and the pet now exists (GET 200);
  body without `id` → `200` and a new pet with the next sequential id   - Actual (public): not probed (write)
- Evidence: docs/evidence/M1.4/Q2-local.txt, PET-09-putpet-invalid-local.txt
- Class: product defect (upsert instead of update)
- Test impact: PET-08 asserts 404, marked known_issue; its fixture must delete the random ID afterwards because the
  call creates the pet
- Ticket: [#18](https://github.com/IlyaSilantyev/petstore-api-tests/issues/18)        - Review date: 2027-03-03

### DEV-16: Wrong-typed JSON fields return 500
- Operation: POST /pet, PUT /pet, POST /store/order, POST /user, PUT /user/{username}
- Scenario IDs: PET-05, PET-09, PET-25, STO-05, STO-06, USR-02, USR-14
- Spec says: 405 (POST /pet), 400 (PUT /pet, POST /store/order, PUT /user), `default` (POST /user)
- Actual (local): `"id":"abc"`, int64 overflow id, `"name":123`, `"quantity":"many"` → `500 {"code":500,"type":"unknown","message":"something bad happened"}`
  (malformed JSON, by contrast, → 400 "bad input")   - Actual (public): not probed (write)
- Evidence: docs/evidence/M1.4/Q5-local.txt, PET-09-putpet-invalid-local.txt, STO-05-06-order-invalid-local.txt, USR-02-local.txt, USR-400-probes-local.txt
- Class: product defect (a 500 for client input)
- Test impact: assert the documented 4xx, marked known_issue; never assert 500
- Ticket: [#19](https://github.com/IlyaSilantyev/petstore-api-tests/issues/19)        - Review date: 2027-03-03

### DEV-17: Pet required fields and status enum are not validated
- Operation: POST /pet, PUT /pet, POST /pet/{petId}        - Scenario IDs: PET-04, PET-05, PET-25, PET-27
- Spec says: `required: [name, photoUrls]`; status enum available/pending/sold; 405 "Invalid input" / "Validation exception"
- Actual (local): missing name and photoUrls → 200, stored without name; all-null body → 200 and a pet with a generated
  id; `"status":"bogus"` → 200 and stored (then returned by findByStatus=bogus); PUT without name wipes it; form
  `status=bogus` → 200   - Actual (public): writes not probed; GET /store/inventory shows keys such as "string" and
  "peric", so invalid statuses are stored there too
- Evidence: docs/evidence/M1.4/PET-04-local.txt, Q5-local.txt, Q4-local.txt, PET-09-putpet-invalid-local.txt, PET-17-18-formupdate-local.txt, Q7-public.txt
- Class: product defect
- Test impact: assert 405 per spec, marked known_issue; fixtures delete what the call created; never read shared
  inventory counts on public (STO-02 is local only already)
- Ticket: [#20](https://github.com/IlyaSilantyev/petstore-api-tests/issues/20)        - Review date: 2027-03-03

### DEV-18: Order quantity, status and missing fields are not validated
- Operation: POST /store/order        - Scenario IDs: STO-05, STO-06
- Spec says: `400 Invalid Order`; status enum placed/approved/delivered
- Actual (local): `quantity:-5, status:"bogus"` → 200 and stored; `{"id":<n>}` only → 200 with petId 0, quantity 0
  - Actual (public): not probed (write)
- Evidence: docs/evidence/M1.4/STO-05-06-order-invalid-local.txt
- Class: product defect
- Test impact: assert 400, marked known_issue; delete the created order in the fixture
- Ticket: [#21](https://github.com/IlyaSilantyev/petstore-api-tests/issues/21)        - Review date: 2027-03-03

### DEV-19: findByStatus with an invalid or missing status returns 200 []
- Operation: GET /pet/findByStatus        - Scenario IDs: PET-12
- Spec says: `400 Invalid status value`; `status` required
- Actual (local): `status=bogus` → 200 with pets stored under that status (see DEV-17), `status=` → 200 [],
  no parameter → 200 []   - Actual (public): `status=qa_m14_bogus` → 200 []
- Evidence: docs/evidence/M1.4/Q4-local.txt, Q4-public.txt
- Class: accept as known issue (lenient filter; consistent with DEV-17; low risk)
- Test impact: assert 400 per spec, marked known_issue
- Ticket: [#22](https://github.com/IlyaSilantyev/petstore-api-tests/issues/22)        - Review date: 2027-03-03

### DEV-20: findByStatus honours only the first value of a repeated `status`
- Operation: GET /pet/findByStatus (findByTags has the same declaration, not probed)        - Scenario IDs: PET-11
- Spec says: `type: array, collectionFormat: multi` (i.e. `?status=sold&status=pending`) → union
- Actual (local): `status=sold&status=pending` → sold only; `status=pending&status=sold` → pending only;
  `status=sold,pending` (csv) → union   - Actual (public): not probed (kept the public GETs to the Q list)
- Evidence: docs/evidence/M1.4/PET-11-multistatus-local.txt
- Class: product defect (owner decision at G1: the server must honour `collectionFormat: multi`; the spec stays)
- Test impact: the client sends `multi` per spec; PET-11 asserts the union, marked known_issue
- Ticket: [#23](https://github.com/IlyaSilantyev/petstore-api-tests/issues/23)        - Review date: 2027-03-03

### DEV-21: findByTags with no or empty `tags` returns 200 []
- Operation: GET /pet/findByTags        - Scenario IDs: PET-26
- Spec says: `400 Invalid tag value`; `tags` required   - Actual (local): no parameter → 200 []; `tags=` → 200 [];
  an existing tag → 200 with our pet   - Actual (public): not probed
- Evidence: docs/evidence/M1.4/PET-13-findByTags-local.txt
- Class: accept as known issue (deprecated operation, P3)
- Test impact: PET-26 (approved at G1) asserts 400, marked known_issue
- Ticket: [#24](https://github.com/IlyaSilantyev/petstore-api-tests/issues/24)        - Review date: 2027-03-03

### DEV-22: GET /user/login accepts any credentials, even none
- Operation: GET /user/login        - Scenario IDs: USR-12
- Spec says: `400 Invalid username/password supplied`; both parameters required
- Actual (local): wrong password, unknown user and no parameters → `200` with a session message and the rate headers
- Actual (public): unknown user + wrong password → 200 "logged in user session:…"
- Evidence: docs/evidence/M1.4/Q3-local.txt, Q3-public.txt
- Class: accept as known issue (the sample server performs no credential check)
- Test impact: assert 400, marked known_issue
- Ticket: [#25](https://github.com/IlyaSilantyev/petstore-api-tests/issues/25)        - Review date: 2027-03-03

### DEV-23: GET /user/login body is an object, and X-Expires-After is not date-time
- Operation: GET /user/login        - Scenario IDs: USR-11, USR-13, E2E-01, CON-01
- Spec says: 200 `schema: {type: string}`; header `X-Expires-After` `format: date-time`
- Actual (local): body `{"code":200,"type":"unknown","message":"logged in user session:<n>"}` (Content-Type
  application/json); `X-Expires-After: Wed Dec 02 17:03:39 UTC 2026` (Java `Date.toString`, not RFC 3339);
  `X-Rate-Limit: 5000`   - Actual (public): same body shape and header formats
- Evidence: docs/evidence/M1.4/Q3-local.txt, Q3-public.txt
- Class: spec defect (the documented schema and format do not match a consistent implementation)
- Test impact: USR-11 asserts header presence; body schema and header format checks are marked known_issue
- Ticket: [#26](https://github.com/IlyaSilantyev/petstore-api-tests/issues/26)        - Review date: 2027-03-03

### DEV-24: PUT /user/{username} creates the user when it does not exist (no 404)
- Operation: PUT /user/{username}        - Scenario IDs: USR-09
- Spec says: `404 User not found`   - Actual (local): unknown username → 200 and the user then exists (GET 200)
  - Actual (public): not probed (write)
- Evidence: docs/evidence/M1.4/Q2-user-local.txt
- Class: product defect (upsert)
- Test impact: assert 404, marked known_issue; the fixture deletes the username afterwards
- Ticket: [#27](https://github.com/IlyaSilantyev/petstore-api-tests/issues/27)        - Review date: 2027-03-03

### DEV-25: uploadImage accepts a missing file, any file type and a non-existent pet
- Operation: POST /pet/{petId}/uploadImage        - Scenario IDs: PET-23
- Spec says: only 200 documented; `file` is a formData file; implied 4xx for invalid input
- Actual (local): no file → 200 "Uploaded null, 0 bytes"; empty PNG → 200; text file → 200; unknown petId → 200 and
  the pet is still not found afterwards   - Actual (public): not probed (write)
- Evidence: docs/evidence/M1.4/PET-22-23-upload-local.txt
- Class: product defect (at least the unknown pet should be 404)
- Test impact: PET-23 asserts 4xx, marked known_issue
- Ticket: [#28](https://github.com/IlyaSilantyev/petstore-api-tests/issues/28)        - Review date: 2027-03-03

### DEV-26: 400 on GET and DELETE /user/{username} cannot be produced
- Operation: GET /user/{username}, DELETE /user/{username}        - Scenario IDs: USR-07, USR-10 (G3: whitespace-only username → 404, `deviation_link`; NEW-USR-1/3 dropped at G1)
- Spec says: `400 Invalid username supplied`   - Actual (local): whitespace-only and percent-encoded special usernames
  → 404 (GET with error body, DELETE empty)   - Actual (public): not probed
- Evidence: docs/evidence/M1.4/USR-400-probes-local.txt
- Note (G4, 2026-12-06; seen by the M4.1 contract stage): a username with a NUL character in the path
  (`GET`/`DELETE /user/%00x`) gets a Jetty-level HTML `400 Bad Message` from the servlet container, before the
  application. That is not an API response (no ApiResponse body, not produced by the operation), so it does not
  satisfy the documented 400 and the two 400 rows stay GAP
- Class: spec defect (documented response with no reachable trigger; any string is a valid username)
- Test impact: the two 400 rows stay GAP with this reference (NEW-USR-1/3 were dropped at G1). Since G3 (P-01) the
  404 the server returns is asserted as passing rows with `deviation_link("DEV-26")`: USR-07 T2 and USR-10
  `whitespace-only`
- Ticket: [#29](https://github.com/IlyaSilantyev/petstore-api-tests/issues/29)        - Review date: 2027-03-03

### DEV-27: Collection reads return 500 while pets are written concurrently
- Operation: GET /pet/findByStatus, GET /pet/findByTags, GET /store/inventory (seen once each on POST /user and a
  cleanup DELETE /user/{username})        - Scenario IDs: PET-10, PET-13, STO-01, USR-01, USR-10 (cleanup)
- Spec says: 200 (and 400 for invalid input); no 5xx documented
- Actual (local): while other clients add or delete pets at the same time, collection reads sometimes return
  `500 {"code":500,"type":"unknown","message":"something bad happened"}`. Smoke at `-n 4`: about 1 run in 8 to 10
  fails (over about 230 runs: findByStatus 12x, getInventory 5x, POST /user 1x, one cleanup DELETE /user 500).
  3 threads adding and deleting pets plus 1 reader: findByStatus 500 2x, findByTags 3x, getInventory 7x. With no
  concurrent writers: findByStatus 200 on 300 of 300 calls; smoke at `-n 1`: 20 of 20 runs pass. Likely cause: the
  in-memory store is not safe for concurrent iteration and modification   - Actual (public): not probed
  (concurrent writes are out of scope for the public site)
- Found in M2.5 (smoke suite under `-n 4`), not in the M1.4 behavioural probes
- Evidence: docs/progress/M2.5.md ("Blocker" and "Owner decisions"); docs/evidence/M2.5/DEV-27-race-local.txt
  (`scripts/probe_dev27.py`, 3 writers + 1 reader x 300 rounds: findByStatus 500 3x, findByTags 10x, getInventory
  3x; 0 of 900 reads failed with no writers)
- Class: product defect (a valid read must not fail because of concurrent writes)
- Test impact: suites run against `local` with one xdist worker (`WORKERS ?= 1` in the Makefile) until the server is
  fixed or each worker gets its own container; tests stay parallel-safe. Not known_issue (the failure is
  intermittent, so a strict xfail would XPASS on most runs). No retry on 500 (rule 4)
- Note (M3 review, 2026-12-06): with `-n 4` against one container, PET-01 `no-id` (POST /pet without an `id`, so the
  server generates a small sequential one) got 500 in 2 of 6 runs. Check id-less creates first when WORKERS > 1 is
  revisited; tests must not assume server-generated ids are unique across workers
- Ticket: [#35](https://github.com/IlyaSilantyev/petstore-api-tests/issues/35)        - Review date: 2027-03-04

### DEV-28: createWithArray and createWithList return 500 on malformed JSON
- Operation: POST /user/createWithArray, POST /user/createWithList        - Scenario IDs: USR-03, USR-04 (negative
  variants)
- Spec says: `default` only (DEV-08)   - Actual (local): truncated JSON (`[{"username":"x"`) → `500 {"code":500,
  "type":"unknown","message":"something bad happened"}`; a JSON object where an array is expected → `500`; a body
  that is not JSON at all (`not json`) → `400 bad input`; POST /user with the same truncated JSON → `400 bad input`;
  nothing is stored   - Actual (public): not probed (write)
- Found by the G2 reviewer (F3); confirmed in M2.6
- Evidence: docs/evidence/M2.6/DEV-28-createWith-malformed-local.txt
- Class: product defect (a 500 for client input; the sibling POST /user answers 400)
- Test impact: assert a 4xx, marked known_issue; never assert 500 (no override row for the 500). The `400` for a
  non-JSON body is correct behaviour and is accepted by override rows citing DEV-09 (owner, 2026-12-04)
- Ticket: [#37](https://github.com/IlyaSilantyev/petstore-api-tests/issues/37)        - Review date: 2027-03-04
