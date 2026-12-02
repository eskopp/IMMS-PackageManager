import io
import json
import os
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rion import archive as archive_module
from rion.archive import ArchiveError, read_manifest, validate_and_extract

MANIFEST = {"format_version": 1, "name": "example", "version": "1.0.0", "dependencies": {}}


def build(path: Path, entries: list[tuple[str, int, bytes, str]], manifest: bool = True) -> Path:
    with tarfile.open(path, "w:gz") as output:
        if manifest:
            raw = json.dumps(MANIFEST).encode()
            info = tarfile.TarInfo("manifest.json")
            info.size = len(raw)
            output.addfile(info, io.BytesIO(raw))
        for name, kind, content, link in entries:
            info = tarfile.TarInfo(name)
            info.type = kind
            info.linkname = link
            info.size = len(content) if kind == tarfile.REGTYPE else 0
            output.addfile(info, io.BytesIO(content) if kind == tarfile.REGTYPE else None)
    return path


class ArchiveTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def check_rejected(self, entries, manifest=True, message: str = "") -> None:
        archive = build(self.root / "bad.tar.gz", entries, manifest)
        destination = self.root / "out"
        with self.assertRaises(ArchiveError) as context:
            validate_and_extract(archive, destination)
        self.assertIn(message, str(context.exception))
        self.assertFalse(destination.exists() and any(destination.iterdir()),
                         "nothing may be extracted from a rejected archive")

    def test_valid_archive_is_extracted_with_normalised_modes(self) -> None:
        archive = build(self.root / "ok.tar.gz", [
            ("payload", tarfile.DIRTYPE, b"", ""),
            ("payload/data.txt", tarfile.REGTYPE, b"hello", ""),
            ("payload/deep/tool.sh", tarfile.REGTYPE, b"#!/bin/sh", ""),
            ("LICENSE", tarfile.REGTYPE, b"x", ""), ("README.md", tarfile.REGTYPE, b"x", "")])
        manifest = validate_and_extract(archive, self.root / "out")
        self.assertEqual(manifest["name"], "example")
        self.assertEqual((self.root / "out/payload/data.txt").read_bytes(), b"hello")
        self.assertEqual(os.stat(self.root / "out/payload/data.txt").st_mode & 0o777, 0o644)

    def test_read_manifest_does_not_extract(self) -> None:
        archive = build(self.root / "ok.tar.gz", [("payload/a", tarfile.REGTYPE, b"1", "")])
        self.assertEqual(read_manifest(archive)["version"], "1.0.0")

    def test_dot_slash_prefix_is_accepted(self) -> None:
        with tarfile.open(self.root / "dot.tar.gz", "w:gz") as output:
            raw = json.dumps(MANIFEST).encode()
            info = tarfile.TarInfo("./manifest.json")
            info.size = len(raw)
            output.addfile(info, io.BytesIO(raw))
        self.assertEqual(validate_and_extract(self.root / "dot.tar.gz", self.root / "o")["name"], "example")

    def test_traversal_is_rejected(self) -> None:
        self.check_rejected([("../escape", tarfile.REGTYPE, b"bad", "")], message="traversal")
        self.check_rejected([("payload/../../escape", tarfile.REGTYPE, b"bad", "")], message="traversal")
        self.assertFalse((self.root / "escape").exists())

    def test_absolute_and_odd_names_are_rejected(self) -> None:
        for name in ("/etc/passwd", "payload\\evil", "payload\\..\\evil"):
            self.check_rejected([(name, tarfile.REGTYPE, b"bad", "")], message="Illegal")

    def test_links_and_special_files_are_rejected(self) -> None:
        self.check_rejected([("payload/l", tarfile.SYMTYPE, b"", "/etc/passwd")], message="links")
        self.check_rejected([("payload/h", tarfile.LNKTYPE, b"", "manifest.json")], message="links")
        self.check_rejected([("payload/f", tarfile.FIFOTYPE, b"", "")], message="special")
        self.check_rejected([("payload/c", tarfile.CHRTYPE, b"", "")], message="special")

    def test_unexpected_root_entries_are_rejected(self) -> None:
        self.check_rejected([("evil.sh", tarfile.REGTYPE, b"x", "")], message="Unexpected entry")
        self.check_rejected([("payload", tarfile.REGTYPE, b"x", "")], message="payload must be")
        self.check_rejected([("LICENSE/x", tarfile.REGTYPE, b"x", "")], message="regular file")

    def test_duplicates_are_rejected(self) -> None:
        self.check_rejected([("payload/a", tarfile.REGTYPE, b"1", ""),
                             ("payload/a", tarfile.REGTYPE, b"2", "")], message="Duplicate")

    def test_manifest_problems_are_rejected(self) -> None:
        self.check_rejected([], manifest=False, message="manifest.json")
        for broken in ({"format_version": 2, "name": "a", "version": "1", "dependencies": {}},
                       {"format_version": 1, "name": "A b", "version": "1", "dependencies": {}},
                       {"format_version": 1, "name": "a", "version": "x.y", "dependencies": {}},
                       {"format_version": 1, "name": "a", "version": "1", "dependencies": []},
                       {"format_version": 1, "name": "a", "version": "1", "dependencies": {"b": "nonsense"}},
                       {"format_version": 1, "name": "a", "version": "1", "dependencies": {"a": ">=1"}}):
            raw = json.dumps(broken).encode()
            path = self.root / "m.tar.gz"
            with tarfile.open(path, "w:gz") as output:
                info = tarfile.TarInfo("manifest.json")
                info.size = len(raw)
                output.addfile(info, io.BytesIO(raw))
            with self.assertRaises(ArchiveError):
                read_manifest(path)

    def test_size_limits(self) -> None:
        with mock.patch.object(archive_module, "MAX_MEMBER_SIZE", 3):
            self.check_rejected([("payload/big", tarfile.REGTYPE, b"12345", "")], message="size limit")
        with mock.patch.object(archive_module, "MAX_TOTAL_SIZE", 6):
            self.check_rejected([("payload/a", tarfile.REGTYPE, b"1234", ""),
                                 ("payload/b", tarfile.REGTYPE, b"1234", "")], message="total size")
        with mock.patch.object(archive_module, "MAX_MEMBERS", 2):
            self.check_rejected([("payload/a", tarfile.REGTYPE, b"1", ""),
                                 ("payload/b", tarfile.REGTYPE, b"1", "")], message="too many")
        with mock.patch.object(archive_module, "MAX_ARCHIVE_SIZE", 10):
            archive = build(self.root / "x.tar.gz", [])
            with self.assertRaises(ArchiveError):
                validate_and_extract(archive, self.root / "o")

    def test_limit_messages_name_the_setting_and_the_current_value(self) -> None:
        with mock.patch.object(archive_module, "MAX_MEMBER_SIZE", 3):
            self.check_rejected([("payload/big", tarfile.REGTYPE, b"12345", "")], message="limits.max_file_mb")
            self.check_rejected([("payload/big", tarfile.REGTYPE, b"12345", "")], message="currently 3 bytes")
        with mock.patch.object(archive_module, "MAX_TOTAL_SIZE", 6):
            self.check_rejected([("payload/a", tarfile.REGTYPE, b"1234", ""),
                                 ("payload/b", tarfile.REGTYPE, b"1234", "")], message="limits.max_unpacked_mb")
        with mock.patch.object(archive_module, "MAX_MEMBERS", 2):
            self.check_rejected([("payload/a", tarfile.REGTYPE, b"1", ""),
                                 ("payload/b", tarfile.REGTYPE, b"1", "")], message="limits.max_members")
        with mock.patch.object(archive_module, "MAX_ARCHIVE_SIZE", 10):
            archive = build(self.root / "x.tar.gz", [])
            with self.assertRaises(ArchiveError) as context:
                validate_and_extract(archive, self.root / "o")
            self.assertIn("limits.max_archive_mb", str(context.exception))

    def test_extraction_never_overwrites(self) -> None:
        archive = build(self.root / "ok.tar.gz", [("payload/a", tarfile.REGTYPE, b"1", "")])
        target = self.root / "out"
        target.mkdir()
        (target / "existing").write_text("keep")
        with self.assertRaises(ArchiveError):
            validate_and_extract(archive, target)
        self.assertEqual((target / "existing").read_text(), "keep")

    def test_garbage_is_rejected(self) -> None:
        path = self.root / "junk.tar.gz"
        path.write_bytes(b"not a tarball at all")
        with self.assertRaises(ArchiveError):
            validate_and_extract(path, self.root / "o")
