import hashlib
import io
import tarfile

from helpers import ServerCase, make_archive


class PackageApiTests(ServerCase):
    def setUp(self) -> None:
        super().setUp()
        self.maintainer = self.create_user("maint", "maintainer")
        self.user = self.create_user("user1", "user")

    def publish(self, name: str = "demo", version: str = "1.0.0", dependencies: dict | None = None):
        if self.client.get(f"/api/v1/packages/{name}", headers=self.auth(self.maintainer)).status_code == 404:
            self.create_package(self.maintainer, name)
        return self.upload(self.maintainer, name, make_archive(name, version, dependencies))

    def test_publish_and_download_with_checksum(self) -> None:
        archive = make_archive("demo", "1.0.0")
        self.create_package(self.maintainer, "demo")
        response = self.upload(self.maintainer, "demo", archive)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["sha256"], hashlib.sha256(archive).hexdigest())
        self.grant("user1", "demo", "read")
        download = self.client.get("/api/v1/packages/demo/1.0.0/download", headers=self.auth(self.user))
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download.content, archive)
        self.assertEqual(download.headers["x-content-sha256"], hashlib.sha256(archive).hexdigest())

    def test_version_metadata_includes_dependencies(self) -> None:
        self.publish("lib", "1.0.0")
        self.publish("app", "2.0.0", {"lib": ">=1,<2"})
        detail = self.client.get("/api/v1/packages/app/2.0.0", headers=self.auth(self.maintainer)).json()
        self.assertEqual(detail["dependencies"], {"lib": ">=1,<2"})
        self.assertEqual(detail["manifest"]["name"], "app")
        versions = self.client.get("/api/v1/packages/app/versions", headers=self.auth(self.maintainer)).json()
        self.assertEqual(versions[0]["dependencies"], {"lib": ">=1,<2"})
        info = self.client.get("/api/v1/packages/app", headers=self.auth(self.maintainer)).json()
        self.assertEqual(info["latest_version"], "2.0.0")

    def test_versions_sorted_by_pep440_not_creation(self) -> None:
        for version in ("1.10.0", "1.2.0", "1.9.0"):
            self.publish("sorted", version)
        versions = self.client.get("/api/v1/packages/sorted/versions", headers=self.auth(self.maintainer)).json()
        self.assertEqual([item["version"] for item in versions], ["1.10.0", "1.9.0", "1.2.0"])

    def test_published_versions_are_immutable(self) -> None:
        self.assertEqual(self.publish("demo", "1.0.0").status_code, 201)
        again = self.publish("demo", "1.0.0")
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.json()["detail"]["code"], "version_exists")
        equivalent = self.upload(self.maintainer, "demo", make_archive("demo", "1.0"))
        self.assertEqual(equivalent.status_code, 409)

    def test_withdrawn_version_is_hidden_and_not_downloadable_but_not_reusable(self) -> None:
        self.publish("demo", "1.0.0")
        response = self.client.delete("/api/v1/packages/demo/1.0.0", headers=self.auth(self.maintainer))
        self.assertEqual(response.status_code, 200)
        headers = self.auth(self.maintainer)
        self.assertEqual(self.client.get("/api/v1/packages/demo/1.0.0/download", headers=headers).status_code, 404)
        self.assertEqual(self.client.get("/api/v1/packages/demo/versions", headers=headers).json(), [])
        self.assertEqual(self.publish("demo", "1.0.0").status_code, 409)
        with self.database.connect() as connection:
            row = connection.execute("SELECT withdrawn, withdrawn_at FROM versions").fetchone()
        self.assertEqual(row["withdrawn"], 1)
        self.assertIsNotNone(row["withdrawn_at"])

    def test_roles_gate_publishing(self) -> None:
        self.create_package(self.maintainer, "demo")
        denied = self.client.post("/api/v1/packages", headers=self.auth(self.user),
                                  json={"name": "other", "description": ""})
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.upload(self.user, "demo", make_archive("demo")).status_code, 403)

    def test_maintainer_needs_publish_permission_on_each_package(self) -> None:
        self.create_package(self.maintainer, "mine")
        other = self.create_user("maint2", "maintainer")
        self.assertEqual(self.upload(other, "mine", make_archive("mine")).status_code, 404)
        self.grant("maint2", "mine", "read")
        self.assertEqual(self.upload(other, "mine", make_archive("mine")).status_code, 403)
        self.grant("maint2", "mine", "publish")
        self.assertEqual(self.upload(other, "mine", make_archive("mine")).status_code, 201)
        self.assertEqual(self.client.delete("/api/v1/packages/mine/1.0.0",
                                            headers=self.auth(self.maintainer)).status_code, 200)

    def test_read_access_requires_package_permission(self) -> None:
        self.publish("secret", "1.0.0")
        headers = self.auth(self.user)
        self.assertEqual(self.client.get("/api/v1/packages", headers=headers).json(), [])
        for path in ("/api/v1/packages/secret", "/api/v1/packages/secret/versions",
                     "/api/v1/packages/secret/1.0.0", "/api/v1/packages/secret/1.0.0/download"):
            self.assertEqual(self.client.get(path, headers=headers).status_code, 404, path)
        self.grant("user1", "secret", "read")
        names = [item["name"] for item in self.client.get("/api/v1/packages", headers=headers).json()]
        self.assertEqual(names, ["secret"])
        self.assertEqual(self.client.get("/api/v1/packages/secret/1.0.0/download", headers=headers).status_code, 200)
        revoke = self.client.delete("/api/v1/admin/permissions", headers=self.auth(self.admin_token),
                                    params={"username": "user1", "package": "secret", "permission": "read"})
        self.assertEqual(revoke.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/packages/secret/1.0.0/download", headers=headers).status_code, 404)

    def test_permission_listing(self) -> None:
        self.publish("demo", "1.0.0")
        self.grant("user1", "demo", "read")
        rows = self.client.get("/api/v1/admin/permissions", headers=self.auth(self.admin_token),
                               params={"username": "user1"}).json()
        self.assertEqual(rows, [{"username": "user1", "package": "demo", "permission": "read"}])

    def test_search_filters_and_escapes_wildcards(self) -> None:
        for name in ("alpha-lib", "beta_lib"):
            self.publish(name, "1.0.0")
        headers = self.auth(self.admin_token)
        self.assertEqual([p["name"] for p in self.client.get("/api/v1/packages", headers=headers, params={"query": "alpha"}).json()], ["alpha-lib"])
        self.assertEqual(self.client.get("/api/v1/packages", headers=headers, params={"query": "%"}).json(), [])
        self.assertEqual([p["name"] for p in self.client.get("/api/v1/packages", headers=headers, params={"query": "b_ta"}).json()], [])

    def test_invalid_archives_are_rejected(self) -> None:
        self.create_package(self.maintainer, "demo")

        def entry(name: str, kind: bytes = tarfile.REGTYPE, link: str = "") -> tarfile.TarInfo:
            info = tarfile.TarInfo(name)
            info.type = kind
            info.linkname = link
            return info

        cases = {
            "traversal": make_archive(extra=[(entry("payload/../../evil"), b"")]),
            "absolute": make_archive(extra=[(entry("/etc/passwd"), b"")]),
            "symlink": make_archive(extra=[(entry("payload/link", tarfile.SYMTYPE, "/etc/passwd"), None)]),
            "hardlink": make_archive(extra=[(entry("payload/hard", tarfile.LNKTYPE, "manifest.json"), None)]),
            "fifo": make_archive(extra=[(entry("payload/fifo", tarfile.FIFOTYPE), None)]),
            "root-entry": make_archive(extra=[(entry("unexpected.txt"), b"")]),
            "bad-version": make_archive(version="not a version"),
            "noncanonical": make_archive(version="01.0"),
            "bad-specifier": make_archive(dependencies={"lib": "approximately 2"}),
            "bad-dependency-name": make_archive(dependencies={"Bad Name": ">=1"}),
            "self-dependency": make_archive(dependencies={"demo": ">=1"}),
            "bad-format": make_archive(manifest={"format_version": 2, "name": "demo", "version": "1.0.0", "dependencies": {}}),
            "garbage": b"this is not a tarball",
        }
        for label, archive in cases.items():
            response = self.upload(self.maintainer, "demo", archive)
            self.assertEqual(response.status_code, 400, f"{label}: {response.text}")
            self.assertEqual(response.json()["detail"]["code"], "invalid_archive", label)
        self.assertEqual(list(self.settings.archive_dir.iterdir()), [])

    def test_missing_manifest_and_wrong_name_and_filename(self) -> None:
        self.create_package(self.maintainer, "demo")
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
            info = tarfile.TarInfo("README.md")
            tar.addfile(info, io.BytesIO(b""))
        self.assertEqual(self.upload(self.maintainer, "demo", buffer.getvalue()).status_code, 400)
        mismatch = self.upload(self.maintainer, "demo", make_archive("other"))
        self.assertEqual(mismatch.json()["detail"]["code"], "name_mismatch")
        wrong = self.upload(self.maintainer, "demo", make_archive("demo"), filename="demo.zip")
        self.assertEqual(wrong.status_code, 400)

    def test_upload_size_limit(self) -> None:
        from dataclasses import replace
        from fastapi.testclient import TestClient
        from inor.app import create_app
        small = replace(self.settings, max_archive_bytes=200)
        client = TestClient(create_app(small))
        token = client.post("/api/v1/auth/login", json={"username": "admin", "password": "correct-horse-battery"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        client.post("/api/v1/packages", headers=headers, json={"name": "demo", "description": ""})
        response = client.post("/api/v1/packages/demo/versions", headers=headers,
                               files={"file": ("demo.tar.gz", make_archive("demo", extra=[(tarfile.TarInfo("payload/big"), None)]) + b"x" * 5000)})
        self.assertEqual(response.status_code, 413)

    def test_invalid_package_name_rejected(self) -> None:
        for name in ("Upper", "-lead", "with space", "x" * 101):
            response = self.client.post("/api/v1/packages", headers=self.auth(self.maintainer),
                                        json={"name": name, "description": ""})
            self.assertEqual(response.status_code, 400, name)

    def test_duplicate_package_conflicts(self) -> None:
        self.create_package(self.maintainer, "demo")
        response = self.client.post("/api/v1/packages", headers=self.auth(self.maintainer),
                                    json={"name": "demo", "description": ""})
        self.assertEqual(response.status_code, 409)

    def test_publishing_is_audited(self) -> None:
        self.publish("demo", "1.0.0")
        entries = self.client.get("/api/v1/admin/audit", headers=self.auth(self.admin_token)).json()
        self.assertIn("version.publish", {entry["action"] for entry in entries})


class OperationalTests(ServerCase):
    def test_health_is_public_and_https_policy_applies(self) -> None:
        from dataclasses import replace
        from fastapi.testclient import TestClient
        from inor.app import create_app
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        strict = TestClient(create_app(replace(self.settings, require_https=True)))
        self.assertEqual(strict.get("/health").status_code, 200)
        response = strict.get("/api/v1/auth/me")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["detail"]["code"], "https_required")
        proxied = strict.get("/api/v1/auth/me", headers={"X-Forwarded-Proto": "https"})
        self.assertEqual(proxied.status_code, 401)

    def test_openapi_is_published(self) -> None:
        schema = self.client.get("/openapi.json").json()
        self.assertIn("/api/v1/packages/{name}/{version}", schema["paths"])
