# Development

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -e "./rion[test]" -e "./inor[test]" mypy
```

Python 3.10 or newer. The test suites were run on 3.10 and 3.13 (in containers) as well as
on the local interpreter.

## Tests

Each package has its own tests and is tested on its own, because both define a `helpers`
module for their tests:

```bash
(cd rion && ../.venv/bin/python -m pytest -q)
(cd inor && ../.venv/bin/python -m pytest -q)
.venv/bin/python -m pytest -q tests/e2e
```

| Suite | Covers |
|---|---|
| `rion/tests` | Archive safety (traversal, links, size limits, duplicates, modes), resolver policy (cycles, conflicts, ranges, pre-releases, parallel versions, determinism), lockfiles, install/remove/check/update/upgrade with rollback, the settings file (lookup order, strict validation, comment-preserving edits, template, credentials file, migration, agreement with `docs/configuration.md`), the `rion config` commands, the transport policy, the HTTP client against a local server (redirects, streaming, truncation, upload), Ctrl-C handling, cleanup after a killed install, the messages of the size limits |
| `inor/tests` | Hashing, login, token expiry and revocation, immediate lock-out, roles, package permissions, publish/download/withdraw, immutability, malicious archives, size limit, audit, migrations, the admin CLI, HTTPS policy, the limit on concurrent password checks (503) |
| `tests/e2e` | A real INOR process driven through the real `inor` and `rion` commands: administrator, maintainer and user, permissions, publishing the demo packages, installing with parallel library versions, lockfile reinstall, conflicts, removal, disabling a user and proving the old token is dead |

Type checking, with every function annotated:

```bash
.venv/bin/python -m mypy --disallow-untyped-defs --disallow-incomplete-defs rion/src/rion inor/src/inor
```

The test files use `unittest` classes and are run with pytest. RION's tests also pass with
`python -m unittest discover -s tests`.

## Demo packages

`examples/build_packages.py` builds reproducible synthetic archives into `examples/dist/`
(ignored by git). The tests build their own copy from the same definitions.

## Database migrations (INOR)

Append a tuple of statements to `MIGRATIONS` in `inor/src/inor/database.py`. Never edit an
existing entry. The index becomes the new `PRAGMA user_version`, applied inside one
transaction at startup. Add a test in `inor/tests/test_auth.py`. RION's local database works
the same way in `rion/src/rion/database.py`.

## Continuous integration

GitHub Actions workflows live in `.github/workflows/`:

| Workflow | Runs | Does |
|---|---|---|
| `rion.yml` | on changes to `rion/` or `examples/` | Tests on Python 3.10 then 3.13, builds wheel and sdist, checks them |
| `inor.yml` | on changes to `inor/` | Tests on Python 3.10 then 3.13, builds wheel and sdist, builds the image for amd64 and arm64 without pushing |
| `e2e.yml` | on changes to either package | The end-to-end test |
| `docs-pdf.yml` | on changes to `docs/`, `Praesentation/`, `presentation-web/`, `site/`, `examples/` or the tests | Builds the five PDFs, tests the web presentation (Playwright), builds the project page and keeps the PDFs as an artifact. On `main` it also deploys the page to GitHub Pages and copies the PDFs to the Nextcloud (folder `Projects/IMMS-PackageManager`, needs the secrets `NEXTCLOUD_USER` and `NEXTCLOUD_APP_PASSWORD`) |

Steps run one after another inside a single job per workflow so the log reads top to bottom.

Patch and minor updates of Dependabot are merged by the `automerge` job of `docs-pdf.yml` once the
build has passed. Major updates stay open for a manual review.

### Releases

Nothing is published automatically. RION is not published on PyPI and will not be, this is a demo
project. `inor.yml` has a `publish` job that runs only when the workflow is started manually with
**publish** ticked, waits for approval of the GitHub environment `release` and pushes
`ghcr.io/<owner>/inor:latest` for both architectures.

The `release` environment has a required reviewer, the repository owner, so a publish waits for
that approval. The test and build parts of these workflows have run successfully on GitHub,
including the amd64 and arm64 image build. The INOR `publish` job has been run once by hand
(2 December 2026) and pushed `ghcr.io/eskopp/inor:latest`, see [docker.md](docker.md).

## Documents and project page

The Lastenheft, the Pflichtenheft, the test report, the comparison with 2022 and the
presentation are LaTeX documents. The PDFs are build results and are **not** stored in the
repository:

```bash
make all        # all five PDFs (needs LaTeX with KOMA-Script and lmodern, and Ghostscript)
make site       # the project page into site/public (needs Hugo, Go, poppler and Node.js)
make serve      # show the project page at http://localhost:1313
make clean      # remove every build result
make help
```

`docs/spezifikation/gen_testverzeichnis.py` generates the test directory, the table of test
groups, the test numbers and the date ("Stand", the date of the last commit) from the repository.
A new test file has to be listed in `GROUPS` there, otherwise the script stops. The `docs-pdf`
workflow does the same on GitHub and deploys the project page on `main`. The page is
https://rion.erikskopp.de, built with Hugo and Hextra from `site/`; `site/prepare.py` copies
`docs/*.md` and copies the PDFs.

The presentation also exists as a web presentation (Reveal.js) in `presentation-web/`. It is
independent of Hugo, has its own tests and is added to the page at `/slides/`, see
[presentation-web/README.md](../presentation-web/README.md).

## Repository layout

```text
rion/            client package (src/, tests/, pyproject.toml)
inor/            server package (src/, tests/, Dockerfile, pyproject.toml)
examples/        synthetic demo packages and their build script
tests/e2e/       end-to-end test
docs/            documentation (Markdown) and the LaTeX documents (spezifikation/, testprotokoll/, vergleich/)
Praesentation/   the presentation (LaTeX, Beamer)
presentation-web/ the presentation as a web page (Reveal.js, npm, Playwright tests)
site/            the project page (Hugo, Hextra)
Makefile         builds the documents and the project page
client/ server/  historical 2022 project, frozen, do not use
compose.yaml     INOR deployment
```

---

*This document was written with AI assistance: the AI model Claude (Anthropic) wrote it at the instruction of Erik Skopp.*
