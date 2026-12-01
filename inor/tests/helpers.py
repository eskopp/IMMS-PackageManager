import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from inor import admin
from inor.app import create_app
from inor.config import Settings
from inor.database import Database

PASSWORD = "correct-horse-battery"


def make_archive(name: str = "demo", version: str = "1.0.0", dependencies: dict | None = None,
                 extra: list[tuple[tarfile.TarInfo, bytes | None]] | None = None,
                 manifest: dict | None = None) -> bytes:
    data = manifest if manifest is not None else {
        "format_version": 1, "name": name, "version": version,
        "description": "Test package", "dependencies": dependencies or {},
    }
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        raw = json.dumps(data).encode()
        info = tarfile.TarInfo("manifest.json")
        info.size = len(raw)
        tar.addfile(info, io.BytesIO(raw))
        payload = b"payload"
        info = tarfile.TarInfo("payload/file.txt")
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))
        for info, content in extra or []:
            tar.addfile(info, io.BytesIO(content) if content is not None else None)
    return buffer.getvalue()


class ServerCase(unittest.TestCase):
    token_hours = 24

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.settings = Settings(root / "inor.db", root / "archives", self.token_hours)
        self.app = create_app(self.settings)
        self.client = TestClient(self.app)
        self.database = Database(self.settings.database_path)
        with self.database.connect() as connection:
            admin.create_user(connection, "admin", PASSWORD, "admin", None)
        self.admin_token = self.login("admin")

    def login(self, username: str, password: str = PASSWORD) -> str:
        response = self.client.post("/api/v1/auth/login",
                                    json={"username": username, "password": password})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["access_token"]

    @staticmethod
    def auth(token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def create_user(self, username: str, role: str) -> str:
        response = self.client.post("/api/v1/admin/users", headers=self.auth(self.admin_token),
                                    json={"username": username, "password": PASSWORD, "role": role})
        self.assertEqual(response.status_code, 201, response.text)
        return self.login(username)

    def upload(self, token: str, name: str, archive: bytes, filename: str | None = None):
        return self.client.post(
            f"/api/v1/packages/{name}/versions", headers=self.auth(token),
            files={"file": (filename or f"{name}.tar.gz", archive, "application/gzip")})

    def create_package(self, token: str, name: str) -> None:
        response = self.client.post("/api/v1/packages", headers=self.auth(token),
                                    json={"name": name, "description": "d"})
        self.assertEqual(response.status_code, 201, response.text)

    def grant(self, username: str, package: str, permission: str) -> None:
        response = self.client.post("/api/v1/admin/permissions", headers=self.auth(self.admin_token),
                                    json={"username": username, "package": package,
                                          "permission": permission})
        self.assertEqual(response.status_code, 201, response.text)
