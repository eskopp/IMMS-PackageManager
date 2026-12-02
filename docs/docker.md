# Docker deployment

## Start

```bash
docker compose up -d
docker compose ps          # the inor service should become "healthy"
```

`compose.yaml` builds `inor/Dockerfile`, runs the server as the unprivileged user `inor`
(uid 10001), stores everything in the named volume `inor-data` (mounted at `/var/lib/inor`)
and publishes the port on `127.0.0.1` only. A health check calls `GET /health` every 30
seconds.

Create the first administrator as shown in the [quickstart](quickstart.md).

## Use the published image

A ready-made image for `linux/amd64` and `linux/arm64` is published to the GitHub Container
Registry, so you do not have to build it yourself:

```bash
docker run -d --name inor -p 127.0.0.1:8000:8000 -v inor-data:/var/lib/inor \
  ghcr.io/eskopp/inor:latest
printf '%s\n' 'choose-a-long-password' | docker exec -i inor inor user create --username admin --password-stdin
```

The volume keeps the database and the archives when the container is replaced. In
`compose.yaml` you can use the image instead of building it: replace the `build:` block of
the `inor` service with `image: ghcr.io/eskopp/inor:latest`.

The image is published by hand (the `publish` input of the `inor` workflow, behind the
`release` environment). There are no version tags yet, only `latest`, which is the state of
the last manual publish and not necessarily the newest `main`. For a reproducible setup build
the image from a commit with `docker compose build`.

## Configuration

Configuration comes from environment variables. Nothing secret is built into the image.

| Variable | Default | Meaning |
|---|---|---|
| `INOR_DATA_DIR` | `/var/lib/inor` | Directory for the database and archives |
| `INOR_DATABASE` | `$INOR_DATA_DIR/inor.db` | Database file |
| `INOR_ARCHIVE_DIR` | `$INOR_DATA_DIR/archives` | Archive directory |
| `INOR_TOKEN_TTL_HOURS` | `24` | Lifetime of access tokens |
| `INOR_MAX_ARCHIVE_MB` | `2048` | Largest accepted upload |
| `INOR_MAX_CONCURRENT_HASHES` | `4` | How many password checks may run at the same time (see below) |
| `INOR_HASH_WAIT_SECONDS` | `10` | How long a request waits for a free password check before it gets `503` |
| `INOR_MEMORY_LIMIT` | `768m` | Memory limit of the container in `compose.yaml` (compose variable) |
| `INOR_REQUIRE_HTTPS` | `false` | Refuse requests that did not arrive over HTTPS |
| `INOR_PORT` | `8000` | Host port in `compose.yaml` (compose variable) |

Set values in a `.env` file next to `compose.yaml` or in the shell. For production set
`INOR_REQUIRE_HTTPS=true` and run behind a TLS-terminating proxy.

## Load from password checks

A password check (Argon2id) deliberately needs about 64 MiB of memory and some CPU time. A flood
of login attempts could therefore use up the memory of the host. Three layers protect against
this:

1. INOR runs at most `INOR_MAX_CONCURRENT_HASHES` password checks at once. A request that finds
   no free slot within `INOR_HASH_WAIT_SECONDS` gets `503` with code `busy` and a `Retry-After`
   header. This also applies to creating users, which hashes a password as well.
2. `compose.yaml` limits the container memory (`INOR_MEMORY_LIMIT`), so a problem stays inside
   the container and does not affect other services on the same host.
3. The reverse proxy limits how often a client may call the login (see the example below).

## HTTPS reverse proxy

INOR speaks plain HTTP and expects a proxy in front of it. The container starts Uvicorn with
`--proxy-headers`. The proxy must set `X-Forwarded-Proto` itself (overwriting what clients
send) and should limit the body size.

Example for nginx (not tested as part of this repository):

```nginx
# in the http block
limit_req_zone $binary_remote_addr zone=inor_login:10m rate=5r/s;

server {
    listen 443 ssl;
    server_name packages.example.org;
    # ssl_certificate / ssl_certificate_key ...

    client_max_body_size 2g;

    # Limit login attempts per client address (zone is defined in the http block)
    location = /api/v1/auth/login {
        limit_req zone=inor_login burst=5 nodelay;
        limit_req_status 429;
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_request_buffering off;
    }
}
```

Clients then use `rion config set server.url https://packages.example.org`.

## Backup

Two things must be saved together: the database and the `archives/` directory. Copy the
database with SQLite's online backup so the copy is consistent while the server runs:

```bash
docker compose exec -T inor python -c "import sqlite3; s=sqlite3.connect('/var/lib/inor/inor.db'); d=sqlite3.connect('/var/lib/inor/backup.db'); s.backup(d); d.close()"
docker compose exec -T inor tar czf - -C /var/lib/inor archives backup.db > inor-backup.tgz
docker compose exec -T inor rm /var/lib/inor/backup.db
```

Keep `inor-backup.tgz` somewhere safe. It contains password hashes and package contents, so
treat it as confidential. Take a backup before every upgrade.

## Restore

This replaces the current data. Stop the server, unpack into the volume, start again:

```bash
docker compose stop inor
docker compose run --rm --no-deps -T --entrypoint sh inor -c \
  'rm -rf /var/lib/inor/archives /var/lib/inor/inor.db \
   && tar xzf - -C /var/lib/inor \
   && mv /var/lib/inor/backup.db /var/lib/inor/inor.db \
   && chmod 600 /var/lib/inor/inor.db' < inor-backup.tgz
docker compose up -d
```

To restore onto a brand-new host, install Docker, copy `compose.yaml` and the `inor/`
directory, run `docker compose up -d` once so the volume exists, then follow the steps above.

This procedure was exercised end to end: publish packages, take a backup, destroy the
container and the volume, restore, and compare the checksums of the served packages (they
were identical).

## Upgrading

```bash
git pull
docker compose build
docker compose up -d
```

Schema migrations run automatically at startup. A database written by a newer INOR than the
running one is refused with an error instead of being modified.

## Without Docker

```bash
python3 -m pip install ./inor
export INOR_DATA_DIR=/var/lib/inor
inor user create
uvicorn inor.app:create_app --factory --host 127.0.0.1 --port 8000 --proxy-headers
```

## Images for other architectures

The CI workflow builds the image for `linux/amd64` and `linux/arm64` to check that both
build. It does not push anything unless a release is started by hand, see
[development.md](development.md).

---

*This document was written with AI assistance: the AI model Claude (Anthropic) wrote it at the instruction of Erik Skopp.*
