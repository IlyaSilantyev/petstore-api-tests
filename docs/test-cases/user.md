# Test cases: User (USR-01 .. USR-14)

Implemented in **M3.4** (`tests/user/`). Read `docs/test-cases/README.md` first (conventions C1..C15, constants
`K.*`). Client: `api.user.*` (`src/petstore/client/user.py`); users are built with `build_user(**overrides)`
(random id, `qa_<RUN_ID>_<uuid8>` username, Faker names, `example.*` email, random password, `userStatus 0`).

DEV-08: POST /user, createWithArray, createWithList and logout document only `default`; assert **exactly 200** +
ApiResponse (override rows), never "any status".

Never send a user body without a `username` (e.g. `{}`): the server stores it (id 0) and it cannot be deleted by
name (M1.4 side effects).

---

## USR-01: Create a user with all fields, then GET it

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Round-trip | `regression`, `writes`; `deviation_link("DEV-08")` | `api`, `cleanup` | yes: `test_create_user_then_get` covers row `all-fields-json` |

- **Given** `user = build_user(**row overrides)`; `cleanup.register_user(user.username)`.
- **When** `api.user.create_user(user, accept=<row create accept>)`, then
  `api.user.get_user_by_name(user.username, accept=<row get accept>)`.
- **Then** create: `status == 200`, `validate()`. GET: `status == 200`, Content-Type starts with the row's media
  type, `validate()`, and the row's equality.

| Row | User | Create Accept / GET Accept | Expected GET | DEV |
| --- | --- | --- | --- | --- |
| `all-fields-json` | builder defaults | JSON / JSON | `parse() == user` (password included) | link DEV-08 (smoke: **do not re-implement**) |
| `all-fields-xml` | builder defaults | `XML` / `XML` | create 200 `<apiResponse>` validates; GET XML `parse() == user` | link DEV-08 |
| `username-only` | `User(username=new_username())` (no other field) | JSON / JSON | `parse().username == user.username`; other fields are not asserted (the server fills defaults: not probed) | link DEV-08 |

E: Q2-user-local, M2.6/xml-responses-local (XML create and GET). `username-only` was probed only with an `id`
(M2.6/415 setup); see Q-12. DEV-27 lists one POST /user 500 under parallel workers; not applicable at `WORKERS=1`.

---

## USR-02: POST /user with missing fields, wrong types, malformed JSON or the wrong Content-Type

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Negative | `negative`, `writes`; per-row DEV | `api`, `cleanup` | no |

Spec: `default` only; the `User` schema has **no required fields**. Catalogue: 4xx, never 500. Overrides accept 400
(row cites DEV-16) and 415 (DEV-09) on POST /user.

- **Given** `username = new_username()`; `cleanup.register_user(username)` before the call (rows that could store).
- **When** `api.user.create_user(body, content_type=<row>)`.
- **Then** as in the table; `validate()` after the status assertion.

| Row | Body (JSON unless stated) | Expected (spec) | Actual | DEV |
| --- | --- | --- | --- | --- |
| `malformed` | `f'{{"username": "{username}"'` (truncated) | 400 | 400 `bad input` | none (passes; link DEV-08) |
| `id-string` | `{"id": "abc", "username": username}` | 400 | 500 | `known_issue("DEV-16")` |
| `text-plain` | `build_user(username=username)` dumped as JSON, `content_type="text/plain"` | **415** | 415 | none (passes; link DEV-09) |
| `missing-optional-fields` | `{"username": username}` | **200** (no field is required); then GET → 200, `parse().username == username` | 200 (probed with an id) | none (passes; link DEV-08) |

The `missing-optional-fields` row is the spec-correct answer to "missing fields" (P-05: catalogue says 4xx). Split
into `test_create_user_invalid_body` (`negative`, rows 1 to 3) and `test_create_user_missing_optional_fields`
(`regression`, row 4) (C2). E: USR-02-local, M2.6/415-text-plain-local, M2.6/DEV-28-createWith-malformed-local
(POST /user truncated → 400).

---

## USR-03: POST /user/createWithArray with 1 and 5 users, and invalid bodies

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Equivalence partitioning (+ negative variants, brief point 5) | T1 `regression`, `writes`; T2 `negative`, `writes`; per-row DEV | `api`, `cleanup` | no |

**T1 `test_create_users_with_array`**
- **Given** `users = [build_user() for _ in range(<n>)]`; `cleanup.register_user(u.username)` for each, before the call.
- **When** `api.user.create_users_with_array_input(users)`.
- **Then** `status == 200`; `validate()`; for **each** user: `get_user_by_name(u.username)` → 200, `validate()`,
  `parse() == u`.

