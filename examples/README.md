# Demo packages

Seven synthetic packages that exercise the interesting cases. They are invented for
demonstration only: no real PDK, cell library or simulation model, and no confidential data.
Every archive carries a CC0 notice.

| Package | Versions | Depends on | Shows |
|---|---|---|---|
| `demo-stdcells` | 1.0.0, 1.1.0, 2.0.0 | nothing | A library with a breaking 2.0.0 |
| `demo-pdk` | 1.0.0, 2.0.0 | `demo-stdcells` 1.x (1.0.0) or 2.x (2.0.0) | PDK-like data tied to a library generation |
| `demo-simmodels` | 1.0.0 | `demo-pdk` >=1,<2 | Simulation models for generation 1 |
| `demo-flow-config` | 1.0.0 | `demo-pdk` >=2 | Flow configuration for generation 2 |
| `demo-cycle-a`, `demo-cycle-b` | 1.0.0 | each other | A dependency cycle |
| `demo-conflict` | 1.0.0 | `demo-stdcells` <2 and `demo-flow-config` | A conflict that must fail |

## Use

Build the archives (into `examples/dist/`, not tracked by git):

```bash
python3 examples/build_packages.py
```

Publish all of them to the configured server (log in as a maintainer or administrator
first):

```bash
rion login --username maint
./examples/publish_demo.sh
```

Then try the scenarios:

```bash
rion install demo-simmodels demo-flow-config   # both PDK generations, side by side
rion list
rion install demo-cycle-a                       # works, a cycle is fine
rion install demo-conflict                      # fails before downloading anything
```

`demo-conflict` needs `demo-stdcells` below 2 and also `demo-flow-config`, which pulls in
`demo-pdk` 2 and therefore `demo-stdcells` 2. Inside one closure only one version per name is
allowed, so resolution fails. Compare with the first command, where the two generations are
separate requests and therefore separate closures.

The archives are reproducible: building twice gives identical bytes and checksums.

---

*This document was written with AI assistance: the AI model Claude (Anthropic) wrote it at the instruction of Erik Skopp.*
