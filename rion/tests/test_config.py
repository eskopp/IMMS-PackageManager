import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from rion.config import (BY_NAME, SETTINGS, check_transport, config_file_path,
                         credentials_file_path, init_config, load_settings, migrate_legacy,
                         read_token, render_template, set_in_text, set_setting, write_token)
from rion.errors import ConfigError

DOC = Path(__file__).resolve().parents[2] / "docs" / "configuration.md"


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.file = self.dir / "config.ini"

    def write(self, text: str) -> Path:
        self.file.write_text(text, encoding="utf-8")
        return self.file


class LoadingTests(Base):
    def test_defaults_without_a_file(self) -> None:
        settings = load_settings(self.file, environment={})
        self.assertEqual(settings.server_url, "")
        self.assertFalse(settings.allow_insecure)
        self.assertEqual(settings.timeout, 30)
        self.assertFalse(settings.verbose)
        self.assertEqual(settings.install_root, settings.data_dir / "packages")
        self.assertEqual(settings.database_path, settings.data_dir / "rion.db")
        self.assertEqual(settings.limits.max_archive_size, 2048 * 1024 * 1024)
        self.assertTrue(all(source == "default" for source in settings.sources.values()))

    def test_values_come_from_the_file(self) -> None:
        self.write("[server]\nurl = https://packages.example.org/\ntimeout = 5\nallow_insecure = yes\n"
                   "[paths]\ndata_dir = ~/rion-data\ninstall_root = /opt/rion\n"
                   "[limits]\nmax_archive_mb = 10\nmax_file_mb = 4\nmax_unpacked_mb = 20\nmax_members = 50\n"
                   "[output]\nverbose = true\n")
        settings = load_settings(self.file, environment={})
        self.assertEqual(settings.server_url, "https://packages.example.org")
        self.assertEqual(settings.timeout, 5)
        self.assertTrue(settings.allow_insecure)
        self.assertEqual(settings.data_dir, Path.home() / "rion-data")
        self.assertEqual(settings.install_root, Path("/opt/rion"))
        self.assertEqual((settings.limits.max_archive_size, settings.limits.max_member_size,
                          settings.limits.max_total_size, settings.limits.max_members),
                         (10 * 1024 * 1024, 4 * 1024 * 1024, 20 * 1024 * 1024, 50))
        self.assertTrue(settings.verbose)
        self.assertEqual(settings.sources["server.timeout"], "file")
        self.assertEqual(settings.sources["output.verbose"], "file")

    def test_precedence_cli_over_environment_over_file_over_default(self) -> None:
        self.write("[paths]\ndata_dir = /from/file\n[output]\nverbose = false\n")
        settings = load_settings(self.file, environment={"RION_HOME": "/from/env"})
        self.assertEqual(settings.data_dir, Path("/from/env"))
        self.assertEqual(settings.sources["paths.data_dir"], "env")
        settings = load_settings(self.file, environment={}, overrides={"output.verbose": True})
        self.assertTrue(settings.verbose)
        self.assertEqual(settings.sources["output.verbose"], "cli")
        self.assertEqual(settings.data_dir, Path("/from/file"))

    def test_config_file_location_order(self) -> None:
        explicit = self.dir / "mine.ini"
        env = {"RION_CONFIG": str(self.dir / "env.ini"), "RION_HOME": str(self.dir / "home")}
        self.assertEqual(config_file_path(explicit, env), explicit)
        self.assertEqual(config_file_path(None, env), self.dir / "env.ini")
        self.assertEqual(config_file_path(None, {"RION_HOME": str(self.dir / "home")}),
                         self.dir / "home" / "config.ini")
        self.assertEqual(config_file_path(None, {}), Path.home() / ".config" / "rion" / "config.ini")
        self.assertEqual(credentials_file_path(explicit), self.dir / "credentials.ini")

    def test_invalid_files_are_rejected_with_the_file_name(self) -> None:
        cases = {
            "unknown section": "[nonsense]\nx = 1\n",
            "unknown setting": "[server]\nurll = x\n",
            "bad bool": "[server]\nallow_insecure = maybe\n",
            "bad int": "[server]\ntimeout = soon\n",
            "too small": "[server]\ntimeout = 0\n",
            "too large": "[server]\ntimeout = 99999\n",
            "negative limit": "[limits]\nmax_members = -3\n",
            "duplicate key": "[server]\ntimeout = 5\ntimeout = 6\n",
            "no section": "timeout = 5\n",
            "broken syntax": "[server\nurl = x\n",
        }
        for label, text in cases.items():
            self.write(text)
            with self.assertRaises(ConfigError, msg=label) as context:
                load_settings(self.file, environment={})
            self.assertIn("config.ini", str(context.exception), label)

    def test_number_errors_are_plain_language(self) -> None:
        self.write("[server]\ntimeout = soon\n")
        with self.assertRaises(ConfigError) as context:
            load_settings(self.file, environment={})
        message = str(context.exception)
        self.assertIn("expected a whole number", message)
        self.assertNotIn("literal", message)

    def test_unknown_setting_error_lists_the_valid_ones(self) -> None:
        self.write("[server]\nurll = x\n")
        with self.assertRaises(ConfigError) as context:
            load_settings(self.file, environment={})
        self.assertIn("allow_insecure", str(context.exception))

    def test_comments_and_blank_lines_are_fine(self) -> None:
        self.write("# note\n\n[server]\n; another note\ntimeout = 7  \n")
        self.assertEqual(load_settings(self.file, environment={}).timeout, 7)


