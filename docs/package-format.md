# Package format

A package is a gzip-compressed TAR archive named `<name>-<version>.tar.gz`. The format makes
no assumption about the content: libraries, configuration files, simulation models, hardware
descriptions and PDK-like data are all just files.

## Layout

```text
example-1.0.0.tar.gz
├── manifest.json      required, exactly one, at the root
├── LICENSE            optional, regular file at the root
├── README.md          optional, regular file at the root
└── payload/           optional directory with any files and subdirectories
    ├── example.lib
    └── example.model
```

Rules enforced by both INOR (on upload) and RION (on install):

- `manifest.json` must exist exactly once at the root.
- Root entries other than `manifest.json`, `LICENSE`, `README.md` and `payload/` are rejected.
- Only regular files and directories are allowed. Symbolic links, hard links, devices and
  FIFOs are rejected.
- Names must not be absolute, contain `..`, backslashes or NUL, and must not repeat.
- At most 100,000 members and 512 MiB per file. RION additionally limits the unpacked size
  to 8 GiB and the archive to 2 GiB (INOR: `INOR_MAX_ARCHIVE_MB`, default 2048).
- A leading `./` in member names is accepted.

On extraction RION normalises file modes to `0644`, or `0755` when the owner-execute bit was
set. Ownership and timestamps from the archive are ignored.

## Manifest

```json
{
  "format_version": 1,
  "name": "example",
  "version": "1.0.0",
  "description": "Example package",
  "dependencies": {
    "example-library": ">=1.0.0,<2.0.0"
  }
}
```

| Field | Rule |
|---|---|
| `format_version` | The integer `1` |
| `name` | Lowercase ASCII letters, digits, `_`, `-`, `.`; starts and ends with a letter or digit; at most 100 characters |
| `version` | PEP 440 version. INOR additionally requires the normalised spelling: `1.0.0` and `2.0.0rc1` are accepted, `v1.0`, `01.0` and `1.0RC1` are rejected |
| `description` | Optional string, at most 2000 characters |
| `dependencies` | Object mapping package names to PEP 440 specifiers, may be empty. A package must not depend on itself |

Package names are compared exactly. `foo-bar`, `foo_bar` and `foo.bar` are three different
packages.

## Immutability and withdrawal

A published version never changes. Uploading a version that already exists answers
`409 version_exists`. Versions are compared as versions, so `1.0` and `1.0.0` count as the
same version.

A maintainer can withdraw a version. A withdrawn version disappears from listings and cannot
be downloaded, but its number stays reserved and its record stays in the database. Already
installed copies are not touched.

## Building a package

```bash
mkdir -p pkg/payload && cp my.lib pkg/payload/
cat > pkg/manifest.json <<'JSON'
{"format_version": 1, "name": "mylib", "version": "1.0.0", "dependencies": {}}
JSON
tar -C pkg -czf mylib-1.0.0.tar.gz manifest.json payload
rion publish mylib-1.0.0.tar.gz
```

`examples/build_packages.py` builds the demo packages as byte-for-byte reproducible archives
(sorted entries, fixed timestamps, no owner data).

---

*This document was written with AI assistance: the AI model Claude (Anthropic) wrote it at the instruction of Erik Skopp.*
