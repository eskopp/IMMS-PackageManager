# Dependency policy

This is the policy RION implements. It was fixed before the resolver was written and the
resolver tests encode each rule.

## Summary

- Every package you ask for gets its **own dependency closure** with exactly **one version
  per package name** inside it.
- Closures of different requested packages are **independent**. They may pick different
  versions of the same library, and RION installs those versions **side by side**.
- A conflict inside one closure is an error. It is reported **before anything is
  downloaded**.
- Resolution never looks at what is installed locally, so the same inputs give the same plan.

## Why per-request closures

A single global "one version per name" rule would reject a perfectly reasonable situation:
a flow for an older process node needs `demo-stdcells` 1.x while a flow for a newer node needs
`demo-stdcells` 2.x. A "silently pick whatever works" rule would be worse, because a library
could change under a package that was tested against another version.

The compromise: what a package was built against is resolved once, consistently, and never
changed by installing something else. Requesting both flows installs both libraries.

## Rules

1. **Names.** A package is identified by its exact lowercase name. `-`, `_` and `.` are not
   treated as equivalent.
2. **Artifacts.** Name plus exact version identifies one immutable artifact. It is installed
   to `<install-root>/<name>-<version>/`.
3. **Requirements.** A requirement is a name with an optional PEP 440 specifier, such as
   `demo-pdk`, `demo-pdk==1.0.0` or `demo-pdk>=1,<2`. Extras, environment markers and URLs
   are rejected.
4. **Ordering.** Versions are ordered by PEP 440, so `1.10.0` is newer than `1.9.0`.
5. **Pre-releases.** A pre-release (`2.0.0rc1`) is only eligible when a specifier names a
   pre-release itself, such as `>=2.0.0rc1`. This is implemented in RION and does not depend
   on the defaults of the installed `packaging` release.
6. **One command, one name.** If a package is named twice in one command, the specifiers are
   combined (logical AND). `install "lib>=2" "lib<3"` means `lib>=2,<3`; contradictory
   specifiers fail.
7. **Closures.** Each requested package is resolved on its own, in alphabetical order. Inside
   a closure the resolver walks the dependencies depth-first in alphabetical order and takes
   the **highest version** that satisfies the specifier. Once a name has a version in that
   closure, every later requirement on it must accept that version, otherwise resolution
   fails with a message naming both requirements.
8. **No backtracking.** The resolver never retries with an older version. A conflict that a
   cleverer search could avoid is reported instead. This keeps the result predictable and
   explainable; the workaround is a tighter specifier.
9. **Cycles.** Cyclic dependencies are accepted. A package that is already selected in the
   closure is not visited again, so the walk ends. Installation order places dependencies
   first and is arbitrary inside a cycle.
10. **Sharing between closures.** If two requested packages both end up needing the very same
    `name==version`, it is installed once, but only if both closures chose identical versions
    for its own dependencies. Otherwise resolution fails, because one directory can only
    belong to one set of links. Install the two packages in separate commands or loosen the
    requirements.
11. **Independence from local state.** Already installed packages are not constraints. A
    plan is computed from server data only. Anything already installed with the same links
    is skipped; installed with different links is an error asking you to remove it first.
12. **Plan before action.** No download starts until the whole plan exists. Installation is
    all or nothing.

## What "used" means

RION installs and records the versions; it does not run your tools. Which installed version a
design flow uses is up to that flow. `rion list` prints every install path, and the local
database stores which dependency version each installed package was resolved against
(checked by `rion check`).

## Lockfile

`rion install --write-lock rion.lock <requirements>` writes the resolved plan:

```json
{
  "lock_version": 1,
  "roots": {"demo-flow-config": "1.0.0", "demo-simmodels": "1.0.0"},
  "packages": [
    {"name": "demo-pdk", "version": "1.0.0", "sha256": "…",
     "dependencies": {"demo-stdcells": "1.1.0"}}
  ]
}
```

The file is deterministic: the same requirements against the same server produce the same
bytes, regardless of the order of arguments. `rion install --from-lock rion.lock` installs
exactly this set. It asks the server for each listed version and **refuses to continue if a
checksum differs from the lockfile**. Because published versions are immutable, a changed
checksum means something is wrong.

## Removing and upgrading

- `rion remove <name> [version]` refuses while another installed package was resolved against
  that version. `--force` overrides this; `rion check` then reports the breakage.
- `rion upgrade` installs the newest version of each package you requested explicitly, next to
  the old one. Old versions stay until you remove them. Packages that are only dependencies
  are not upgraded on their own; they follow their dependents.

## Known limitations

- No backtracking (rule 8).
- The policy has no notion of "one version for the whole machine". If you need that, install
  everything in one command and keep the specifiers aligned.
- Concurrent `rion` processes on the same install root are not coordinated.

---

*This document was written with AI assistance: the AI model Claude (Anthropic) wrote it at the instruction of Erik Skopp.*
