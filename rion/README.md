# RION

RION is the command-line package manager for [INOR](../inor) servers. It resolves
dependencies before downloading, verifies checksums, installs all-or-nothing, and can keep
several versions of a package side by side.

```bash
pip install .
rion config set server.url https://packages.example.org
rion login
rion install demo-pdk
```

Commands: [`docs/cli.md`](../docs/cli.md). Settings file: [`docs/configuration.md`](../docs/configuration.md). Dependency policy:
[`docs/dependency-resolution.md`](../docs/dependency-resolution.md).

Tests: `pip install -e ".[test]" && python -m pytest -q`.

---

*This document was written with AI assistance: the AI model Claude (Anthropic) wrote it at the instruction of Erik Skopp.*
