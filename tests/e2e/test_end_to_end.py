"""End-to-end test: real INOR server process, real inor/rion command lines.

Run from the repository root with both packages installed:
    python -m pytest tests/e2e
"""
import configparser
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "examples"))
import build_packages  # noqa: E402

PASSWORD = "correct-horse-battery"
ALL_PACKAGES = [name for name in build_packages.ORDER]


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.base = Path(cls._tmp.name)
        cls.port = free_port()
        cls.url = f"http://127.0.0.1:{cls.port}"
        cls.inor_env = {**os.environ, "INOR_DATA_DIR": str(cls.base / "inor-data")}
        cls.dist = cls.base / "dist"
        build_packages.build_all(cls.dist)
        cls.server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "inor.app:create_app", "--factory",
             "--host", "127.0.0.1", "--port", str(cls.port), "--log-level", "warning"],
            env=cls.inor_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                urllib.request.urlopen(cls.url + "/health", timeout=1).read()
                return
            except OSError:
                if cls.server.poll() is not None:
                    raise RuntimeError(cls.server.stdout.read().decode())
                time.sleep(0.2)
        raise RuntimeError("INOR did not start")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.terminate()
        try:
            cls.server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            cls.server.kill()
        if cls.server.stdout:
            cls.server.stdout.close()
        cls._tmp.cleanup()

    def inor(self, *args: str, stdin: str = "", ok: bool = True) -> str:
        result = subprocess.run([sys.executable, "-m", "inor", *args], input=stdin, text=True,
                                capture_output=True, env=self.inor_env, timeout=60)
        if ok:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def rion(self, home: str, *args: str, stdin: str = "", ok: bool = True) -> str:
        env = {**os.environ, "RION_HOME": str(self.base / home)}
        env.pop("RION_CONFIG", None)
        result = subprocess.run([sys.executable, "-m", "rion", *args], input=stdin, text=True,
                                capture_output=True, env=env, timeout=120)
        if ok:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def token_of(self, home: str) -> str | None:
        parser = configparser.ConfigParser(interpolation=None)
        path = self.base / home / "credentials.ini"
        if not path.exists():
            return None
        parser.read(path)
        return parser.get("credentials", "token", fallback=None)

    def login(self, home: str, username: str) -> None:
        self.rion(home, "config", "set", "server.url", self.url)
        self.rion(home, "login", "--username", username, "--password-stdin", stdin=PASSWORD + "\n")

    def test_full_workflow(self) -> None:
        # 1 and 2: server is up, first administrator is created interactively-style
        self.assertEqual(json.load(urllib.request.urlopen(self.url + "/health")), {"status": "ok"})
        self.assertIn("Created admin user admin", self.inor(
            "user", "create", "--username", "admin", "--password-stdin", stdin=PASSWORD + "\n"))

        # 3: maintainer and user
        self.inor("user", "create", "--username", "maint", "--role", "maintainer",
                  "--password-stdin", stdin=PASSWORD + "\n")
        self.inor("user", "create", "--username", "reader", "--role", "user",
                  "--password-stdin", stdin=PASSWORD + "\n")

        # 5: the maintainer publishes all demo packages (4: gets publish permission by creating them)
        self.login("maint", "maint")
        for name in ALL_PACKAGES:
            for version in sorted(build_packages.PACKAGES[name]):
                out = self.rion("maint", "publish", str(self.dist / f"{name}-{version}.tar.gz"))
                self.assertIn(f"Published {name} {version}", out)
        again = self.rion("maint", "publish", str(self.dist / "demo-pdk-1.0.0.tar.gz"), ok=False)
        self.assertIn("immutable", again)

        # 4: the reader gets read access to everything except demo-conflict
        self.login("reader", "reader")
        self.assertEqual(self.rion("reader", "search").strip(), "")
        for name in ALL_PACKAGES:
            if name != "demo-conflict":
                self.inor("permission", "grant", "reader", name, "read")
        found = self.rion("reader", "search", "demo")
        self.assertIn("demo-pdk", found)
        self.assertNotIn("demo-conflict", found)
        info = self.rion("reader", "info", "demo-pdk")
        self.assertIn("1.0.0  depends on: demo-stdcells>=1.0.0,<2.0.0", info)
        self.assertIn("2.0.0  depends on: demo-stdcells>=2.0.0,<3.0.0", info)
        self.assertEqual(self.rion("reader", "whoami").strip(), "reader (user)")

        # 7 and 8: install two packages with parallel library versions, verify
        out = self.rion("reader", "install", "--write-lock", str(self.base / "rion.lock"),
                        "demo-simmodels", "demo-flow-config")
        for line in ("demo-stdcells 1.1.0", "demo-stdcells 2.0.0", "demo-pdk 1.0.0", "demo-pdk 2.0.0"):
            self.assertIn(f"Installed {line}", out)
        packages = self.base / "reader" / "packages"
        self.assertEqual(sorted(p.name for p in packages.iterdir()),
                         ["demo-flow-config-1.0.0", "demo-pdk-1.0.0", "demo-pdk-2.0.0",
                          "demo-simmodels-1.0.0", "demo-stdcells-1.1.0", "demo-stdcells-2.0.0"])
        self.assertIn("min_width metal1 0.09", (packages / "demo-pdk-2.0.0/payload/rules.drc.txt").read_text())
        self.assertIn("All installed packages are consistent", self.rion("reader", "check"))
        frozen = self.rion("reader", "freeze").split()
        self.assertEqual(frozen, sorted(frozen))
        self.assertIn("demo-pdk==1.0.0", frozen)
        self.assertIn("demo-pdk==2.0.0", frozen)

        # reproducible: a fresh home installs exactly the same set from the lockfile
        self.login("reader2", "reader")
        self.rion("reader2", "install", "--from-lock", str(self.base / "rion.lock"))
        self.assertEqual(self.rion("reader2", "freeze"), self.rion("reader", "freeze"))

        # conflicts and missing rights fail before anything is installed
        failed = self.rion("reader", "install", "demo-conflict", ok=False)
        self.assertIn("does not exist or you may not read it", failed)
        self.rion("reader", "install", "demo-cycle-a")
        self.assertIn("demo-cycle-b==1.0.0", self.rion("reader", "freeze"))

        # removal protects dependants
        self.assertIn("is required by", self.rion("reader", "remove", "demo-pdk", "1.0.0", ok=False))
        self.rion("reader", "remove", "demo-simmodels")
        self.rion("reader", "remove", "demo-pdk", "1.0.0")
        self.assertIn("All installed packages are consistent", self.rion("reader", "check"))

        # 9 and 10: disabling the user kills the existing token at once
        token = self.token_of("reader")
        self.assertTrue(token)
        request = urllib.request.Request(self.url + "/api/v1/packages/demo-pdk/2.0.0/download",
                                         headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(urllib.request.urlopen(request).status, 200)
        self.inor("user", "disable", "reader")
        with self.assertRaises(urllib.error.HTTPError) as denied:
            urllib.request.urlopen(request)
        self.assertEqual(denied.exception.code, 401)
        self.assertIn("revoked", self.rion("reader", "whoami", ok=False))
        self.rion("reader", "logout")
        self.assertIsNone(self.token_of("reader"))
        self.assertNotIn(token, (self.base / "reader" / "config.ini").read_text())
        self.rion("reader3", "config", "set", "server.url", self.url)
        self.assertIn("disabled", self.rion("reader3", "login", "--username", "reader",
                                            "--password-stdin", stdin=PASSWORD + "\n", ok=False))

        audit = self.inor("audit", "list")
        for action in ("user.create", "permission.grant", "version.publish", "user.update"):
            self.assertIn(action, audit)
        self.assertNotIn(PASSWORD, audit)


if __name__ == "__main__":
    unittest.main()
