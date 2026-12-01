# Quickstart

## Requirements

- Python 3.10 or newer for RION and for running INOR without Docker
- Docker with Compose for the recommended INOR deployment
- Linux. Other platforms are untested.

## 1. Start INOR

```bash
docker compose up -d
```

The server listens on `127.0.0.1:8000` only (`INOR_PORT` changes the port). Put an HTTPS
reverse proxy in front of it for anything beyond local use, see [docker.md](docker.md).

Create the first administrator. The first account is always an administrator:

```bash
printf '%s\n' 'a-long-password-of-12-or-more-characters' | \
  docker compose exec -T inor inor user create --username admin --password-stdin
```

Without `--password-stdin` the command asks for the password interactively
(`docker compose exec inor inor user create`).

Create further accounts the same way, for example a maintainer who may publish and a normal
user:

```bash
docker compose exec inor inor user create --username maint --role maintainer
docker compose exec inor inor user create --username reader
```

## 2. Install RION

```bash
python3 -m pip install ./rion
rion config set server.url http://localhost:8000
rion login --username maint
```

`rion` refuses plain `http://` for hosts other than `localhost`, `127.0.0.1` and `::1`
unless you run `rion config allow-insecure on`. All settings live in one commented file,
see [configuration.md](configuration.md).

## 3. Publish packages

A package is a `.tar.gz` archive, see [package-format.md](package-format.md). The repository
ships synthetic demo packages:

```bash
cd examples && ./publish_demo.sh && cd ..
```

Whoever publishes a new package automatically receives the `publish` permission for it.

## 4. Give users access

Roles alone grant no access to packages. An administrator grants per-package permissions:

```bash
docker compose exec inor inor permission grant reader demo-pdk read
docker compose exec inor inor permission list
```

`read` allows search, info, download and install. `publish` additionally allows uploading and
withdrawing versions (the user also needs the `maintainer` or `admin` role).

## 5. Install and verify

```bash
rion login --username reader
rion search demo
rion info demo-pdk
rion install demo-simmodels demo-flow-config
rion list
rion check
```

`demo-simmodels` needs `demo-pdk` 1.x and `demo-flow-config` needs `demo-pdk` 2.x. RION
installs both generations, with their own `demo-stdcells` versions, side by side under
`~/.local/share/rion/packages/`. Why this works is explained in
[dependency-resolution.md](dependency-resolution.md).

Reproducible installs with a lockfile:

```bash
rion install --write-lock rion.lock demo-simmodels demo-flow-config
rion install --from-lock rion.lock          # on another machine
```

## 6. Take access away

```bash
docker compose exec inor inor user disable reader
```

Disabling a user revokes all their tokens at once. Existing logins stop working with the next
request.

---

*This document was written with AI assistance: the AI model Claude (Anthropic) wrote it at the instruction of Erik Skopp.*