class TemplateAndEditingTests(Base):
    def test_template_parses_to_the_defaults_and_lists_every_setting_once(self) -> None:
        init_config(self.file)
        settings = load_settings(self.file, environment={})
        self.assertTrue(all(source == "default" for source in settings.sources.values()))
        text = self.file.read_text(encoding="utf-8")
        for setting in SETTINGS:
            commented = [line for line in text.splitlines()
                         if line.startswith(f"# {setting.key} =")]
            self.assertEqual(len(commented), 1, setting.name)
            self.assertIn(f"[{setting.section}]", text)

    def test_init_does_not_overwrite_without_force(self) -> None:
        self.write("[server]\ntimeout = 9\n")
        with self.assertRaises(ConfigError):
            init_config(self.file)
        self.assertIn("timeout = 9", self.file.read_text())
        init_config(self.file, force=True)
        self.assertNotIn("timeout = 9", self.file.read_text())

    def test_set_activates_the_commented_line_and_keeps_comments(self) -> None:
        text = render_template()
        updated = set_in_text(text, "server", "timeout", "12")
        self.assertIn("\ntimeout = 12\n", updated)
        self.assertNotIn("# timeout = 30", updated)
        self.assertEqual(updated.count("Seconds to wait for the server"), 1)
        self.assertEqual(len([line for line in updated.splitlines() if line.startswith("#")]),
                         len([line for line in text.splitlines() if line.startswith("#")]) - 1)

    def test_set_replaces_an_active_line_and_adds_missing_ones(self) -> None:
        text = "[server]\nurl = https://old.example\n\n[paths]\n# a comment\n"
        text = set_in_text(text, "server", "url", "https://new.example")
        self.assertIn("url = https://new.example", text)
        self.assertNotIn("old.example", text)
        text = set_in_text(text, "server", "timeout", "8")
        self.assertLess(text.index("timeout = 8"), text.index("[paths]"))
        text = set_in_text(text, "output", "verbose", "true")
        self.assertIn("[output]\nverbose = true", text)
        self.assertIn("# a comment", text)

    def test_set_rejects_line_breaks(self) -> None:
        with self.assertRaises(ConfigError):
            set_in_text("", "server", "url", "a\nb")

    def test_set_setting_creates_the_file_validates_and_leaves_it_alone_on_error(self) -> None:
        nested = self.dir / "deep" / "dir" / "config.ini"
        self.assertEqual(set_setting(nested, "server.timeout", "15"), 15)
        self.assertEqual(load_settings(nested, environment={}).timeout, 15)
        before = nested.read_text()
        for name, value in (("server.timeout", "abc"), ("server.timeout", "0"),
                            ("nope.nope", "1"), ("server.allow_insecure", "perhaps"),
                            ("server.url", "ftp://x")):
            with self.assertRaises(ConfigError, msg=f"{name}={value}"):
                set_setting(nested, name, value)
            self.assertEqual(nested.read_text(), before)

    def test_every_setting_can_be_set_and_read_back(self) -> None:
        samples = {"server.url": "https://x.example", "server.allow_insecure": "true",
                   "server.timeout": "11", "paths.data_dir": str(self.dir / "d"),
                   "paths.install_root": str(self.dir / "r"), "limits.max_archive_mb": "5",
                   "limits.max_file_mb": "3", "limits.max_unpacked_mb": "9",
                   "limits.max_members": "77", "output.verbose": "true"}
        self.assertEqual(set(samples), set(BY_NAME), "add a sample for every new setting")
        for name, value in samples.items():
            set_setting(self.file, name, value)
        settings = load_settings(self.file, environment={})
        self.assertTrue(all(source == "file" for source in settings.sources.values()))
        self.assertEqual(settings.install_root, self.dir / "r")
        self.assertEqual(settings.limits.max_members, 77)


