# INOR

INOR is the HTTP package server for [RION](../rion). It stores package metadata in SQLite and
package archives on disk, and provides authentication, roles, per-package permissions and an
audit log.

```bash
pip install .
inor user create                     # the first account becomes an administrator
uvicorn inor.app:create_app --factory --host 127.0.0.1 --port 8000
```

The recommended way to run it is Docker, see [`docs/docker.md`](../docs/docker.md). API
reference: [`docs/api.md`](../docs/api.md). Commands: [`docs/cli.md`](../docs/cli.md).

Tests: `pip install -e ".[test]" && python -m pytest -q`.

---

*This document was written with AI assistance: the AI model Claude (Anthropic) wrote it at the instruction of Erik Skopp.*
