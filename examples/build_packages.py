#!/usr/bin/env python3
"""Build the synthetic demo packages into examples/dist/.

All content is invented for demonstration. Nothing here is a real PDK,
standard-cell library or simulation model. Archives are byte-for-byte
reproducible: sorted entries, fixed timestamps, no owner information.
"""
import gzip
import io
import json
import sys
import tarfile
from pathlib import Path

DIST = Path(__file__).resolve().parent / "dist"
LICENSE = "Synthetic demo package. Public domain (CC0). No real design data.\n"

# name -> version -> (description, dependencies, payload files)
PACKAGES: dict[str, dict[str, tuple[str, dict[str, str], dict[str, str]]]] = {
    "demo-stdcells": {
        "1.0.0": ("Synthetic standard cell library, first release", {}, {
            "stdcells.lib": "library(demo_stdcells) { /* synthetic */ cell(INV_X1) { area: 1.0; } cell(NAND2_X1) { area: 1.5; } }\n",
            "cells.json": json.dumps({"cells": ["INV_X1", "NAND2_X1"]}, indent=2) + "\n",
        }),
        "1.1.0": ("Synthetic standard cell library, adds NOR2", {}, {
            "stdcells.lib": "library(demo_stdcells) { /* synthetic */ cell(INV_X1) { area: 1.0; } cell(NAND2_X1) { area: 1.5; } cell(NOR2_X1) { area: 1.5; } }\n",
            "cells.json": json.dumps({"cells": ["INV_X1", "NAND2_X1", "NOR2_X1"]}, indent=2) + "\n",
        }),
        "2.0.0": ("Synthetic standard cell library, renamed cells", {}, {
            "stdcells.lib": "library(demo_stdcells_v2) { /* synthetic */ cell(INV_1) { area: 0.9; } cell(NAND2_1) { area: 1.3; } }\n",
            "cells.json": json.dumps({"cells": ["INV_1", "NAND2_1"]}, indent=2) + "\n",
        }),
    },
    "demo-pdk": {
        "1.0.0": ("Synthetic process design kit, generation 1", {"demo-stdcells": ">=1.0.0,<2.0.0"}, {
            "tech.cfg": "node = 180nm-demo\nmetal_layers = 4\n",
            "layers.json": json.dumps({"layers": ["poly", "metal1", "metal2", "metal3", "metal4"]}, indent=2) + "\n",
            "rules.drc.txt": "min_width metal1 0.28\nmin_space metal1 0.28\n",
        }),
        "2.0.0": ("Synthetic process design kit, generation 2", {"demo-stdcells": ">=2.0.0,<3.0.0"}, {
            "tech.cfg": "node = 65nm-demo\nmetal_layers = 7\n",
            "layers.json": json.dumps({"layers": ["poly", "metal1", "metal2", "metal3", "metal4", "metal5", "metal6", "metal7"]}, indent=2) + "\n",
            "rules.drc.txt": "min_width metal1 0.09\nmin_space metal1 0.09\n",
        }),
    },
    "demo-simmodels": {
        "1.0.0": ("Synthetic transistor models for generation 1", {"demo-pdk": ">=1.0.0,<2.0.0"}, {
            "models.spice": "* synthetic demo model\n.model nmos_demo nmos level=1 vto=0.7\n.model pmos_demo pmos level=1 vto=-0.7\n",
        }),
    },
    "demo-flow-config": {
        "1.0.0": ("Synthetic design flow configuration for generation 2", {"demo-pdk": ">=2.0.0"}, {
            "flow.json": json.dumps({"steps": ["synthesis", "place", "route", "signoff"], "effort": "medium"}, indent=2) + "\n",
            "constraints.sdc": "create_clock -period 10 clk\n",
        }),
    },
    "demo-cycle-a": {
        "1.0.0": ("Demonstrates a dependency cycle (A needs B)", {"demo-cycle-b": ">=1.0.0"}, {"a.txt": "cycle member A\n"}),
    },
    "demo-cycle-b": {
        "1.0.0": ("Demonstrates a dependency cycle (B needs A)", {"demo-cycle-a": ">=1.0.0"}, {"b.txt": "cycle member B\n"}),
    },
    "demo-conflict": {
        "1.0.0": (
            "Demonstrates a version conflict (needs stdcells 1.x and a flow that needs stdcells 2.x)",
            {"demo-stdcells": "<2.0.0", "demo-flow-config": ">=1.0.0"},
            {"note.txt": "This package cannot be installed on purpose.\n"},
        ),
    },
}

# Publish order: dependencies before dependents.
ORDER = ["demo-stdcells", "demo-pdk", "demo-simmodels", "demo-flow-config",
         "demo-cycle-a", "demo-cycle-b", "demo-conflict"]


def _add(tar: tarfile.TarFile, name: str, data: bytes | None = None, mode: int = 0o644) -> None:
    info = tarfile.TarInfo(name)
    info.mtime = 0
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    if data is None:
        info.type = tarfile.DIRTYPE
        info.mode = 0o755
        tar.addfile(info)
    else:
        info.size = len(data)
        info.mode = mode
        tar.addfile(info, io.BytesIO(data))


def build_one(name: str, version: str) -> bytes:
    description, dependencies, payload = PACKAGES[name][version]
    manifest = {"format_version": 1, "name": name, "version": version,
                "description": description, "dependencies": dependencies}
    raw = io.BytesIO()
    with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as tar:
            _add(tar, "LICENSE", LICENSE.encode())
            _add(tar, "README.md", f"# {name} {version}\n\n{description}.\n\nSynthetic demo content, created with AI assistance (Claude, Anthropic).\n".encode())
            _add(tar, "manifest.json", (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())
            _add(tar, "payload")
            for filename in sorted(payload):
                _add(tar, f"payload/{filename}", payload[filename].encode())
    return raw.getvalue()


def build_all(destination: Path = DIST) -> list[Path]:
    destination.mkdir(parents=True, exist_ok=True)
    built: list[Path] = []
    for name in ORDER:
        for version in sorted(PACKAGES[name]):
            path = destination / f"{name}-{version}.tar.gz"
            path.write_bytes(build_one(name, version))
            built.append(path)
    return built


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else DIST
    for archive in build_all(target):
        print(archive)