| Row | n | Expected | DEV |
| --- | --- | --- | --- |
| `one` | 1 | 200; the user readable and equal | link DEV-08 |
| `five` | 5 | 200; all 5 readable and equal | link DEV-08 |

**T2 `test_create_users_with_array_invalid_body`**
- **Given** `username = new_username()`; `cleanup.register_user(username)`.
- **When** `api.user.create_users_with_array_input(body, content_type=<row>)` with a `str` body sent as-is.
- **Then** as in the table; `validate()` after the status assertion; then `get_user_by_name(username).status == 404`
  (nothing stored).

| Row | Body | Expected (spec) | Actual | DEV |
| --- | --- | --- | --- | --- |
| `truncated-json` | `f'[{{"username": "{username}"'` | 4xx (`400 <= status <= 499`) | 500 | `known_issue("DEV-28")` |
| `object-not-array` | `f'{{"username": "{username}"}}'` | 4xx | 500 | `known_issue("DEV-28")` |
| `not-json` | `"not json"` | 400 | 400 `bad input` | none (passes; override DEV-09, link DEV-09) |
| `text-plain` | `f'[{{"username": "{username}"}}]'`, `content_type="text/plain"` | 415 | 415 | none (passes; link DEV-09) |

E: Q2-user-local (1 user), M2.6/DEV-28-createWith-malformed-local, M2.6/415-text-plain-local. Five users were not
probed (same code path as one).

---

## USR-04: POST /user/createWithList with 1 and 5 users, an empty list, and invalid bodies

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Boundary values (+ negative variants, brief point 5) | T1 `regression`, `writes`; T2 `negative`, `writes`; per-row DEV | `api`, `cleanup` | no |

Identical to USR-03 with `api.user.create_users_with_list_input`, plus the empty-list boundary row in T1:

| T1 row | n | Expected | DEV |
| --- | --- | --- | --- |
| `empty` | 0 (`[]`) | 200; `validate()` (nothing to read) | link DEV-08 |
| `one` | 1 | 200; readable and equal | link DEV-08 |
| `five` | 5 | 200; all readable and equal | link DEV-08 |

| T2 row | Body | Expected (spec) | Actual | DEV |
| --- | --- | --- | --- | --- |
| `truncated-json` | `f'[{{"username": "{username}"'` | 4xx | 500 | `known_issue("DEV-28")` |
| `object-not-array` | `f'{{"username": "{username}"}}'` | 4xx | 500 | `known_issue("DEV-28")` |
| `not-json` | `"not json"` | 400 | 400 | none (passes; link DEV-09) |
| `text-plain` | `f'[{{"username": "{username}"}}]'`, `content_type="text/plain"` | 415 | 415 | none (passes; link DEV-09) |

E: Q2-user-local (1 user, `[]` → 200 "ok"), M2.6/DEV-28-createWith-malformed-local, M2.6/415-text-plain-local.

---

