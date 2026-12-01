import json
from pathlib import Path

from .errors import InstallError
from .resolver import ResolutionPlan


LOCK_VERSION = 1


def render_lock(plan: ResolutionPlan) -> str:
    document = {
        "lock_version": LOCK_VERSION,
        "roots": dict(sorted(plan.roots.items())),
        "packages": [
            {"name": item.name, "version": item.version, "sha256": item.sha256,
             "dependencies": dict(sorted(item.resolved.items()))}
            for item in sorted(plan.items, key=lambda entry: (entry.name, entry.version))
        ],
    }
    return json.dumps(document, indent=2, sort_keys=True) + "\n"


def write_lock(path: Path, plan: ResolutionPlan) -> None:
    path.write_text(render_lock(plan), encoding="utf-8")


def read_lock(path: Path) -> dict:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InstallError(f"Cannot read lockfile {path}: {exc}") from exc
    if not isinstance(document, dict) or document.get("lock_version") != LOCK_VERSION:
        raise InstallError("Unsupported lockfile format")
    packages = document.get("packages")
    roots = document.get("roots")
    if not isinstance(packages, list) or not isinstance(roots, dict):
        raise InstallError("Malformed lockfile")
    for entry in packages:
        if not (isinstance(entry, dict) and {"name", "version", "sha256", "dependencies"} <= entry.keys()):
            raise InstallError("Malformed lockfile entry")
    return document
