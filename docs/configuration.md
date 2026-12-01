# Configuration

All settings of RION live in one file, `config.ini`. You can edit it with any text editor or
change single values with `rion config set`. The login token is kept apart in
`credentials.ini`, so the settings file contains no secret and can be shared or shown.

## Quick start

```bash
rion config init                                   # write a commented template
rion config set server.url https://packages.example.org
rion config show                                   # what RION really uses, and why
```

`rion config path` prints where the two files are. By default:

| File | Default location | Content |
|---|---|---|
| `config.ini` | `~/.config/rion/config.ini` | Your settings |
| `credentials.ini` | next to `config.ini` | The login token, written by `rion login`, readable only by you (mode 0600) |

Where the settings file is looked for, first match wins:

1. `rion --config FILE ...`
2. the environment variable `RION_CONFIG`
3. `$RION_HOME/config.ini`, when `RION_HOME` is set
4. `~/.config/rion/config.ini`

`credentials.ini` is always in the same folder as the settings file.

## Which value wins

For every setting, the first of these that is present is used:

1. the command line (today only `-v` for `output.verbose`)
2. an environment variable (today only `RION_HOME`, for `paths.data_dir`)
3. the configuration file
4. the built-in default

`rion config show` lists every setting with its value and where the value came from
(`cli`, `env`, `file` or `default`).

## The file

The file is in INI format. A line starting with `#` or `;` is a comment. Every setting is
optional, and `rion config init` writes all of them as commented lines with their defaults:

```ini
[server]
# Address of the INOR server, for example https://packages.example.org
url = https://packages.example.org

# Seconds to wait for the server before giving up.
timeout = 60

[paths]
install_root = /data/rion-packages
```

RION is strict on purpose. An unknown section or setting, a value of the wrong kind, a number
that is too small or too large, or a duplicated line stops the program with a message that names
the file and the setting. A misspelled setting is never silently ignored.

## Settings

| Setting | Default | Meaning |
|---|---|---|
| `server.url` | empty | Address of the INOR server. Plain `http://` is only accepted for `localhost`, `127.0.0.1` and `::1` unless `server.allow_insecure` is set |
| `server.allow_insecure` | `false` | Allow plain `http://` to other hosts. Passwords and tokens then travel unencrypted, so use this only on a network you trust |
| `server.timeout` | `30` | Seconds to wait for the server (1 to 3600) |
| `paths.data_dir` | `~/.local/share/rion` | Directory for the local state (`rion.db`) and the default install root. `RION_HOME` overrides it |
| `paths.install_root` | `<data_dir>/packages` | Directory that receives the installed packages, one folder `name-version` each |
| `limits.max_archive_mb` | `2048` | Largest package archive RION accepts, in MiB |
| `limits.max_file_mb` | `512` | Largest single file inside an archive, in MiB |
| `limits.max_unpacked_mb` | `8192` | Largest total size of an archive's contents after unpacking, in MiB |
| `limits.max_members` | `100000` | Largest number of files and folders inside one archive |
| `output.verbose` | `false` | Print progress messages, like `-v` |

Booleans accept `true`, `false`, `yes`, `no`, `on`, `off`, `1` and `0`. A leading `~` in a path
means your home directory. The limits are a safety net against damaged or hostile archives.
Raise them only when you really install larger packages. When a limit stops an
installation, the error message names the setting and its current value, for example
`Archive member exceeds size limit: 'payload/big' (setting limits.max_file_mb, currently 100 MiB)`.

## Commands

| Command | Description |
|---|---|
| `rion config path` | Show the location of the settings file and the credentials file |
| `rion config init [--force]` | Write a commented template. Refuses to overwrite a file unless `--force` is given |
| `rion config show` | Show every setting with its effective value and its source. The token is never printed |
| `rion config get KEY` | Print one effective value, for example `rion config get server.url` |
| `rion config set KEY VALUE` | Validate and write one setting. All comments and other lines in the file are kept |
| `rion config set-server URL` | Shortcut for `set server.url URL` |
| `rion config set-install-root DIR` | Shortcut for `set paths.install_root DIR`, with the directory made absolute |
| `rion config allow-insecure on\|off` | Shortcut for `set server.allow_insecure true\|false` |

`init`, `path` and `set` do not need a valid settings file, so you can repair a broken one with
`rion config init --force` or by editing it.

## The login token

`rion login` stores the token in `credentials.ini`, `rion logout` removes it. The file is written
with mode 0600. Do not copy it to other machines or into a repository. If you share your
`config.ini`, nothing secret goes with it.

## Upgrading from `config.json`

Earlier versions kept settings and token together in `config.json`. The first time RION runs and
finds a `config.json` but no `config.ini` in the same folder, it converts it: settings go to
`config.ini`, the token goes to `credentials.ini`, and the old file is renamed to
`config.json.migrated`. This happens once.

---

*This document was written with AI assistance: the AI model Claude (Anthropic) wrote it at the instruction of Erik Skopp.*
