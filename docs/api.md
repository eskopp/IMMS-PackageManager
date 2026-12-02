# REST API

All endpoints are rooted at `/api/v1` except `GET /health`. FastAPI publishes the interactive
OpenAPI documentation at `/docs` and the schema at `/openapi.json`; this page describes the
behaviour behind it.

## Conventions

Authentication uses an opaque bearer token obtained from `POST /auth/login`:

```text
Authorization: Bearer <token>
```

Errors always have the same shape. `401` responses also carry `WWW-Authenticate: Bearer`.

```json
{"detail": {"code": "version_exists", "message": "Package version is immutable and already exists"}}
```

Malformed request bodies answer `400` with code `invalid_request`.

If the server runs with `INOR_REQUIRE_HTTPS=true`, requests that did not arrive over HTTPS
(judged by `X-Forwarded-Proto`, or the connection scheme) answer `400 https_required`.
`GET /health` is exempt.

| Status | Used for |
|---|---|
| 400 | Invalid input or archive |
| 401 | Missing, invalid, expired or revoked token |
| 403 | Authenticated but not allowed (role, disabled account, missing `publish`) |
| 404 | Not found, **or** not readable by you |
| 409 | Conflict: package exists, version exists, last administrator |
| 413 | Upload larger than `INOR_MAX_ARCHIVE_MB` |
| 503 | Busy: too many password checks at once, retry after the `Retry-After` seconds |

## Health

| Method and path | Description |
|---|---|
| `GET /health` | No authentication. `{"status": "ok"}` after a database check |

## Authentication

| Method and path | Description |
|---|---|
| `POST /auth/login` | Body `{"username", "password"}`. Returns `{"access_token", "token_type": "bearer"}`. Wrong credentials give the same `401 invalid_credentials` whether or not the user exists. A disabled account gets `403 disabled` |
| `POST /auth/logout` | Revokes the token that made the request |
| `GET /auth/me` | `{"id", "username", "role"}` |

Tokens expire after `INOR_TOKEN_TTL_HOURS` (default 24). Each login creates a new token.

## Packages

Everything here requires authentication. Non-administrators only see packages they hold a
permission for.

| Method and path | Role | Description |
|---|---|---|
| `GET /packages?query=` | any | `[{"name", "description"}]`, name contains `query` (wildcards are literal) |
| `POST /packages` | admin, maintainer | Body `{"name", "description"}`. `201`. The creator receives `publish`. `409 package_exists` |
| `GET /packages/{name}` | read | `{"name", "description", "latest_version", "version_count"}` |
| `GET /packages/{name}/versions` | read | Versions, newest first by PEP 440: `[{"version", "sha256", "size", "created_at", "dependencies"}]` |
| `GET /packages/{name}/{version}` | read | One version with its full `manifest` |
| `GET /packages/{name}/{version}/download` | read | The archive, with header `X-Content-SHA256` |
| `POST /packages/{name}/versions` | admin, maintainer, plus `publish` | Multipart upload, field `file`, a `.tar.gz`. `201` with `{"name", "version", "sha256", "size"}` |
| `DELETE /packages/{name}/{version}` | admin, maintainer, plus `publish` | Withdraw a version |

Upload errors: `400 invalid_archive` (structure, manifest, links, traversal),
`400 name_mismatch`, `403` (no `publish` on this package), `404`, `409 version_exists`,
`413 archive_too_large`. Withdrawn versions keep their number reserved.

## Administration

All require the `admin` role.

| Method and path | Description |
|---|---|
| `GET /admin/users` | List accounts |
| `POST /admin/users` | Body `{"username", "password", "role"}`. `201`. Password at least 12 characters, username 1 to 64 characters of letters, digits, `_`, `.`, `@`, `-` |
| `PATCH /admin/users/{id}` | Body with `role` and/or `disabled`. Disabling revokes all tokens. `409 last_admin` protects the last active administrator |
| `GET /admin/tokens` | List tokens (metadata only) |
| `DELETE /admin/tokens/{id}` | Revoke one token |
| `GET /admin/audit?limit=&offset=` | Audit log, newest first, `limit` at most 1000 |
| `GET /admin/permissions?username=&package=` | List package permissions |
| `POST /admin/permissions` | Body `{"username", "package", "permission": "read"\|"publish"}`. `201` |
| `DELETE /admin/permissions?username=&package=&permission=` | Remove one permission |

## Audit log

Recorded: logins (successful, failed, denied for disabled accounts), user creation and
changes, token revocation, permission changes, package creation, version publishing and
withdrawal. Passwords and tokens are never written to it.

---

*This document was written with AI assistance: the AI model Claude (Anthropic) wrote it at the instruction of Erik Skopp.*
