# Security

## What is protected and how

| Concern | Measure |
|---|---|
| Passwords | Argon2id (`argon2-cffi` defaults). Minimum 12 characters. No default accounts or passwords exist; the first administrator is created with the CLI |
| Access tokens | 256-bit random values from `secrets.token_urlsafe`. Only the SHA-256 hash is stored. Tokens expire and can be revoked one by one |
| Immediate lock-out | Every protected request looks up the token and the user. Disabling a user revokes their tokens and the account check happens on each request, so access ends with the next request. The end-to-end test proves this |
| Authorization | Roles (`admin`, `maintainer`, `user`) plus per-package permissions (`read`, `publish`). A role alone never grants access to a package. Unreadable packages answer `404`, not `403`, so their existence is not revealed |
| Login enumeration | Unknown user and wrong password give the same response, and a dummy hash is verified for unknown users to keep timing similar |
| Audit | Security-relevant actions are logged, never credentials |
| SQL | All values go through parameterised queries. The only formatted statement is the `PRAGMA user_version = N` migration marker, where `N` is an integer counted by the code |
| Immutability | A published version cannot be replaced. Duplicate versions are detected by PEP 440 equality (`1.0` equals `1.0.0`). Archives are written to a temporary file and moved into place inside the database transaction |
| Archives | Validated on upload by INOR and again by RION before extraction: no links, devices, traversal, absolute names, unexpected root entries or duplicates; member count and size limits |
| Extraction | Into a fresh staging directory, with exclusive file creation (nothing is overwritten), normalised modes, no ownership taken from the archive |
| Integrity | RION compares size and SHA-256 with the server metadata and rejects a mismatch. Lockfiles pin the checksums |
| Code execution | RION never runs anything from a package. There are no install scripts |
| Token leakage | RION does not follow HTTP redirects, so a bearer token cannot be forwarded to another host |
| Transport | RION refuses plain `http://` except for `localhost`, `127.0.0.1` and `::1`, unless the setting `server.allow_insecure` is switched on. INOR can enforce HTTPS with `INOR_REQUIRE_HTTPS=true` |
| Local secrets | The login token has its own file, `credentials.ini`, written atomically with mode 0600. The settings file `config.ini` holds no secret and can be shared. The INOR database has mode 0600 |
| Container | Non-root user (uid 10001), data in a volume, port bound to `127.0.0.1` by default |

## HTTPS in production

INOR does not terminate TLS itself. Run it behind a reverse proxy that does, and set
`INOR_REQUIRE_HTTPS=true` so the server refuses anything that did not arrive over HTTPS.
The server then trusts the `X-Forwarded-Proto` header, so only expose it through the proxy
(which must overwrite that header) and never directly to the internet. See
[docker.md](docker.md). Without HTTPS, passwords and tokens travel in clear text.

## Known limitations

These are real gaps, not hidden ones:

- **No package signatures.** SHA-256 values come from the same server as the archive. They
  catch corruption and, with a lockfile, a server that changes a published version. They do
  not protect against a compromised server. Signing is a candidate for a later version.
- **No lockout on login.** Accounts are never locked, so an attacker cannot lock out a user.
  INOR limits how many password checks run at once (`INOR_MAX_CONCURRENT_HASHES`) and answers
  `503` when it is busy, so a flood cannot exhaust memory. Limiting the request rate per client
  is the job of the reverse proxy, see [docker.md](docker.md).
- **Upload size is checked while reading.** The body is received (and spooled to disk by the
  framework) before the limit applies when a client sends no `Content-Length`. Set a body size
  limit in the reverse proxy as well.
- **Single-process RION.** Two `rion` processes on one install root are not coordinated.
- **SQLite.** One writer at a time. Fine for a small team, not for heavy concurrent
  publishing.
- **Name squatting.** Any maintainer can claim an unused package name. Package permissions
  apply per package, not per name prefix.
- **Platform.** Developed and tested on Linux. File mode handling on Windows is untested.
- **Not independently audited.** The measures above are tested by this repository's own test
  suite only.

---

*This document was written with AI assistance: the AI model Claude (Anthropic) wrote it at the instruction of Erik Skopp.*
