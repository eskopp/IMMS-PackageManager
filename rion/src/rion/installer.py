import logging
import os
import secrets
import shutil
import sqlite3
import time
from pathlib import Path

from packaging.specifiers import SpecifierSet
from packaging.version import Version

from .api import ApiClient
from .archive import Limits, format_size, read_manifest, validate_and_extract
from .database import LocalDatabase, utc_now
from .errors import ApiError, ArchiveError, InstallError, ResolutionError
from .lockfile import read_lock, write_lock
from .resolver import ResolutionItem, ResolutionPlan, Resolver

logger = logging.getLogger("rion")

STAGING_PREFIX = ".staging-"
OWNER_FILE = ".owner"
GRACE_SECONDS = 5 * 60
MAX_STAGING_AGE_SECONDS = 24 * 60 * 60


def _process_exists(pid: int) -> bool:
    if pid == os.getpid():
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class PackageManager:
    def __init__(self, client: ApiClient, database: LocalDatabase, install_root: Path,
                 limits: Limits | None = None) -> None:
        self.client = client
        self.database = database
        self.install_root = install_root
        self.limits = limits or Limits.defaults()

    def target(self, name: str, version: str) -> Path:
        return self.install_root / f"{name}-{version}"

    def candidates(self, name: str) -> list[dict]:
        try:
            versions = self.client.request("GET", f"/packages/{self.client.quote(name)}/versions")
        except ApiError as exc:
            if exc.status in {403, 404}:
                raise ResolutionError(
                    f"Package {name!r} does not exist or you may not read it") from exc
            raise
        return list(versions or [])

    def plan(self, requirements: list[str]) -> ResolutionPlan:
        return Resolver(self.candidates).resolve(requirements)

    def plan_from_lock(self, lock_path: Path) -> ResolutionPlan:
        document = read_lock(lock_path)
        items: list[ResolutionItem] = []
        for entry in document["packages"]:
            name, version = str(entry["name"]), str(entry["version"])
            detail = self.client.request(
                "GET", f"/packages/{self.client.quote(name)}/{self.client.quote(version)}")
            if detail["sha256"] != entry["sha256"]:
                raise InstallError(
                    f"Checksum of {name} {version} differs from the lockfile; refusing to install")
            items.append(ResolutionItem(
                name=name, version=version, dependencies=dict(detail["dependencies"]),
                resolved={str(k): str(v) for k, v in dict(entry["dependencies"]).items()},
                sha256=detail["sha256"], size=int(detail["size"])))
        return ResolutionPlan(tuple(items), {str(k): str(v) for k, v in document["roots"].items()})

    def install(self, requirements: list[str], lock_out: Path | None = None,
                dry_run: bool = False) -> list[ResolutionItem]:
        plan = self.plan(requirements)
        if lock_out is not None:
            write_lock(lock_out, plan)
        if dry_run:
            return list(plan.items)
        return self.execute(plan)

    def install_locked(self, lock_path: Path) -> list[ResolutionItem]:
        return self.execute(self.plan_from_lock(lock_path))

    def execute(self, plan: ResolutionPlan) -> list[ResolutionItem]:
        """Install a complete plan, or nothing at all."""
        pending: list[ResolutionItem] = []
        for item in plan.items:
            existing = self.database.get(item.name, item.version)
            if existing is None:
                if self.target(item.name, item.version).exists():
                    raise InstallError(
                        f"{self.target(item.name, item.version)} already exists but is not "
                        "managed by RION; refusing to overwrite it")
                pending.append(item)
            elif self.database.links(item.name, item.version) != item.resolved:
                raise InstallError(
                    f"{item.name} {item.version} is already installed with different "
                    "dependency versions; remove it first")
        self.install_root.mkdir(parents=True, exist_ok=True)
        self.remove_stale_staging()
        staging = self.install_root / f"{STAGING_PREFIX}{secrets.token_hex(8)}"
        staging.mkdir(mode=0o700)
        (staging / OWNER_FILE).write_text(f"{os.getpid()}\n", encoding="utf-8")
        moved: list[Path] = []
        try:
            prepared = [(item, self._fetch(item, staging)) for item in pending]
            for item, source in prepared:
                destination = self.target(item.name, item.version)
                os.rename(source, destination)
                moved.append(destination)
            self._record(plan, pending)
        except BaseException:
            for path in moved:
                shutil.rmtree(path, ignore_errors=True)
            raise
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        return pending

    def _fetch(self, item: ResolutionItem, staging: Path) -> Path:
        label = f"{item.name} {item.version}"
        archive = staging / f"{item.name}-{item.version}.tar.gz"
        path = f"/packages/{self.client.quote(item.name)}/{self.client.quote(item.version)}/download"
        if item.size and item.size > self.limits.max_archive_size:
            raise InstallError(
                f"{label} is {format_size(item.size)} large, more than the setting limits.max_archive_mb "
                f"allows ({format_size(self.limits.max_archive_size)}). Raise the setting if you trust this package")
        logger.info("downloading %s", label)
        digest = self.client.download(path, archive, self.limits.max_archive_size, item.size or None)
        if item.sha256 and digest != item.sha256:
            raise InstallError(f"Checksum mismatch for {label}: expected {item.sha256}, got {digest}")
        extracted = staging / f"{item.name}-{item.version}"
        manifest = validate_and_extract(archive, extracted, self.limits)
        archive.unlink()
        if manifest["name"] != item.name or manifest["version"] != item.version:
            raise ArchiveError(f"Archive for {label} contains {manifest['name']} {manifest['version']}")
        if dict(manifest["dependencies"]) != item.dependencies:
            raise ArchiveError(f"Dependencies in the archive for {label} differ from the server metadata")
        return extracted

    def _record(self, plan: ResolutionPlan, installed: list[ResolutionItem]) -> None:
        now = utc_now()
        with self.database.connect() as connection:
            for item in installed:
                connection.execute(
                    "INSERT INTO installed(name,version,sha256,install_path,requested,installed_at) "
                    "VALUES(?,?,?,?,0,?)",
                    (item.name, item.version, item.sha256,
                     str(self.target(item.name, item.version)), now))
                for dependency, version in item.resolved.items():
                    connection.execute(
                        "INSERT INTO links(name,version,dep_name,dep_version,specifier) "
                        "VALUES(?,?,?,?,?)",
                        (item.name, item.version, dependency, version, item.dependencies[dependency]))
            for name, version in plan.roots.items():
                connection.execute("UPDATE installed SET requested = 1 WHERE name = ? AND version = ?",
                                   (name, version))

    def remove(self, name: str, version: str | None = None, force: bool = False) -> tuple[str, str]:
        rows = [row for row in self.database.installed() if row["name"] == name]
        if version is not None:
            rows = [row for row in rows if row["version"] == version]
        if not rows:
            raise InstallError(f"{name}{' ' + version if version else ''} is not installed")
        if len(rows) > 1:
            versions = ", ".join(row["version"] for row in rows)
            raise InstallError(f"Several versions of {name} are installed ({versions}); name one")
        row = rows[0]
        dependents = [pair for pair in self.database.dependents(row["name"], row["version"])
                      if pair != (row["name"], row["version"])]
        if dependents and not force:
            listing = ", ".join(f"{n} {v}" for n, v in dependents)
            raise InstallError(f"{name} {row['version']} is required by {listing}; use --force")
        expected = self.target(row["name"], row["version"])
        if Path(row["install_path"]) != expected or expected.is_symlink():
            raise InstallError(f"Refusing to delete unexpected path {row['install_path']}")
        shutil.rmtree(expected)
        with self.database.connect() as connection:
            connection.execute("DELETE FROM installed WHERE name = ? AND version = ?",
                               (row["name"], row["version"]))
        return row["name"], row["version"]

    def stale_staging(self) -> list[Path]:
        """Staging directories of installations that no longer run (for example after a kill).

        A directory is stale when the process named in its owner file is gone, when it has no
        usable owner file and is older than a few minutes, or when it is older than a day.
        Directories of installations that are still running are never listed.
        """
        if not self.install_root.is_dir():
            return []
        stale: list[Path] = []
        now = time.time()
        for path in sorted(self.install_root.glob(f"{STAGING_PREFIX}*")):
            if not path.is_dir() or path.is_symlink():
                continue
            try:
                age = now - path.stat().st_mtime
            except OSError:
                continue
            try:
                owner = int((path / OWNER_FILE).read_text(encoding="utf-8").strip())
            except (OSError, ValueError):
                if age > GRACE_SECONDS:
                    stale.append(path)
                continue
            if not _process_exists(owner) or age > MAX_STAGING_AGE_SECONDS:
                stale.append(path)
        return stale

    def remove_stale_staging(self) -> list[Path]:
        removed: list[Path] = []
        for path in self.stale_staging():
            shutil.rmtree(path, ignore_errors=True)
            if not path.exists():
                removed.append(path)
                logger.warning("rion: removed leftover staging directory %s of an interrupted "
                               "installation", path)
        return removed

    def check(self) -> list[str]:
        problems: list[str] = []
        installed = {(row["name"], row["version"]) for row in self.database.installed()}
        for row in self.database.installed():
            label = f"{row['name']} {row['version']}"
            path = Path(row["install_path"])
            if not path.is_dir():
                problems.append(f"{label}: installation directory {path} is missing")
            elif not (path / "manifest.json").is_file():
                problems.append(f"{label}: manifest.json is missing")
            with self.database.connect() as connection:
                links = connection.execute(
                    "SELECT dep_name, dep_version, specifier FROM links WHERE name = ? AND version = ?",
                    (row["name"], row["version"])).fetchall()
            for link in links:
                if (link["dep_name"], link["dep_version"]) not in installed:
                    problems.append(f"{label}: dependency {link['dep_name']} {link['dep_version']} "
                                    "is not installed")
                elif not SpecifierSet(link["specifier"]).contains(Version(link["dep_version"]), prereleases=True):
                    problems.append(f"{label}: {link['dep_name']} {link['dep_version']} does not "
                                    f"satisfy {link['specifier']}")
        if self.install_root.is_dir():
            for stale in self.stale_staging():
                problems.append(f"leftover staging directory {stale} (interrupted install; "
                                "the next 'rion install' removes it)")
        return problems

    def update(self) -> list[tuple[str, str, str]]:
        """Refresh the cached latest version of every installed package."""
        results: list[tuple[str, str, str]] = []
        names = sorted({row["name"] for row in self.database.installed()})
        for name in names:
            try:
                versions = self.candidates(name)
            except (ApiError, ResolutionError) as exc:
                logger.warning("cannot check %s: %s", name, exc)
                continue
            if not versions:
                continue
            latest = max((Version(item["version"]) for item in versions))
            current = max(Version(row["version"]) for row in self.database.installed()
                          if row["name"] == name)
            with self.database.connect() as connection:
                connection.execute(
                    "INSERT INTO index_cache(name, latest, checked_at) VALUES(?,?,?) "
                    "ON CONFLICT(name) DO UPDATE SET latest = excluded.latest, "
                    "checked_at = excluded.checked_at", (name, str(latest), utc_now()))
            results.append((name, str(current), str(latest)))
        return results

    def upgrade(self) -> list[ResolutionItem]:
        """Install the newest version of each explicitly requested package next to the old one."""
        requirements: list[str] = []
        for name, current, latest in self.update():
            requested = [row for row in self.database.installed()
                         if row["name"] == name and row["requested"]]
            if requested and Version(latest) > Version(current):
                requirements.append(f"{name}=={latest}")
        if not requirements:
            return []
        return self.install(requirements)

    def publish(self, archive: Path) -> dict:
        manifest = read_manifest(archive, self.limits)
        name = manifest["name"]
        quoted = self.client.quote(name)
        try:
            self.client.request("GET", f"/packages/{quoted}")
        except ApiError as exc:
            if exc.status != 404:
                raise
            self.client.request("POST", "/packages",
                                {"name": name, "description": manifest.get("description", "")})
        return self.client.upload(f"/packages/{quoted}/versions", archive)
