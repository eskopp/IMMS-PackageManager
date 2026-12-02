# IMMS-PackageManager

RION is a command-line package manager and INOR is the package server it talks to. Together
they distribute versioned packages of arbitrary files (libraries, configuration, simulation
models, hardware descriptions, PDK-like data) with dependency resolution, access control and
checksum-verified installation.

> [!IMPORTANT]
> **Written with AI assistance.** The current implementation (`rion/`, `inor/`, the tests, the
> example packages, all documentation including the Lastenheft and Pflichtenheft, and the
> presentation) was written by the AI model Claude (Anthropic) at the instruction of Erik Skopp.
> Erik Skopp set the goals, requirements and decisions and steered the work. The code was not
> written by hand and has not been fully reviewed by a person or audited independently.
> The 2022 student project in `client/` and `server/` is older and is not AI generated.

> [!NOTE]
> This re-implementation is an independent effort. It is not commissioned, supported or
> endorsed by IMMS, and it contains no IMMS-internal or confidential functionality. All
> example packages are synthetic.

## Two generations in one repository

| | Historical project (2022) | Current implementation |
|---|---|---|
| Location | [`client/`](client), [`server/`](server) | [`rion/`](rion), [`inor/`](inor) |
| Origin | Student software project (TU Ilmenau, in cooperation with IMMS) | Re-implementation of the idea, no code reused |
| State | Never finished, serious bugs and security holes | First working version, see [Status](#status) |
| Use | Reference only, **do not deploy** | Usable, see below |

The historical state is frozen at the tag
[`uni-2022`](https://github.com/eskopp/IMMS-PackageManager/releases/tag/uni-2022).
The two implementations do not import each other.

## Quick start

Start the server (needs Docker):

```bash
docker compose up -d
printf '%s\n' 'choose-a-long-password' | docker compose exec -T inor inor user create --username admin --password-stdin
```

Install the client and use it:

```bash
python3 -m pip install ./rion
rion config set server.url http://localhost:8000
rion login --username admin
rion search
```

Try it with the synthetic demo packages:

```bash
cd examples && ./publish_demo.sh && cd ..
rion install demo-simmodels demo-flow-config   # two PDK generations side by side
rion list
rion check
```

See [docs/quickstart.md](docs/quickstart.md) for the full walk-through.

## Documentation

| Document | Content |
|---|---|
| [docs/quickstart.md](docs/quickstart.md) | Installation and first steps |
| [docs/architecture.md](docs/architecture.md) | Components, responsibilities, data flow |
| [docs/package-format.md](docs/package-format.md) | Archive layout and manifest specification |
| [docs/dependency-resolution.md](docs/dependency-resolution.md) | The dependency policy |
| [docs/cli.md](docs/cli.md) | `rion` and `inor` command reference |
| [docs/configuration.md](docs/configuration.md) | The RION settings file and the credentials file |
| [docs/api.md](docs/api.md) | REST API reference |
| [docs/security.md](docs/security.md) | Security concept and known limitations |
| [docs/docker.md](docs/docker.md) | Deployment, HTTPS proxy, backup and restore |
| [docs/development.md](docs/development.md) | Development, tests, CI |
| [examples/README.md](examples/README.md) | The synthetic demo packages |

The documentation, the slides and the PDFs (Lastenheft, Pflichtenheft, test report) are also on
https://rion.erikskopp.de. The PDFs are built from the LaTeX sources and are not stored in the
repository, see [docs/development.md](docs/development.md).

## Status

Working and tested: user and token management, roles plus per-package permissions, publishing
and downloading, immutable and withdrawable versions, dependency resolution with lockfiles,
parallel versions, checksum-verified all-or-nothing installation, Docker deployment with
backup and restore, and an end-to-end test.

Not implemented (see [docs/security.md](docs/security.md) and
[docs/dependency-resolution.md](docs/dependency-resolution.md) for the reasoning):
package signatures, multiple servers, an offline cache, project-local environments, login
rate limiting, backtracking in the resolver. RION is developed and tested on Linux only.

Nothing is published automatically. The `publish` jobs of the release workflows run only when
started by hand and wait for approval of the `release` environment. The INOR image was published
once by hand to `ghcr.io/eskopp/inor:latest` (see [docs/docker.md](docs/docker.md)). RION is not
on PyPI.

## License

MIT, see [LICENSE](LICENSE).
