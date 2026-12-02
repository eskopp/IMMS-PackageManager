# Architecture

The repository is a monorepo with two independently installable Python packages:

| Package | Role | Dependencies |
|---|---|---|
| `rion` | Command-line package manager (client) | `packaging` |
| `inor` | Package server | FastAPI, Uvicorn, `argon2-cffi`, `packaging`, `python-multipart` |

The historical 2022 implementations remain unchanged under `client/` and `server/` and are
not imported by the new code.

## Why these dependencies

RION uses the standard library for everything except version handling. `packaging` implements
PEP 440 versions and specifiers; writing that correctly by hand would be riskier than the
dependency. INOR needs a web framework (FastAPI on Uvicorn), a password hasher
(`argon2-cffi`) and multipart parsing for uploads (`python-multipart`, required by FastAPI
for file uploads). `packaging` is used there for the same PEP 440 validation as in RION.

## RION modules

| Module | Responsibility |
|---|---|
| `cli.py` | Argument parsing, output, exit codes |
| `config.py` | Settings: documented INI file, separate credentials file, precedence, template, transport policy |
| `api.py` | HTTP client: JSON, streamed download and upload, no redirects |
| `resolver.py` | Dependency resolution into a plan, see [dependency-resolution.md](dependency-resolution.md) |
| `lockfile.py` | Deterministic lockfile writing and reading |
| `archive.py` | Archive validation and safe extraction |
| `manifest.py` | `manifest.json` validation |
| `database.py` | Local SQLite state: installed packages and dependency links |
| `installer.py` | Install, remove, check, update, upgrade, publish workflows |
| `errors.py` | Exception hierarchy, all derived from `RionError` |

The version logic lives in `resolver.py` on top of `packaging`; there is no separate version
module because it would only wrap that library.

## INOR modules

| Module | Responsibility |
|---|---|
| `app.py` | `create_app()`: REST API, authorization, upload handling |
| `admin.py` | Administrative operations shared by API and CLI |
| `auth.py` | Password hashing, token generation, validation helpers |
| `database.py` | SQLite access and schema migrations |
| `manifest.py` | Manifest and archive structure validation on upload |
| `config.py` | Settings from environment variables |
| `cli.py` | `inor` administration commands |

`app.py` is a factory (`create_app`) so tests can build isolated instances; Uvicorn starts it
with `--factory`.

## Data

INOR keeps structured data in SQLite and package archives as files:

```text
<INOR_DATA_DIR>/inor.db                       users, tokens, packages, versions,
                                              dependencies, permissions, audit_log
<INOR_DATA_DIR>/archives/<name>-<version>.tar.gz
```

The schema is versioned with `PRAGMA user_version` and upgraded automatically at startup by
ordered migrations. A database written by a newer INOR is refused.

RION keeps its files in two places. When `RION_HOME` is set, everything lives in that folder.

```text
~/.config/rion/config.ini        your settings, see configuration.md
~/.config/rion/credentials.ini   the login token (mode 0600)
~/.local/share/rion/rion.db      installed packages and dependency links
~/.local/share/rion/packages/<name>-<version>/    one directory per installed version
```

## Install flow

1. Fetch version metadata for the requested packages and, lazily, their dependencies.
2. Resolve into a complete plan. A conflict stops here, before any download.
3. Download each missing archive into a staging directory inside the install root, streaming
   to disk and hashing on the fly.
4. Compare size and SHA-256 with the server metadata.
5. Validate the archive completely, then extract it with exclusive file creation.
6. Check that the archive's manifest matches the expected name, version and dependencies.
7. Move all staged directories into place, then record them in one database transaction.
8. On any failure, remove what was moved and the staging directory. Nothing is left behind.
   A hard kill (SIGKILL, power loss) cannot be cleaned up by the process itself. Each staging
   directory therefore holds a file with the process id of its owner. If that process is gone, the
   directory is reported by `rion check` and removed by the next `rion install`. Directories of
   installations that are still running are left alone.

RION never executes anything from a package.

---

*This document was written with AI assistance: the AI model Claude (Anthropic) wrote it at the instruction of Erik Skopp.*
