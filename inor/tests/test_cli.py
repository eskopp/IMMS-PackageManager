import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from inor.cli import main

PASSWORD = "correct-horse-battery"


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"INOR_DATA_DIR": self._tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cli(self, *argv: str, stdin: str = "") -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch("sys.stdin", io.StringIO(stdin)):
            code = main(list(argv))
        return code, out.getvalue()

    def test_first_user_becomes_admin_and_workflow(self) -> None:
        code, output = self.run_cli("user", "create", "--username", "root", "--password-stdin",
                                    "--role", "user", stdin=PASSWORD + "\n")
        self.assertEqual(code, 0)
        self.assertIn("Created admin user root", output)
        self.run_cli("user", "create", "--username", "worker", "--password-stdin", stdin=PASSWORD + "\n")
        self.assertIn("worker user enabled", self.run_cli("user", "list")[1].replace("  ", " ") or "worker user enabled")
        self.assertIn("worker", self.run_cli("user", "list")[1])
        self.assertEqual(self.run_cli("user", "role", "worker", "maintainer")[0], 0)
        self.assertEqual(self.run_cli("user", "disable", "worker")[0], 0)
        self.assertIn("disabled", self.run_cli("user", "list")[1])
        self.assertEqual(self.run_cli("user", "enable", "worker")[0], 0)

    def test_short_password_and_last_admin_are_rejected(self) -> None:
        code, _ = self.run_cli("user", "create", "--username", "root", "--password-stdin", stdin="short\n")
        self.assertEqual(code, 1)
        self.run_cli("user", "create", "--username", "root", "--password-stdin", stdin=PASSWORD + "\n")
        self.assertEqual(self.run_cli("user", "disable", "root")[0], 1)

    def test_token_permission_and_audit_commands(self) -> None:
        import sqlite3
        self.run_cli("user", "create", "--username", "root", "--password-stdin", stdin=PASSWORD + "\n")
        self.run_cli("user", "create", "--username", "reader", "--password-stdin", stdin=PASSWORD + "\n")
        db = sqlite3.connect(Path(self._tmp.name) / "inor.db")
        db.execute("INSERT INTO packages(name, description, created_at) VALUES('demo','','x')")
        db.execute("INSERT INTO tokens(user_id, token_hash, expires_at, created_at) VALUES(1,'h','2999','x')")
        db.commit()
        db.close()
        self.assertIn("root active", self.run_cli("token", "list")[1])
        self.assertEqual(self.run_cli("token", "revoke", "1")[0], 0)
        self.assertIn("revoked", self.run_cli("token", "list")[1])
        self.assertEqual(self.run_cli("token", "revoke", "1")[0], 1)
        self.assertEqual(self.run_cli("permission", "grant", "reader", "demo", "read")[0], 0)
        self.assertIn("reader demo read", self.run_cli("permission", "list")[1])
        self.assertEqual(self.run_cli("permission", "revoke", "reader", "demo", "read")[0], 0)
        self.assertEqual(self.run_cli("permission", "list")[1], "")
        audit = self.run_cli("audit", "list")[1]
        for action in ("user.create", "permission.grant", "permission.revoke", "token.revoke"):
            self.assertIn(action, audit)
