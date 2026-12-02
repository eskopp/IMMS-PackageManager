import hashlib
import json
import os
import tarfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .errors import ArchiveError
from .manifest import validate_manifest


MAX_ARCHIVE_SIZE = 2 * 1024 * 1024 * 1024
MAX_MEMBER_SIZE = 512 * 1024 * 1024
MAX_TOTAL_SIZE = 8 * 1024 * 1024 * 1024
MAX_MEMBERS = 100_000
MAX_MANIFEST_SIZE = 1024 * 1024
ROOT_FILES = frozenset({"manifest.json", "LICENSE", "README.md"})
PAYLOAD_DIR = "payload"
CHUNK = 1024 * 1024
MIB = 1024 * 1024


def format_size(size: int) -> str:
    return f"{size / MIB:g} MiB" if size >= MIB else f"{size} bytes"


@dataclass(frozen=True)
class Limits:
    """Size limits applied to archives. The defaults are the module constants above,
    read when the object is created, so they can be changed by configuration."""
    max_archive_size: int
    max_member_size: int
    max_total_size: int
    max_members: int

    @classmethod
    def defaults(cls) -> "Limits":
        return cls(MAX_ARCHIVE_SIZE, MAX_MEMBER_SIZE, MAX_TOTAL_SIZE, MAX_MEMBERS)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def member_parts(name: str) -> tuple[str, ...]:
    if not name or "\x00" in name or "\\" in name or name.startswith("/"):
        raise ArchiveError(f"Illegal archive member name: {name!r}")
    parts = PurePosixPath(name).parts
    if ".." in parts:
        raise ArchiveError(f"Archive path traversal detected: {name!r}")
    return parts


def _scan(tar: tarfile.TarFile,
          limits: Limits) -> tuple[dict, list[tuple[tarfile.TarInfo, tuple[str, ...]]]]:
    manifest: dict | None = None
    accepted: list[tuple[tarfile.TarInfo, tuple[str, ...]]] = []
    seen: set[tuple[str, ...]] = set()
    total = 0
    for count, member in enumerate(tar, start=1):
        if count > limits.max_members:
            raise ArchiveError(f"Archive contains too many members (setting limits.max_members, "
                               f"currently {limits.max_members})")
        parts = member_parts(member.name)
        if not parts:
            continue
        if not (member.isreg() or member.isdir()):
            raise ArchiveError(f"Archive links and special files are not allowed: {member.name!r}")
        if parts in seen:
            raise ArchiveError(f"Duplicate archive member: {member.name!r}")
        seen.add(parts)
        if member.isreg():
            if member.size > limits.max_member_size:
                raise ArchiveError(f"Archive member exceeds size limit: {member.name!r} (setting "
                                   f"limits.max_file_mb, currently {format_size(limits.max_member_size)})")
            total += member.size
            if total > limits.max_total_size:
                raise ArchiveError("Archive contents exceed the total size limit (setting "
                                   f"limits.max_unpacked_mb, currently {format_size(limits.max_total_size)})")
        root = parts[0]
        if root in ROOT_FILES:
            if len(parts) != 1 or not member.isreg():
                raise ArchiveError(f"{root} must be a regular file at the archive root")
        elif root == PAYLOAD_DIR:
            if len(parts) == 1 and not member.isdir():
                raise ArchiveError("payload must be a directory")
        else:
            raise ArchiveError(f"Unexpected entry at archive root: {root!r}")
        if parts == ("manifest.json",):
            if member.size > MAX_MANIFEST_SIZE:
                raise ArchiveError("manifest.json is too large")
            handle = tar.extractfile(member)
            if handle is None:
                raise ArchiveError("Cannot read manifest.json")
            try:
                manifest = validate_manifest(json.loads(handle.read()))
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise ArchiveError(f"manifest.json is not valid JSON: {exc}") from exc
        accepted.append((member, parts))
    if manifest is None:
        raise ArchiveError("Archive must contain exactly one root manifest.json")
    return manifest, accepted


def read_manifest(archive: Path, limits: Limits | None = None) -> dict:
    """Validate an archive's structure without extracting it."""
    return validate_and_extract(archive, None, limits)


def validate_and_extract(archive: Path, destination: Path | None,
                         limits: Limits | None = None) -> dict:
    """Validate an archive completely, then extract it into an empty destination.

    Files are written with exclusive creation, so nothing existing can be
    overwritten, and the member list is checked before the first byte is
    written. Modes are normalised to 0644/0755.
    """
    limits = limits or Limits.defaults()
    if archive.stat().st_size > limits.max_archive_size:
        raise ArchiveError("Archive exceeds size limit (setting limits.max_archive_mb, "
                           f"currently {format_size(limits.max_archive_size)})")
    try:
        with tarfile.open(archive, "r:gz") as tar:
            manifest, accepted = _scan(tar, limits)
        if destination is None:
            return manifest
        destination.mkdir(parents=True, exist_ok=True)
        if any(destination.iterdir()):
            raise ArchiveError("Extraction target must be empty")
        root = destination.resolve()
        with tarfile.open(archive, "r:gz") as tar:
            wanted = {member.name: parts for member, parts in accepted}
            for member in tar:
                parts = wanted.get(member.name)
                if parts is None:
                    continue
                target = root.joinpath(*parts)
                if root not in target.resolve().parents and target.resolve() != root:
                    raise ArchiveError(f"Archive member escapes target: {member.name!r}")
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                source = tar.extractfile(member)
                if source is None:
                    raise ArchiveError(f"Cannot read archive member: {member.name!r}")
                with source, target.open("xb") as output:
                    for chunk in iter(lambda: source.read(CHUNK), b""):
                        output.write(chunk)
                os.chmod(target, 0o755 if member.mode & 0o111 else 0o644)
    except (tarfile.TarError, EOFError, OSError) as exc:
        raise ArchiveError(f"Invalid package archive: {exc}") from exc
    return manifest
