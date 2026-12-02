# Known deviations

Every difference between the pinned spec (`openapi/swagger.json`, 1.0.9) and real behaviour, or defect in the spec
itself. Tests that hit one are marked `known_issue` with the ticket link (CLAUDE.md rule 7).
Classes are **proposed** by the spec-analyst; the owner decides at gate G1, then the lead fills in tickets and dates.

- M1.2 logged the spec defects found by reading and linting (DEV-01 to DEV-13); actual behaviour "to confirm in M1.4".
- M1.4 adds behavioural evidence (`docs/evidence/M1.4/`) and new deviations.

## Spec defects (M1.2: reading and lint)

### DEV-01: POST /pet documents no success response
- Operation: POST /pet        - Scenario IDs: PET-01, PET-02, PET-03, PET-04
- Spec says: only `405 Invalid input`   - Actual (local): to confirm in M1.4   - Actual (public): not probed (write)
- Evidence: Spectral `operation-success-response` at `paths./pet.post.responses` (docs/spec-lint.md)
- Proposed class: spec defect (a create endpoint with no documented success response; response schema unknown to validators)
- Test impact: to decide after M1.4
- Ticket: TBD at G1        - Review date: TBD at G1

### DEV-02: PUT /pet documents no success response
- Operation: PUT /pet        - Scenario IDs: PET-07
- Spec says: 400, 404, 405 only   - Actual (local): to confirm in M1.4   - Actual (public): not probed (write)
- Evidence: Spectral `operation-success-response` at `paths./pet.put.responses`
- Proposed class: spec defect
- Test impact: to decide after M1.4
- Ticket: TBD at G1        - Review date: TBD at G1

### DEV-03: POST /pet/{petId} (form update) documents no success response
- Operation: POST /pet/{petId}        - Scenario IDs: PET-17
- Spec says: only `405 Invalid input`   - Actual (local): to confirm in M1.4   - Actual (public): not probed (write)
- Evidence: Spectral `operation-success-response` at `paths./pet/{petId}.post.responses`
- Proposed class: spec defect
- Test impact: to decide after M1.4
- Ticket: TBD at G1        - Review date: TBD at G1

### DEV-04: DELETE /pet/{petId} documents no success response
- Operation: DELETE /pet/{petId}        - Scenario IDs: PET-19
- Spec says: 400, 404 only   - Actual (local): to confirm in M1.4   - Actual (public): not probed (write)
- Evidence: Spectral `operation-success-response` at `paths./pet/{petId}.delete.responses`
- Proposed class: spec defect
- Test impact: to decide after M1.4
- Ticket: TBD at G1        - Review date: TBD at G1

### DEV-05: DELETE /store/order/{orderId} documents no success response
- Operation: DELETE /store/order/{orderId}        - Scenario IDs: STO-09
- Spec says: 400, 404 only   - Actual (local): to confirm in M1.4   - Actual (public): not probed (write)
- Evidence: Spectral `operation-success-response` at `paths./store/order/{orderId}.delete.responses`
- Proposed class: spec defect
- Test impact: to decide after M1.4
- Ticket: TBD at G1        - Review date: TBD at G1

### DEV-06: PUT /user/{username} documents no success response
- Operation: PUT /user/{username}        - Scenario IDs: USR-08
- Spec says: 400, 404 only   - Actual (local): to confirm in M1.4   - Actual (public): not probed (write)
- Evidence: Spectral `operation-success-response` at `paths./user/{username}.put.responses`
- Proposed class: spec defect
- Test impact: to decide after M1.4
- Ticket: TBD at G1        - Review date: TBD at G1

### DEV-07: DELETE /user/{username} documents no success response
- Operation: DELETE /user/{username}        - Scenario IDs: USR-10
- Spec says: 400, 404 only   - Actual (local): to confirm in M1.4   - Actual (public): not probed (write)
- Evidence: Spectral `operation-success-response` at `paths./user/{username}.delete.responses`
- Proposed class: spec defect
- Test impact: to decide after M1.4
- Ticket: TBD at G1        - Review date: TBD at G1

