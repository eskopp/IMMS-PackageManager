import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rion.config import Config, check_transport
from rion.errors import ConfigError


class ConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "cfg" / "config.json"

    def test_token_file_is_user_only(self) -> None:
        config = Config(self.path)
        config.set_server("https://inor.example")
        config.set_token("secret-token")
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)
        self.assertEqual(config.load()["token"], "secret-token")
        config.set_token(None)
        self.assertNotIn("token", config.load())

    def test_plain_http_only_for_localhost_unless_allowed(self) -> None:
        check_transport("https://inor.example", False)
        check_transport("http://localhost:8000", False)
        check_transport("http://127.0.0.1:8000", False)
        with self.assertRaises(ConfigError):
            check_transport("http://inor.example", False)
        check_transport("http://inor.example", True)
        for bad in ("ftp://x", "inor.example", "http://"):
            with self.assertRaises(ConfigError):
                check_transport(bad, True)

    def test_paths_follow_rion_home(self) -> None:
        with mock.patch.dict(os.environ, {"RION_HOME": self._tmp.name}, clear=False):
            os.environ.pop("RION_CONFIG", None)
            config = Config()
            self.assertEqual(config.path, Path(self._tmp.name) / "config.json")
            self.assertEqual(config.install_root(), Path(self._tmp.name) / "packages")
            config.update(install_root="/opt/rion")
            self.assertEqual(config.install_root(), Path("/opt/rion"))

    def test_corrupt_config_gives_a_clear_error(self) -> None:
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{ nope")
        with self.assertRaises(ConfigError):
            Config(self.path).load()
