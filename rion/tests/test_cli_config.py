import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rion.cli import main
from rion.config import load_settings, read_token, write_token


class ConfigCommandTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = Path(self._tmp.name) / "home"
        patcher = mock.patch.dict(os.environ, {"RION_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("RION_CONFIG", None)
        self.file = self.home / "config.ini"

    def run_cli(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main(list(argv))
            except SystemExit as exit_:
                code = int(exit_.code or 0)
        return code, out.getvalue(), err.getvalue()

    def test_path_shows_both_files(self) -> None:
        code, out, _ = self.run_cli("config", "path")
        self.assertEqual(code, 0)
        self.assertIn(str(self.file), out)
        self.assertIn(str(self.home / "credentials.ini"), out)
        self.assertIn("does not exist yet", out)

    def test_init_set_get_show_roundtrip(self) -> None:
        self.assertEqual(self.run_cli("config", "init")[0], 0)
        self.assertTrue(self.file.exists())
        code, _, err = self.run_cli("config", "init")
        self.assertEqual(code, 1)
        self.assertIn("--force", err)
        self.assertEqual(self.run_cli("config", "init", "--force")[0], 0)

        self.assertEqual(self.run_cli("config", "set", "server.url", "https://packages.example.org")[0], 0)
        self.assertEqual(self.run_cli("config", "set", "server.timeout", "12")[0], 0)
        self.assertEqual(self.run_cli("config", "get", "server.timeout")[1].strip(), "12")
        self.assertEqual(self.run_cli("config", "get", "server.url")[1].strip(),
                         "https://packages.example.org")

        code, out, _ = self.run_cli("config", "show")
        self.assertEqual(code, 0)
        self.assertIn("server.url", out)
        self.assertRegex(out, r"server\.timeout\s+= 12\s+\[file\]")
        self.assertRegex(out, r"limits\.max_members\s+= 100000\s+\[default\]")
        self.assertRegex(out, r"paths\.data_dir\s+=\s+\S+\s+\[env\]")
        self.assertIn("no token stored", out)

    def test_show_never_prints_the_token(self) -> None:
        self.run_cli("config", "init")
        write_token(self.home / "credentials.ini", "super-secret-token")
        code, out, err = self.run_cli("config", "show")
        self.assertEqual(code, 0)
        self.assertNotIn("super-secret-token", out + err)
        self.assertIn("a token is stored", out)

    def test_bad_values_and_names_are_rejected_and_change_nothing(self) -> None:
        self.run_cli("config", "init")
        before = self.file.read_text()
        for args in (("set", "server.timeout", "abc"), ("set", "nope.key", "1"),
                     ("set", "server.allow_insecure", "perhaps"), ("set", "server.url", "ftp://x")):
            code, _, err = self.run_cli("config", *args)
            self.assertEqual(code, 1, args)
            self.assertIn("rion: error", err)
            self.assertEqual(self.file.read_text(), before)
        code, _, err = self.run_cli("config", "get", "nope.key")
        self.assertNotEqual(code, 0)
        self.assertIn("unknown setting", err)

    def test_wrong_number_of_arguments(self) -> None:
        for args in (("set", "server.url"), ("get",), ("set-server",), ("allow-insecure", "maybe")):
            code, _, err = self.run_cli("config", *args)
            self.assertNotEqual(code, 0, args)

    def test_legacy_shortcuts_write_to_the_ini_file(self) -> None:
        self.assertEqual(self.run_cli("config", "set-server", "http://localhost:8000")[0], 0)
        self.assertEqual(self.run_cli("config", "allow-insecure", "on")[0], 0)
        target = Path(self._tmp.name) / "packages here"
        self.assertEqual(self.run_cli("config", "set-install-root", str(target))[0], 0)
        settings = load_settings(None)
        self.assertEqual(settings.server_url, "http://localhost:8000")
        self.assertTrue(settings.allow_insecure)
        self.assertEqual(settings.install_root, target.resolve())
        self.assertEqual(self.run_cli("config", "allow-insecure", "off")[0], 0)
        self.assertFalse(load_settings(None).allow_insecure)

    def test_config_option_selects_another_file(self) -> None:
        other = Path(self._tmp.name) / "elsewhere" / "my.ini"
        self.assertEqual(self.run_cli("--config", str(other), "config", "set", "server.timeout", "3")[0], 0)
        self.assertTrue(other.exists())
        self.assertFalse(self.file.exists())
        code, out, _ = self.run_cli("--config", str(other), "config", "get", "server.timeout")
        self.assertEqual(out.strip(), "3")

    def test_a_broken_file_can_still_be_inspected_and_repaired(self) -> None:
        self.home.mkdir(parents=True)
        self.file.write_text("[server\nbroken")
        code, _, err = self.run_cli("config", "show")
        self.assertEqual(code, 1)
        self.assertIn("config.ini", err)
        self.assertEqual(self.run_cli("config", "path")[0], 0)
        self.assertEqual(self.run_cli("config", "init", "--force")[0], 0)
        self.assertEqual(self.run_cli("config", "show")[0], 0)

    def test_commands_that_need_a_server_explain_how_to_configure_one(self) -> None:
        code, _, err = self.run_cli("whoami")
        self.assertNotEqual(code, 0)
        self.assertIn("server.url", err)

    def test_plain_http_to_a_remote_host_is_refused_with_a_hint_to_the_setting(self) -> None:
        self.run_cli("config", "set", "server.url", "http://inor.example")
        code, _, err = self.run_cli("whoami")
        self.assertEqual(code, 1)
        self.assertIn("allow_insecure", err)

    def test_login_token_goes_to_the_credentials_file_only(self) -> None:
        # No server involved: write the token the way login does and check where it lands.
        self.run_cli("config", "init")
        write_token(self.home / "credentials.ini", "abc")
        self.assertEqual(read_token(self.home / "credentials.ini"), "abc")
        self.assertNotIn("abc", self.file.read_text())
