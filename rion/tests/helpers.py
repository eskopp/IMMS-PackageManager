import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "examples"))
import build_packages  # noqa: E402

from rion.database import LocalDatabase  # noqa: E402
from rion.errors import ApiError  # noqa: E402
from rion.installer import PackageManager  # noqa: E402


class FakeClient:
    """Serves the demo packages from memory, like INOR would."""

    def __init__(self, archives: dict[str, dict[str, bytes]] | None = None) -> None:
        if archives is None:
            archives = {name: {version: build_packages.build_one(name, version)
                               for version in versions}
                        for name, versions in build_packages.PACKAGES.items()}
        self.archives = archives
        self.corrupt: set[tuple[str, str]] = set()
        self.truncate: set[tuple[str, str]] = set()
        self.downloads: list[str] = []

    @staticmethod
    def quote(value: str) -> str:
        return value

    def _record(self, name: str, version: str) -> dict:
        data = self.archives[name][version]
        _, dependencies, _ = build_packages.PACKAGES[name][version]
        return {"version": version, "dependencies": dict(dependencies), "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest()}

    def request(self, method: str, path: str, body=None):
        parts = path.strip("/").split("/")
        if parts[0] != "packages" or len(parts) < 2 or parts[1] not in self.archives:
            raise ApiError(404, "not_found", "Package not found")
        name = parts[1]
        if len(parts) == 3 and parts[2] == "versions":
            return [self._record(name, version) for version in self.archives[name]]
        if len(parts) == 3:
            record = self._record(name, parts[2])
            record["name"] = name
            return record
        return {"name": name}

    def download(self, path: str, destination: Path, max_bytes: int, expected_size=None) -> str:
        _, name, version, _ = path.strip("/").split("/")
        self.downloads.append(f"{name}-{version}")
        data = self.archives[name][version]
        if (name, version) in self.corrupt:
            data = data[:-1] + bytes([data[-1] ^ 0xFF])
        if (name, version) in self.truncate:
            raise ApiError(0, "download_incomplete", "Expected more bytes")
        destination.write_bytes(data)
        return hashlib.sha256(data).hexdigest()


class ManagerCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.client = FakeClient()
        self.database = LocalDatabase(self.root / "rion.db")
        self.manager = PackageManager(self.client, self.database, self.root / "packages")

    def dirs(self) -> list[str]:
        base = self.root / "packages"
        return sorted(path.name for path in base.iterdir()) if base.exists() else []
