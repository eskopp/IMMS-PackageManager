"""Dependency resolution (see docs/dependency-resolution.md for the policy)."""
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import SpecifierSet
from packaging.version import InvalidVersion, Version

from .errors import ResolutionError
from .manifest import NAME_RE


@dataclass(frozen=True)
class ResolutionItem:
    name: str
    version: str
    dependencies: dict[str, str]
    resolved: dict[str, str] = field(default_factory=dict)
    sha256: str = ""
    size: int = 0


@dataclass(frozen=True)
class ResolutionPlan:
    items: tuple[ResolutionItem, ...]
    roots: dict[str, str] = field(default_factory=dict)


CandidateSource = Callable[[str], list[dict]]


def parse_requirement(text: str) -> Requirement:
    try:
        requirement = Requirement(text)
    except InvalidRequirement as exc:
        raise ResolutionError(f"Invalid requirement {text!r}: {exc}") from exc
    if requirement.extras or requirement.marker is not None or requirement.url:
        raise ResolutionError(f"Unsupported requirement syntax: {text!r}")
    if not NAME_RE.fullmatch(requirement.name):
        raise ResolutionError(f"Invalid package name in requirement: {text!r}")
    return requirement


def allows(spec: SpecifierSet, version: Version) -> bool:
    """Whether a candidate satisfies a specifier under RION's prerelease rule.

    Pre-releases are only eligible when some clause of the specifier names a
    pre-release itself (for example ">=2.0.0rc1"). This does not depend on
    the prerelease defaults of the installed packaging release.
    """
    if not spec.contains(version, prereleases=True):
        return False
    if not version.is_prerelease:
        return True
    for clause in spec:
        try:
            if Version(clause.version).is_prerelease:
                return True
        except InvalidVersion:
            continue
    return False


class Resolver:
    """Resolves requirements into an installation plan before anything is downloaded.

    Every requested package gets its own dependency closure with exactly one
    version per package name. Closures of different requested packages are
    independent, so they may select different versions of the same library.
    """

    def __init__(self, source: Mapping[str, list[dict]] | CandidateSource) -> None:
        if isinstance(source, Mapping):
            mapping = source
            self._source: CandidateSource = lambda name: list(mapping.get(name, []))
        else:
            self._source = source
        self._cache: dict[str, list[tuple[Version, dict]]] = {}

    def _candidates(self, name: str) -> list[tuple[Version, dict]]:
        if name not in self._cache:
            parsed: list[tuple[Version, dict]] = []
            for item in self._source(name):
                try:
                    parsed.append((Version(str(item["version"])), item))
                except InvalidVersion:
                    continue
            self._cache[name] = parsed
        return self._cache[name]

    def resolve(self, requirements: Sequence[str]) -> ResolutionPlan:
        requested: dict[str, SpecifierSet] = {}
        for text in requirements:
            requirement = parse_requirement(text)
            requested[requirement.name] = (
                requested.get(requirement.name, SpecifierSet()) & requirement.specifier)
        merged: dict[tuple[str, str], ResolutionItem] = {}
        roots: dict[str, str] = {}
        for name in sorted(requested):
            try:
                closure = self._resolve_closure(name, requested[name])
            except RecursionError as exc:
                raise ResolutionError(f"Dependency chain of {name} is too deep") from exc
            roots[name] = next(item.version for item in closure if item.name == name)
            for item in closure:
                key = (item.name, item.version)
                known = merged.get(key)
                if known is None:
                    merged[key] = item
                elif known.resolved != item.resolved:
                    raise ResolutionError(
                        f"{item.name} {item.version} would need different dependency versions "
                        f"in two requested packages ({known.resolved} vs {item.resolved}); "
                        "install them in separate steps or relax the requirements")
        return ResolutionPlan(tuple(merged.values()), roots)

    def _resolve_closure(self, root: str, root_spec: SpecifierSet) -> list[ResolutionItem]:
        selected: dict[str, tuple[Version, dict]] = {}
        order: list[str] = []

        def visit(name: str, spec: SpecifierSet, required_by: str) -> None:
            if name in selected:
                chosen = selected[name][0]
                if not spec.contains(chosen, prereleases=True):
                    raise ResolutionError(
                        f"Conflicting requirements for {name}: {required_by} needs {spec or 'any'} "
                        f"but {chosen} is already selected for this closure of {root}")
                return
            compatible = [pair for pair in self._candidates(name) if allows(spec, pair[0])]
            if not compatible:
                raise ResolutionError(
                    f"No version of {name} satisfies {spec or 'any'} (required by {required_by})")
            version, record = max(compatible, key=lambda pair: pair[0])
            selected[name] = (version, record)
            for dependency, specifier in sorted(dict(record.get("dependencies", {})).items()):
                visit(dependency, SpecifierSet(specifier), f"{name} {version}")
            order.append(name)

        visit(root, root_spec, "the command line")
        closure: list[ResolutionItem] = []
        for name in order:
            version, record = selected[name]
            dependencies = {key: str(value)
                            for key, value in sorted(dict(record.get("dependencies", {})).items())}
            closure.append(ResolutionItem(
                name=name, version=str(version), dependencies=dependencies,
                resolved={dep: str(selected[dep][0]) for dep in dependencies},
                sha256=str(record.get("sha256", "")), size=int(record.get("size", 0))))
        return closure