class CredentialsTests(Base):
    def test_token_file_is_private_and_removable(self) -> None:
        path = self.dir / "sub" / "credentials.ini"
        write_token(path, "secret-token")
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertEqual(read_token(path), "secret-token")
        write_token(path, "second")
        self.assertEqual(read_token(path), "second")
        write_token(path, None)
        self.assertFalse(path.exists())
        self.assertIsNone(read_token(path))
        write_token(path, None)

    def test_token_never_ends_up_in_the_settings_file(self) -> None:
        init_config(self.file)
        write_token(credentials_file_path(self.file), "secret-token")
        self.assertNotIn("secret-token", self.file.read_text())
        settings = load_settings(self.file, environment={})
        self.assertNotIn("secret-token", repr(settings))

    def test_unreadable_token_file_gives_a_clear_error(self) -> None:
        path = self.dir / "credentials.ini"
        path.write_text("[credentials\ntoken")
        with self.assertRaises(ConfigError):
            read_token(path)


class MigrationTests(Base):
    def legacy(self, data: dict | str) -> Path:
        path = self.dir / "config.json"
        path.write_text(data if isinstance(data, str) else json.dumps(data))
        return path

    def test_old_json_is_moved_once(self) -> None:
        legacy = self.legacy({"server": "https://old.example", "token": "legacy-secret-value",
                              "install_root": "/opt/old", "allow_insecure": True})
        self.assertTrue(migrate_legacy(self.file))
        settings = load_settings(self.file, environment={})
        self.assertEqual(settings.server_url, "https://old.example")
        self.assertEqual(settings.install_root, Path("/opt/old"))
        self.assertTrue(settings.allow_insecure)
        self.assertEqual(read_token(settings.credentials_file), "legacy-secret-value")
        self.assertNotIn("legacy-secret-value", self.file.read_text())
        self.assertFalse(legacy.exists())
        self.assertTrue((self.dir / "config.json.migrated").exists())
        self.assertEqual(stat.S_IMODE(os.stat(settings.credentials_file).st_mode), 0o600)
        self.assertFalse(migrate_legacy(self.file))

    def test_nothing_is_migrated_when_the_new_file_exists_or_no_old_one(self) -> None:
        self.assertFalse(migrate_legacy(self.file))
        self.legacy({"server": "https://old.example"})
        self.write("[server]\nurl = https://new.example\n")
        self.assertFalse(migrate_legacy(self.file))
        self.assertIn("new.example", self.file.read_text())

    def test_broken_old_file_is_reported(self) -> None:
        self.legacy("{ nope")
        with self.assertRaises(ConfigError):
            migrate_legacy(self.file)
        self.assertFalse(self.file.exists())

    def test_load_settings_migrates_automatically(self) -> None:
        self.legacy({"server": "https://auto.example"})
        self.assertEqual(load_settings(self.file, environment={}).server_url, "https://auto.example")


class TransportTests(unittest.TestCase):
    def test_plain_http_only_for_localhost_unless_allowed(self) -> None:
        check_transport("https://inor.example", False)
        check_transport("http://localhost:8000", False)
        check_transport("http://127.0.0.1:8000", False)
        with self.assertRaises(ConfigError) as context:
            check_transport("http://inor.example", False)
        self.assertIn("allow_insecure", str(context.exception))
        check_transport("http://inor.example", True)
        for bad in ("ftp://x", "inor.example", "http://"):
            with self.assertRaises(ConfigError):
                check_transport(bad, True)


class DocumentationTests(unittest.TestCase):
    @unittest.skipUnless(DOC.exists(), "docs/configuration.md is not part of this checkout")
    def test_every_setting_is_documented(self) -> None:
        text = DOC.read_text(encoding="utf-8")
        for setting in SETTINGS:
            self.assertIn(f"`{setting.name}`", text, f"{setting.name} is missing in configuration.md")
            self.assertIn(setting.key, text)
