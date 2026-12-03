# Spec lint report (M1.2)

Spec: `openapi/swagger.json` (Swagger 2.0, info.version 1.0.9, pinned from the local image on 2026-12-02).
Ruleset: `openapi/.spectral.yaml` (`extends: ["spectral:oas"]`, no overrides). Spectral CLI 6.17.1 via npx.

```
npx -y @stoplight/spectral-cli lint openapi/swagger.json --ruleset openapi/.spectral.yaml          # text, exit 1
npx -y @stoplight/spectral-cli lint openapi/swagger.json --ruleset openapi/.spectral.yaml -f json  # used for the paths below
```

The pinned file is compact single-line JSON, so text output reports positions as `1:<column>`; the JSON paths below
come from the `-f json` output. The public spec (`openapi/swagger.public.json`, 1.0.7) gives the **same 23 findings**
(identical severity/rule/path set).

## Summary by severity

| Severity | Count | Rules |
| --- | --- | --- |
| error | 1 | no-$ref-siblings (1) |
| warning | 22 | operation-success-response (11), operation-description (11) |
| info | 0 | |
| hint | 0 | |

## Errors

| Rule | Path | Message | Logged as |
| --- | --- | --- | --- |
| no-$ref-siblings | `definitions.Pet.properties.tags.items.xml` | $ref must not be placed next to any other properties | DEV-10 |

## Warnings: operation-success-response ("Operation must have at least one 2xx or 3xx response")

| Path | Operation | Logged as |
| --- | --- | --- |
| `paths./pet.post.responses` | POST /pet (only 405) | DEV-01 |
| `paths./pet.put.responses` | PUT /pet (400, 404, 405) | DEV-02 |
| `paths./pet/{petId}.post.responses` | POST /pet/{petId} (only 405) | DEV-03 |
| `paths./pet/{petId}.delete.responses` | DELETE /pet/{petId} (400, 404) | DEV-04 |
| `paths./store/order/{orderId}.delete.responses` | DELETE /store/order/{orderId} (400, 404) | DEV-05 |
| `paths./user/{username}.put.responses` | PUT /user/{username} (400, 404) | DEV-06 |
| `paths./user/{username}.delete.responses` | DELETE /user/{username} (400, 404) | DEV-07 |
| `paths./user.post.responses` | POST /user (`default` only) | DEV-08 |
| `paths./user/createWithArray.post.responses` | POST /user/createWithArray (`default` only) | DEV-08 |
| `paths./user/createWithList.post.responses` | POST /user/createWithList (`default` only) | DEV-08 |
| `paths./user/logout.get.responses` | GET /user/logout (`default` only) | DEV-08 |

## Warnings: operation-description ("Operation description must be present and non-empty string")

All 11 are documentation-only (each has a `summary`); logged together as DEV-12.

| Path |
| --- |
| `paths./pet.post.description` |
| `paths./pet.put.description` |
| `paths./pet/{petId}.post.description` |
| `paths./pet/{petId}.delete.description` |
| `paths./pet/{petId}/uploadImage.post.description` |
| `paths./store/order.post.description` |
| `paths./user/createWithArray.post.description` |
| `paths./user/createWithList.post.description` |
| `paths./user/login.get.description` |
| `paths./user/logout.get.description` |
| `paths./user/{username}.get.description` |

## Defects found by reading (not flagged by Spectral)

See `docs/known-deviations.md` DEV-09 (no schema on any 4xx response: 23 of 36 documented responses),
DEV-11 (OAuth2 `petstore_auth` points at the public site and has no token endpoint usable by tests) and
DEV-13 (getOrderById bounds 1..10 described as "will generate exceptions").
