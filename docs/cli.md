# Command reference

## rion

```text
rion [-v] <command> ...
```

`-v` prints progress messages. Errors go to stderr and give exit code 1. `rion check` also
exits 1 when it finds problems. Pressing Ctrl-C stops the command with the short message
`rion: interrupted` and exit code 130; temporary files of an unfinished installation are removed.

| Command | Description |
|---|---|
| `config path` | Show where the settings file and the credentials file are |
| `config init [--force]` | Write a commented settings file with every setting and its default |
| `config show` | Show every setting with its effective value and where it came from. The token is never printed |
| `config get KEY` | Print one effective value, for example `server.url` |
| `config set KEY VALUE` | Validate and write one setting, keeping the comments in the file |
| `config set-server URL`, `set-install-root DIR`, `allow-insecure on\|off` | Shortcuts for `set server.url`, `set paths.install_root` and `set server.allow_insecure` |
| `login [--username U] [--password-stdin]` | Authenticate and store the token in `credentials.ini` (mode 0600). The password is prompted for unless read from stdin |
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
| `check` | Verify directories, manifests and dependency links of everything installed, and report leftovers of an interrupted installation. It only reads, the next `install` removes the leftovers |
| `publish ARCHIVE` | Upload an archive. The package is created on first publish |

Requirements look like `demo-pdk`, `demo-pdk==1.0.0` or `"demo-pdk>=1,<2"`.

The global option `--config FILE` uses another settings file. All settings, the order in which
they are looked up and the environment variables `RION_HOME` and `RION_CONFIG` are described in
[configuration.md](configuration.md).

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