## USR-05: GET an existing user

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Equivalence partitioning | `regression`, `writes` | `api`, `user_factory` | no (USR-01's smoke test GETs a user, under USR-01) |

- **Given** `user = user_factory()`.
- **When** `api.user.get_user_by_name(user.username, accept=<row>)`.
- **Then** `status == 200`; Content-Type starts with the row's media type; `validate()`; `parse() == user`.

| Row | Accept | Expected | DEV |
| --- | --- | --- | --- |
| `json` | JSON | 200, `== user` | none |
| `xml` | `XML` | 200 `application/xml`, `parse() == user` | none |

E: Q2-user-local, M2.6/xml-responses-local.

---

## USR-06: GET a user that does not exist

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Negative | `negative`; **read-only** | `api` | no |

- **Given** `username = new_username()` (never created).
- **When** `api.user.get_user_by_name(username, accept=<row>)`.
- **Then** `status == 404`; `validate()`; body non-empty. Do not assert `code`/`message` values (DEV-09).

| Row | Accept | Expected | DEV |
| --- | --- | --- | --- |
| `json` | JSON | 404, ApiResponse | link DEV-09 |
| `xml` | `XML` | 404 `application/xml` `<apiResponse>` | link DEV-09 |

Public: meaningful (not probed there; same code path as Q6-public's 404 shape). E: Q2-user-local, M2.6/xml-responses-local.

---

## USR-07: Special characters and URL encoding in the username

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Robustness | T1 `regression`, `writes`; T2 `negative`, read-only | `api`, `cleanup` (T1) | no |

Spec: `username` is any string in the path; the client percent-encodes it (`/` included). Catalogue: correct user or
404. Per spec, a user created with a name must be readable by that name → **200**.

**T1 `test_user_with_special_characters_round_trip`**
- **Given** `name = new_username() + <row suffix>`; `user = build_user(username=name)`; `cleanup.register_user(name)`.
- **When** `create_user(user)` → `status == 200`, `validate()`; then `get_user_by_name(name)`.
- **Then** `status == 200`; `validate()`; `parse() == user`.

| Row | suffix | Expected | Evidence |
| --- | --- | --- | --- |
| `space` | `" x"` | 200, `== user` | not probed (Q-13) |
| `unicode` | `"_ü日"` | 200 | not probed |
| `plus` | `"+x"` | 200 | not probed |
| `dot` | `".x"` | 200 | not probed |
| `at-sign` | `"@example"` | 200 | not probed |
| `percent` | `"%41"` (sent encoded as `%2541`) | 200, not the user `…A` | not probed |
| `slash` | `"/x"` (sent as `%2Fx`) | 200 | not probed; encoded `/` reached the app as part of the name on GET (USR-400-probes) |

Rows with no evidence: if a row does not return 200 with the same user, the implementer stops and reports it with
the response (a possible new deviation), **does not** mark it known_issue without a DEV entry (rule 7).
Cleanup of these usernames goes through the same encoding; a failed DELETE shows up as a `CleanupWarning`.

**T2 `test_get_unknown_special_username`** (read-only)
- **When** `get_user_by_name(<row>)`. **Then** `status == 404`; `validate()`.

| Row | username | Expected | DEV |
| --- | --- | --- | --- |
| `whitespace-only` | `" "` | 404 (spec documents 400 "Invalid username", but it cannot be produced: DEV-26) | none (passes; link DEV-26) |
| `unicode-space-slash` | `new_username() + "_ü x/"` | 404 | none (passes; link DEV-26) |

E: USR-400-probes-local (`%20` and `qa_m14_%C3%BC%20x%2F` → 404 `User not found`).

---

## USR-08: Update user fields (PUT /user/{username})

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Round-trip | `regression`, `writes`; `deviation_link("DEV-06")` | `api`, `user_factory` | no |

- **Given** `user = user_factory()`; `updated = user.model_copy(update=<row>)`, same `id` and `username`. Use explicit
  values, not Faker (reseeded per test).
- **When** `api.user.update_user(user.username, updated)`, then `get_user_by_name(user.username)`.
- **Then** PUT: `status == 200`, `validate()`. GET: `status == 200`, `validate()`, `parse() == updated`.

| Row | Fields changed | Expected | DEV |
| --- | --- | --- | --- |
| `all-fields` | `first_name="QaFirst"`, `last_name="QaLast"`, `email="qa.updated@example.com"`, `password=secrets.token_urlsafe(16)`, `phone="+1-555-0100"`, `user_status=1` | 200; GET `== updated` | link DEV-06 |
| `one-field` | `first_name="QaFirstOnly"` | 200; GET `== updated` (all other fields unchanged) | link DEV-06 |

Renaming (a different `username` in the body) is not specified: the spec does not say what it means (Q-14).
E: Q2-user-local (firstName change).

---

## USR-09: PUT a user that does not exist

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Negative | `negative`, `writes`; `known_issue("DEV-24")` | `api`, `cleanup` | no |

Spec: `404 User not found`. Actual: 200 and the user is created (DEV-24).

- **Given** `user = build_user()`; `cleanup.register_user(user.username)` **before** the call (the call creates it).
- **When** `api.user.update_user(user.username, user)`.
- **Then** (spec) `status == 404`; `validate()`; `get_user_by_name(user.username).status == 404`.

E: Q2-user-local.

---

## USR-10: Delete a user, then GET; delete twice; delete an unknown or whitespace-only username

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | State transitions | `negative`, `writes`; links per row | `api`, `user_factory` | yes: `test_delete_user_then_get` covers row `delete-then-get` |

| Row | Steps | Expected | DEV |
| --- | --- | --- | --- |
| `delete-then-get` | delete → 200; GET → 404 | as smoke | link DEV-07 (smoke: **do not re-implement**) |
| `twice` | `user = user_factory()`; `delete_user` → 200, `validate()`; `delete_user` again | second: 404, `validate()` (empty body accepted, C4) | link DEV-07 |
| `never-existed` | `delete_user(new_username())` | 404, `validate()` | link DEV-09 |
| `whitespace-only` | `delete_user(" ")` | 404, `validate()` (spec's 400 cannot be produced, DEV-26) | link DEV-26 |

DEV-27 lists one cleanup DELETE /user 500 under parallel workers; not applicable at `WORKERS=1`. E: Q2-user-local,
USR-400-probes-local (`DELETE /user/%20` → 404 empty).

---

## USR-11: Log in with valid credentials

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P1 | Equivalence partitioning | see T1..T3 | `api`, `user_factory` | no (login is not in smoke: DEV-23) |

Spec: 200, body `type: string`, headers `X-Rate-Limit` (int32) and `X-Expires-After` (date-time). Actual: body is an
ApiResponse object; `X-Expires-After` is Java `Date.toString` (DEV-23). Split per the guide (decision C3):

**T1 `test_login_flow_and_headers`** (`regression`, `writes`; `deviation_link("DEV-23")`)
- **Given** `user = user_factory()`. **When** `api.user.login_user(user.username, user.password)`.
- **Then** `status == 200`; `"X-Rate-Limit" in headers` and `0 < int(headers["X-Rate-Limit"]) <= 2**31 - 1`;
  `headers.get("X-Expires-After")` is a non-empty string. **No `validate()` on this login response**, with the
  guide's comment ("the body is an object, the spec says string (DEV-23); asserted in test_login_body_is_a_string").

**T2 `test_login_body_is_a_string`** (`regression`, `writes`; `known_issue("DEV-23")`)
- Same Given/When. **Then** `status == 200`; `validate()` (fails today: object body).

**T3 `test_login_expires_after_is_date_time`** (`regression`, `writes`; `known_issue("DEV-23")`)
- Same Given/When. **Then** `status == 200`; `is_rfc3339_date_time(headers["X-Expires-After"])` is `True`
  (`petstore.utils.schema.is_rfc3339_date_time`). Fails today (`Wed Dec 02 17:03:39 UTC 2026`).

E: Q3-local, Q3-public.

---

## USR-12: Log in with a wrong password, an unknown user, or missing parameters

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Negative | `negative`; every row `known_issue("DEV-22")`; T1 `writes`, T2 read-only | `api`, `user_factory` (T1) | no |

Spec: `400 Invalid username/password supplied`; both parameters required. Actual: 200 with a session (DEV-22).
**Then** for every row (spec): `status == 400`; `validate()`.

**T1 `test_login_wrong_password`** (`writes`): `user = user_factory()`; `login_user(user.username, "qa-wrong-" + token_hex(4))`.

**T2 `test_login_rejected_without_valid_user`** (read-only):

| Row | username | password | Spec | Actual | DEV |
| --- | --- | --- | --- | --- | --- |
| `unknown-user` | `new_username()` (never created) | `"qa-wrong"` | 400 | 200 | `known_issue("DEV-22")` |
| `no-password` | `new_username()` | `None` (omitted) | 400 | not probed alone (no-params probed) | `known_issue("DEV-22")` |
| `no-params` | `None` | `None` | 400 | 200 | `known_issue("DEV-22")` |

Public: T2 meaningful (E: Q3-public, unknown user + wrong password → 200). E: Q3-local.

---

## USR-13: Log out after login

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | State transitions | T1 `regression`, `writes`; T2 `regression`, read-only; `deviation_link("DEV-08")` | `api`, `user_factory` (T1) | no |

**T1 `test_logout_after_login`** (`deviation_link("DEV-23")` too)
- **Given** `user = user_factory()`; `login = api.user.login_user(user.username, user.password)`; `login.status == 200`
  and `"X-Rate-Limit" in login.headers`; **no `validate()` on the login response** (DEV-23 comment, as USR-11 T1).
- **When** `api.user.logout_user()`. **Then** `status == 200`; `validate()` (ApiResponse, DEV-08 override).

**T2 `test_logout_without_login`** (read-only)
- **When** `api.user.logout_user()` with no prior login. **Then** `status == 200`; `validate()`.

The login body mismatch is asserted once, by USR-11 T2 (same request; no duplicate known-issue test, Q-15).
E: USR-13-logout-local (logout alone → 200 "ok"), M2.6/xml-responses-local.

---

## USR-14: PUT /user/{username} with a malformed or wrong-typed body, or the wrong Content-Type

| Priority | Technique | Markers | Fixtures | Smoke test |
| --- | --- | --- | --- | --- |
| P2 | Negative | `negative`, `writes`; per-row DEV | `api`, `user_factory` | no |

Spec: `400 Invalid user supplied` (documented).

- **Given** `user = user_factory()`.
- **When** `api.user.update_user(user.username, body, content_type=<row>)`.
- **Then** (spec) `status == <row>`; `validate()`; then `get_user_by_name(user.username)` → 200, `parse() == user`
  (a rejected update changes nothing).

| Row | Body | Spec | Actual | DEV |
| --- | --- | --- | --- | --- |
| `malformed` | `f'{{"username": "{user.username}"'` (truncated) | 400 | 400 `bad input` | none (passes) |
| `id-string` | `{"id": "abc", "username": user.username}` | 400 | 500 | `known_issue("DEV-16")` |
| `text-plain` | `user` dumped as JSON, `content_type="text/plain"` | **415** | 415 | none (passes; link DEV-09) |

E: USR-400-probes-local (`{"username":` → 400; `{"id":"abc"}` → 500), M2.6/415-text-plain-local.
