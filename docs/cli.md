# Command reference

## rion

```text
rion [-v] <command> ...
```

`-v` prints progress messages. Errors go to stderr and give exit code 1. `rion check` also
exits 1 when it finds problems.

| Command | Description |
|---|---|
| `config show` | Print the configuration. The token is shown as `<redacted>` |
| `config set-server URL` | Set the INOR server |
| `config set-install-root DIR` | Install packages below `DIR` instead of `~/.local/share/rion/packages` |
| `config allow-insecure on\|off` | Allow credentials over plain `http://` to hosts other than localhost |
| `login [--username U] [--password-stdin]` | Authenticate and store the token (file mode 0600). The password is prompted for unless read from stdin |
| `logout` | Revoke the token on the server and forget it locally. The local token is removed even if the server cannot be reached |
| `whoami` | Show the logged-in user and role |
| `search [QUERY]` | List packages you may read whose name contains `QUERY` |
| `info NAME` | Show a package with its versions and their dependencies |
| `install [REQ ...] [--write-lock FILE] [--from-lock FILE] [--dry-run]` | Resolve and install, see [dependency-resolution.md](dependency-resolution.md) |
| `remove NAME [VERSION] [--force]` | Remove one installed version |
| `update` | Ask the server for the newest version of every installed package |
| `upgrade` | Install newer versions of packages you requested, next to the old ones |
| `list` | List installed packages. `*` marks packages you requested, others are dependencies |
| `freeze` | Print installed packages as `name==version` |
| `check` | Verify directories, manifests and dependency links of everything installed |
| `publish ARCHIVE` | Upload an archive. The package is created on first publish |

Requirements look like `demo-pdk`, `demo-pdk==1.0.0` or `"demo-pdk>=1,<2"`.

Environment variables: `RION_HOME` (state directory, default `~/.local/share/rion`; the
config file is then `$RION_HOME/config.json`) and `RION_CONFIG` (explicit config file path).

## inor

`inor` administers the server's database directly. Run it where the data lives, for example
`docker compose exec inor inor ...`. It reads the same environment variables as the server
(`INOR_DATA_DIR`, `INOR_DATABASE`).

| Command | Description |
|---|---|
| `user create [--username U] [--role R] [--password-stdin]` | Create an account. The very first account always becomes an administrator. Passwords need at least 12 characters |
| `user list` | List accounts |
| `user disable USER` / `user enable USER` | Disabling also revokes all tokens at once |
| `user role USER ROLE` | Set the role: `admin`, `maintainer` or `user` |
| `token list` | List tokens (never the token values) |
| `token revoke ID` | Revoke one token |
| `permission grant USER PACKAGE read\|publish` | Grant a package permission |
| `permission revoke USER PACKAGE read\|publish` | Remove it |
| `permission list [--username U] [--package P]` | List permissions |
| `audit list [--limit N] [--offset N]` | Show the audit log, newest first |

The last active administrator cannot be disabled or demoted. CLI actions are recorded in the
audit log without an actor id.

## Roles and permissions

| Role | May |
|---|---|
| `admin` | Everything, including all packages |
| `maintainer` | Create packages, and publish or withdraw versions of packages they hold `publish` on |
| `user` | Search, inspect, download and install packages they hold `read` or `publish` on |

Package permissions are separate from roles: `read` allows reading, `publish` includes
reading and allows publishing. A package without any permission for you looks like it does
not exist (`404`).

---

*This document was written with AI assistance: the AI model Claude (Anthropic) wrote it at the instruction of Erik Skopp.*