### DEV-08: User create operations and logout document only `default`
- Operation: POST /user, POST /user/createWithArray, POST /user/createWithList, GET /user/logout
- Scenario IDs: USR-01, USR-02, USR-03, USR-04, USR-13
- Spec says: `default: successful operation` (no status code, no schema)   - Actual (local): to confirm in M1.4
  - Actual (public): logout GET probed in M1.4; creates not probed (write)
- Evidence: Spectral `operation-success-response` on the four operations
- Proposed class: spec defect (`default` labelled as success makes every status, including 4xx/5xx, "documented")
- Test impact: to decide after M1.4
- Ticket: TBD at G1        - Review date: TBD at G1

### DEV-09: No 4xx response has a schema
- Operation: all 20 operations        - Scenario IDs: PET-04, PET-05, PET-08, PET-09, PET-12, PET-15, PET-16, PET-18, PET-20, PET-23, STO-05, STO-06, STO-08, STO-10, USR-02, USR-06, USR-09, USR-12
- Spec says: 23 of the 36 documented responses (every 400/404/405) have a description only, no `schema`
- Actual (local): to confirm in M1.4 (expected: an `ApiResponse`-shaped body)   - Actual (public): to confirm (GET only)
- Evidence: `jq '[.paths[][]|.responses|to_entries[]|select(.value.schema==null and (.key|test("^[45]")))]|length' openapi/swagger.json` → 23
- Proposed class: spec defect (rule 6 "validate every response body against the spec schema" cannot be applied to errors)
- Test impact: to decide after M1.4
- Ticket: TBD at G1        - Review date: TBD at G1

### DEV-10: `$ref` with a sibling `xml` in Pet.tags.items
- Operation: definitions.Pet (POST/PUT /pet, GET /pet/*)        - Scenario IDs: PET-03
- Spec says: `{"xml": {"name": "tag"}, "$ref": "#/definitions/Tag"}`; in Swagger 2.0 siblings of `$ref` are ignored,
  so the `tag` element name is undefined for tooling
- Actual (local): XML round-trip checked in M1.4   - Actual (public): not probed (write)
- Evidence: Spectral error `no-$ref-siblings` at `definitions.Pet.properties.tags.items.xml`
- Proposed class: spec defect (harmless for JSON; affects only XML-schema generation)
- Test impact: none for JSON tests; PET-03 must not rely on the generated XML element names
- Ticket: TBD at G1        - Review date: TBD at G1

### DEV-11: OAuth2 `petstore_auth` is not usable against the local image
- Operation: the 7 petstore_auth operations (POST/PUT /pet, findByStatus, findByTags, POST/DELETE /pet/{petId}, uploadImage)
- Scenario IDs: PET-21 (and every pet write)
- Spec says: OAuth2 implicit flow with `authorizationUrl` https://petstore.swagger.io/oauth/authorize, also in the
  local spec (host localhost:8080); no way for a test to obtain a token from the container
- Actual (local): enforcement checked in M1.4   - Actual (public): GET only
- Evidence: `jq .securityDefinitions openapi/swagger.json`
- Proposed class: spec defect (security documented that the server does not provide)
- Test impact: to decide after M1.4
- Ticket: TBD at G1        - Review date: TBD at G1

### DEV-12: 11 operations have no description
- Operation: see docs/spec-lint.md (operation-description)        - Scenario IDs: none
- Spec says: `summary` only   - Actual: n/a   - Actual (public): n/a
- Evidence: Spectral `operation-description` × 11
- Proposed class: accept as known issue (documentation only; no behavioural effect)
- Test impact: none
- Ticket: TBD at G1        - Review date: TBD at G1

### DEV-13: getOrderById limits orderId to 1..10 and says other values "will generate exceptions"
- Operation: GET /store/order/{orderId}        - Scenario IDs: STO-07, STO-08, STO-09, E2E-01
- Spec says: `minimum: 1, maximum: 10`; description "Other values will generated exceptions"; while POST /store/order
  accepts any int64 id, so an order the tests create (random 64-bit id) is outside the documented range
- Actual (local): to confirm in M1.4 (Q6)   - Actual (public): to confirm (GET only)
- Evidence: `jq '.paths["/store/order/{orderId}"].get.parameters' openapi/swagger.json`
- Proposed class: spec defect (constraint contradicts placeOrder and the data rule "IDs are random 64-bit values")
- Test impact: to decide after M1.4
- Ticket: TBD at G1        - Review date: TBD at G1
