# Spec diff: local image 1.0.9 vs public site 1.0.7 (M1.2)

- Local: `openapi/swagger.json` from `GET http://localhost:8080/api/swagger.json` (13,839 bytes,
  sha256 `eee073c5e5766792540065237b70da2392a0942f93639077dc780819f40396f6`).
- Public: `openapi/swagger.public.json` from `GET https://petstore.swagger.io/v2/swagger.json` (13,843 bytes,
  sha256 `bb116730d391e330119c691f9b124d07b9afdea61b5a252345b577e9a4c2f98b`). Fetched 2026-12-02.

Method: both files normalised with `jq -S .` (sorted keys, pretty-printed) and compared with `diff`. The full output:

```
2c2
<   "basePath": "/api",
---
>   "basePath": "/v2",
181c181
<   "host": "localhost:8080",
---
>   "host": "petstore.swagger.io",
193c193
<     "version": "1.0.9"
---
>     "version": "1.0.7"
```

## Differences

| Area | Item | 1.0.9 (local) | 1.0.7 (public) | Effect on our tests |
| --- | --- | --- | --- | --- |
| Top level | `info.version` | 1.0.9 | 1.0.7 | None for behaviour. The M4.2 drift check should compare structure, not this field. |
| Top level | `host` | localhost:8080 | petstore.swagger.io | None: base URLs come from `config/<ENV>.yaml`, never from the spec. Schemathesis must be given `--base-url`. |
| Top level | `basePath` | /api | /v2 | Same as above: the client must not derive the path from the spec's `basePath`. |

## No differences in

| Area | Result |
| --- | --- |
| Operations (paths × methods) | Identical: the same 20 operations and operationIds. |
| Parameters | Identical (names, locations, types, required flags, `collectionFormat: multi` on findByStatus/findByTags, orderId min 1 / max 10). |
| Responses per operation | Identical status codes, descriptions, schemas and headers. |
| Definitions | Identical: ApiResponse, Category, Order, Pet, Tag, User. |
| Security | Identical `securityDefinitions` (api_key header; petstore_auth OAuth2 implicit with `authorizationUrl` https://petstore.swagger.io/oauth/authorize, also in the local spec) and per-operation `security`. |
| `schemes`, `tags`, `externalDocs` | Identical (`schemes: [https, http]` in both, although the local container serves http only). |
| Spectral findings | Identical: 1 error, 22 warnings (see `docs/spec-lint.md`). |

## Recount of operation–response pairs for the pinned spec

| # | Method | Path | Documented responses | Pairs |
| --- | --- | --- | --- | --- |
| 1 | POST | /pet | 405 | 1 |
| 2 | PUT | /pet | 400, 404, 405 | 3 |
| 3 | GET | /pet/findByStatus | 200, 400 | 2 |
| 4 | GET | /pet/findByTags | 200, 400 | 2 |
| 5 | GET | /pet/{petId} | 200, 400, 404 | 3 |
| 6 | POST | /pet/{petId} | 405 | 1 |
| 7 | DELETE | /pet/{petId} | 400, 404 | 2 |
| 8 | POST | /pet/{petId}/uploadImage | 200 | 1 |
| 9 | GET | /store/inventory | 200 | 1 |
| 10 | POST | /store/order | 200, 400 | 2 |
| 11 | GET | /store/order/{orderId} | 200, 400, 404 | 3 |
| 12 | DELETE | /store/order/{orderId} | 400, 404 | 2 |
| 13 | POST | /user | default | 1 |
| 14 | POST | /user/createWithArray | default | 1 |
| 15 | POST | /user/createWithList | default | 1 |
| 16 | GET | /user/login | 200, 400 | 2 |
| 17 | GET | /user/logout | default | 1 |
| 18 | GET | /user/{username} | 200, 400, 404 | 3 |
| 19 | PUT | /user/{username} | 400, 404 | 2 |
| 20 | DELETE | /user/{username} | 400, 404 | 2 |
| | | | **Total** | **36** |

**N = 36 for spec 1.0.9**, the same as the plan's 1.0.7 baseline (checked with
`jq '[.paths[][]|.responses|keys|length]|add' openapi/swagger.json` → 36). Of these, 9 are 2xx, 4 are `default`
and 23 are 4xx; none of the 23 4xx responses has a schema (DEV-09).
