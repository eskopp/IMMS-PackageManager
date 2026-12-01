import json
import re
import tarfile
from pathlib import Path, PurePosixPath

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import InvalidVersion, Version


NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9_.-]*[a-z0-9])?$")
MAX_NAME_LENGTH = 100
MAX_DESCRIPTION_LENGTH = 2000
MAX_MANIFEST_SIZE = 1024 * 1024
MAX_MEMBERS = 100_000
ROOT_FILES = frozenset({"manifest.json", "LICENSE", "README.md"})
PAYLOAD_DIR = "payload"


class ManifestError(ValueError):
    pass


def validate_name(value: object, what: str = "name") -> str:
    if not isinstance(value, str) or len(value) > MAX_NAME_LENGTH or not NAME_RE.fullmatch(value):
        raise ManifestError(
            f"Invalid {what}: use lowercase letters, digits, '_', '-' and '.', "
            "starting and ending with a letter or digit"
        )
    return value


def validate_version(value: object) -> str:
    if not isinstance(value, str):
        raise ManifestError("version must be a string")
    try:
        parsed = Version(value)
    except InvalidVersion as exc:
        raise ManifestError(f"version is not PEP 440 compatible: {value!r}") from exc
    if str(parsed) != value:
        raise ManifestError(
            f"version must use the canonical PEP 440 form {str(parsed)!r}, got {value!r}"
        )
    return value


def validate_manifest(raw: object) -> dict:
    if not isinstance(raw, dict):
        raise ManifestError("manifest.json must contain a JSON object")
    if raw.get("format_version") != 1 or isinstance(raw.get("format_version"), bool):
        raise ManifestError("Unsupported format_version, expected 1")
    name = validate_name(raw.get("name"))
    validate_version(raw.get("version"))
    description = raw.get("description", "")
    if not isinstance(description, str) or len(description) > MAX_DESCRIPTION_LENGTH:
        raise ManifestError("description must be a string of at most 2000 characters")
    dependencies = raw.get("dependencies")
    if not isinstance(dependencies, dict):
        raise ManifestError("dependencies must be an object")
    for dependency, specifier in dependencies.items():
        validate_name(dependency, "dependency name")
        if dependency == name:
            raise ManifestError("A package must not depend on itself")
        if not isinstance(specifier, str):
            raise ManifestError(f"Specifier for {dependency} must be a string")
        try:
            SpecifierSet(specifier)
        except InvalidSpecifier as exc:
            raise ManifestError(f"Invalid version specifier for {dependency}: {specifier!r}") from exc
    return raw


def member_parts(name: str) -> tuple[str, ...]:
    if not name or "\x00" in name or "\\" in name or name.startswith("/"):
        raise ManifestError(f"Illegal archive member name: {name!r}")
    parts = PurePosixPath(name).parts
    if ".." in parts:
        raise ManifestError(f"Path traversal in archive member: {name!r}")
    return parts


def inspect_archive(path: Path, max_member_size: int) -> dict:
    """Validate the archive structure and return the validated manifest.

    Nothing is extracted. Links, devices, unexpected root entries and
    oversized members are rejected.
    """
    manifest: dict | None = None
    seen: set[tuple[str, ...]] = set()
    try:
        with tarfile.open(path, "r:gz") as archive:
            for count, member in enumerate(archive, start=1):
                if count > MAX_MEMBERS:
                    raise ManifestError("Archive contains too many members")
                parts = member_parts(member.name)
                if not parts:
                    continue
                if not (member.isreg() or member.isdir()):
                    raise ManifestError(f"Links and special files are not allowed: {member.name!r}")
                if parts in seen:
                    raise ManifestError(f"Duplicate archive member: {member.name!r}")
                seen.add(parts)
                if member.isreg() and member.size > max_member_size:
                    raise ManifestError(f"Archive member too large: {member.name!r}")
                root = parts[0]
                if root in ROOT_FILES:
                    if len(parts) != 1 or not member.isreg():
                        raise ManifestError(f"{root} must be a regular file at the archive root")
                elif root == PAYLOAD_DIR:
                    if len(parts) == 1 and not member.isdir():
                        raise ManifestError("payload must be a directory")
                else:
                    raise ManifestError(f"Unexpected entry at archive root: {root!r}")
                if parts == ("manifest.json",):
                    if member.size > MAX_MANIFEST_SIZE:
                        raise ManifestError("manifest.json is too large")
                    handle = archive.extractfile(member)
                    if handle is None:
                        raise ManifestError("Cannot read manifest.json")
                    manifest = validate_manifest(json.loads(handle.read()))
    except (tarfile.TarError, EOFError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ManifestError(f"Invalid package archive: {exc}") from exc
    if manifest is None:
        raise ManifestError("Exactly one root manifest.json is required")
    return manifest
