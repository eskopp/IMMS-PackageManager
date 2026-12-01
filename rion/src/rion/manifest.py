import re

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import InvalidVersion, Version

from .errors import ArchiveError


NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9_.-]*[a-z0-9])?$")
MAX_NAME_LENGTH = 100


def validate_name(value: object, what: str = "name") -> str:
    if not isinstance(value, str) or len(value) > MAX_NAME_LENGTH or not NAME_RE.fullmatch(value):
        raise ArchiveError(f"Invalid {what}: {value!r}")
    return value


def validate_manifest(raw: object) -> dict:
    if not isinstance(raw, dict):
        raise ArchiveError("manifest.json must contain a JSON object")
    if raw.get("format_version") != 1 or isinstance(raw.get("format_version"), bool):
        raise ArchiveError("Unsupported package format")
    name = validate_name(raw.get("name"))
    version = raw.get("version")
    if not isinstance(version, str):
        raise ArchiveError("version must be a string")
    try:
        Version(version)
    except InvalidVersion as exc:
        raise ArchiveError(f"version is not PEP 440 compatible: {version!r}") from exc
    dependencies = raw.get("dependencies")
    if not isinstance(dependencies, dict):
        raise ArchiveError("dependencies must be an object")
    for dependency, specifier in dependencies.items():
        validate_name(dependency, "dependency name")
        if dependency == name:
            raise ArchiveError("A package must not depend on itself")
        if not isinstance(specifier, str):
            raise ArchiveError(f"Specifier for {dependency} must be a string")
        try:
            SpecifierSet(specifier)
        except InvalidSpecifier as exc:
            raise ArchiveError(f"Invalid version specifier for {dependency}: {specifier!r}") from exc
    return raw
