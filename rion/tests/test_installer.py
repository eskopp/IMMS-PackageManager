import json
import shutil
import tempfile
import unittest
from pathlib import Path

from rion.errors import ArchiveError, InstallError, ResolutionError
from rion.lockfile import read_lock, render_lock, write_lock
from helpers import ManagerCase


class InstallTests(ManagerCase):
    def test_install_with_transitive_dependencies(self) -> None:
        installed = self.manager.install(["demo-simmodels"])
        self.assertEqual([(i.name, i.version) for i in installed],
                         [("demo-stdcells", "1.1.0"), ("demo-pdk", "1.0.0"), ("demo-simmodels", "1.0.0")])
        self.assertEqual(self.dirs(), ["demo-pdk-1.0.0", "demo-simmodels-1.0.0", "demo-stdcells-1.1.0"])
        self.assertTrue((self.root / "packages/demo-pdk-1.0.0/payload/tech.cfg").is_file())
        self.assertEqual(self.manager.check(), [])
        rows = {(r["name"], r["version"]): r["requested"] for r in self.database.installed()}
        self.assertEqual(rows[("demo-simmodels", "1.0.0")], 1)
        self.assertEqual(rows[("demo-pdk", "1.0.0")], 0)

    def test_parallel_versions_of_a_shared_library(self) -> None:
        self.manager.install(["demo-simmodels", "demo-flow-config"])
        self.assertEqual(self.dirs(), ["demo-flow-config-1.0.0", "demo-pdk-1.0.0", "demo-pdk-2.0.0",
                                       "demo-simmodels-1.0.0", "demo-stdcells-1.1.0", "demo-stdcells-2.0.0"])
        self.assertEqual(self.database.links("demo-pdk", "1.0.0"), {"demo-stdcells": "1.1.0"})
        self.assertEqual(self.database.links("demo-pdk", "2.0.0"), {"demo-stdcells": "2.0.0"})
        self.assertEqual(self.manager.check(), [])

    def test_second_command_adds_another_version_next_to_the_first(self) -> None:
        self.manager.install(["demo-simmodels"])
        self.manager.install(["demo-flow-config"])
        self.assertEqual(len([d for d in self.dirs() if d.startswith("demo-pdk")]), 2)

    def test_reinstall_is_a_noop_and_downloads_nothing(self) -> None:
        self.manager.install(["demo-pdk==1.0.0"])
        before = list(self.client.downloads)
        self.assertEqual(self.manager.install(["demo-pdk==1.0.0"]), [])
        self.assertEqual(self.client.downloads, before)

    def test_conflict_is_reported_before_any_download(self) -> None:
        with self.assertRaises(ResolutionError):
            self.manager.install(["demo-conflict"])
        self.assertEqual(self.client.downloads, [])
        self.assertEqual(self.dirs(), [])

    def test_cycle_installs(self) -> None:
        self.manager.install(["demo-cycle-a"])
        self.assertEqual(self.dirs(), ["demo-cycle-a-1.0.0", "demo-cycle-b-1.0.0"])
        self.assertEqual(self.manager.check(), [])

    def test_unknown_package(self) -> None:
        with self.assertRaises(ResolutionError):
            self.manager.install(["does-not-exist"])

    def test_package_larger_than_the_archive_limit_is_refused_before_any_download(self) -> None:
        from rion.archive import Limits
        self.manager.limits = Limits(max_archive_size=100, max_member_size=10**9,
                                     max_total_size=10**9, max_members=1000)
        with self.assertRaises(InstallError) as context:
            self.manager.install(["demo-stdcells"])
        self.assertIn("limits.max_archive_mb", str(context.exception))
        self.assertEqual(self.client.downloads, [])
        self.assertEqual(self.dirs(), [])

    def test_dry_run_installs_nothing(self) -> None:
        plan = self.manager.install(["demo-simmodels"], dry_run=True)
        self.assertEqual(len(plan), 3)
        self.assertEqual(self.dirs(), [])
        self.assertEqual(self.client.downloads, [])

    def test_checksum_mismatch_rolls_everything_back(self) -> None:
        self.client.corrupt.add(("demo-pdk", "1.0.0"))
        with self.assertRaises(InstallError) as context:
            self.manager.install(["demo-simmodels"])
        self.assertIn("Checksum mismatch", str(context.exception))
        self.assertEqual(self.dirs(), [])
        self.assertEqual(self.database.installed(), [])

    def test_interrupted_download_leaves_nothing_behind(self) -> None:
        self.client.truncate.add(("demo-simmodels", "1.0.0"))
        with self.assertRaises(Exception):
            self.manager.install(["demo-simmodels"])
        self.assertEqual(self.dirs(), [])
        self.assertEqual(self.database.installed(), [])

    def test_failure_after_first_move_removes_moved_directories(self) -> None:
        original = self.manager._record

        def broken(*args, **kwargs):
            raise RuntimeError("database exploded")
        self.manager._record = broken
        with self.assertRaises(RuntimeError):
            self.manager.install(["demo-simmodels"])
        self.manager._record = original
        self.assertEqual(self.dirs(), [])
        self.manager.install(["demo-simmodels"])
        self.assertEqual(len(self.dirs()), 3)

    def test_foreign_directory_is_never_overwritten(self) -> None:
        foreign = self.root / "packages/demo-stdcells-1.1.0"
        foreign.mkdir(parents=True)
        (foreign / "mine.txt").write_text("keep me")
        with self.assertRaises(InstallError):
            self.manager.install(["demo-stdcells==1.1.0"])
        self.assertEqual((foreign / "mine.txt").read_text(), "keep me")
        self.assertEqual(self.database.installed(), [])

    def test_archive_that_lies_about_its_identity_is_rejected(self) -> None:
        self.client.archives["demo-stdcells"]["1.0.0"] = self.client.archives["demo-stdcells"]["1.1.0"]
        with self.assertRaises(ArchiveError):
            self.manager.install(["demo-stdcells==1.0.0"])
        self.assertEqual(self.dirs(), [])


class RemoveCheckTests(ManagerCase):
    def setUp(self) -> None:
        super().setUp()
        self.manager.install(["demo-simmodels"])

    def test_remove_refuses_while_required(self) -> None:
        with self.assertRaises(InstallError) as context:
            self.manager.remove("demo-pdk")
        self.assertIn("required by", str(context.exception))
        self.assertIn("demo-pdk-1.0.0", self.dirs())

    def test_remove_in_dependency_order_and_force(self) -> None:
        self.assertEqual(self.manager.remove("demo-simmodels"), ("demo-simmodels", "1.0.0"))
        self.manager.remove("demo-pdk", "1.0.0")
        self.manager.remove("demo-stdcells")
        self.assertEqual(self.dirs(), [])
        self.assertEqual(self.database.installed(), [])

    def test_force_removal_is_detected_by_check(self) -> None:
        self.manager.remove("demo-stdcells", force=True)
        problems = self.manager.check()
        self.assertTrue(any("demo-stdcells 1.1.0 is not installed" in p for p in problems), problems)

    def test_remove_requires_a_version_when_ambiguous(self) -> None:
        self.manager.install(["demo-flow-config"])
        with self.assertRaises(InstallError):
            self.manager.remove("demo-pdk")
        self.manager.remove("demo-flow-config")
        self.manager.remove("demo-pdk", "2.0.0")
        self.assertNotIn("demo-pdk-2.0.0", self.dirs())
        self.assertIn("demo-pdk-1.0.0", self.dirs())

    def test_remove_unknown(self) -> None:
        with self.assertRaises(InstallError):
            self.manager.remove("nothing")

    def test_remove_refuses_a_tampered_database_path(self) -> None:
        victim = self.root / "precious"
        victim.mkdir()
        with self.database.connect() as connection:
            connection.execute("UPDATE installed SET install_path = ? WHERE name = 'demo-simmodels'",
                               (str(victim),))
        with self.assertRaises(InstallError):
            self.manager.remove("demo-simmodels")
        self.assertTrue(victim.exists())

    def test_check_detects_missing_directory_and_stale_staging(self) -> None:
        shutil.rmtree(self.root / "packages/demo-pdk-1.0.0")
        import os
        import time
        leftover = self.root / "packages/.staging-deadbeef"
        leftover.mkdir()
        old = time.time() - 3600
        os.utime(leftover, (old, old))
        problems = "\n".join(self.manager.check())
        self.assertIn("installation directory", problems)
        self.assertIn("leftover staging directory", problems)


class LockfileTests(ManagerCase):
    def test_lockfile_is_deterministic_and_reinstalls_identically(self) -> None:
        lock = self.root / "rion.lock"
        self.manager.install(["demo-simmodels", "demo-flow-config"], lock_out=lock)
        first = lock.read_text()
        other = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, other, True)
        again = type(self.manager)(self.client, type(self.database)(other / "r.db"), other / "packages")
        lock_two = other / "rion.lock"
        again.install(["demo-flow-config", "demo-simmodels"], lock_out=lock_two)
        self.assertEqual(first, lock_two.read_text())
        document = json.loads(first)
        self.assertEqual(document["roots"], {"demo-flow-config": "1.0.0", "demo-simmodels": "1.0.0"})
        self.assertEqual(len(document["packages"]), 6)
        self.assertTrue(all(len(entry["sha256"]) == 64 for entry in document["packages"]))

        third = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, third, True)
        locked = type(self.manager)(self.client, type(self.database)(third / "r.db"), third / "packages")
        locked.install_locked(lock)
        self.assertEqual(sorted(p.name for p in (third / "packages").iterdir()),
                         sorted(p.name for p in (self.root / "packages").iterdir()))

    def test_locked_install_refuses_changed_checksum(self) -> None:
        lock = self.root / "rion.lock"
        self.manager.install(["demo-stdcells==1.0.0"], lock_out=lock, dry_run=True)
        document = json.loads(lock.read_text())
        document["packages"][0]["sha256"] = "0" * 64
        lock.write_text(json.dumps(document))
        with self.assertRaises(InstallError) as context:
            self.manager.install_locked(lock)
        self.assertIn("differs from the lockfile", str(context.exception))
        self.assertEqual(self.dirs(), [])

    def test_bad_lockfiles_are_rejected(self) -> None:
        for content in ("not json", "[]", json.dumps({"lock_version": 9}),
                        json.dumps({"lock_version": 1, "roots": {}, "packages": [{"name": "x"}]})):
            path = self.root / "bad.lock"
            path.write_text(content)
            with self.assertRaises(InstallError):
                read_lock(path)


class UpdateUpgradeTests(ManagerCase):
    def test_update_and_upgrade_keep_the_old_version(self) -> None:
        self.manager.install(["demo-stdcells==1.0.0"])
        self.assertEqual(self.manager.update(), [("demo-stdcells", "1.0.0", "2.0.0")])
        upgraded = self.manager.upgrade()
        self.assertEqual([(i.name, i.version) for i in upgraded], [("demo-stdcells", "2.0.0")])
        self.assertEqual(self.dirs(), ["demo-stdcells-1.0.0", "demo-stdcells-2.0.0"])
        self.assertEqual(self.manager.upgrade(), [])

    def test_upgrade_ignores_packages_that_were_only_dependencies(self) -> None:
        self.manager.install(["demo-pdk==1.0.0"])
        self.manager.upgrade()
        self.assertIn("demo-pdk-2.0.0", self.dirs())
        requested = {(r["name"], r["version"]) for r in self.database.installed() if r["requested"]}
        self.assertEqual(requested, {("demo-pdk", "1.0.0"), ("demo-pdk", "2.0.0")})
        self.assertEqual(self.database.links("demo-pdk", "2.0.0"), {"demo-stdcells": "2.0.0"})


CHILD = """
import sys, time
from pathlib import Path
from helpers import FakeClient
from rion.database import LocalDatabase
from rion.installer import PackageManager

class Hanging(FakeClient):
    def download(self, path, destination, max_bytes, expected_size=None):
        destination.write_bytes(b"partial download")
        print("DOWNLOADING", flush=True)
        time.sleep(600)

home = Path(sys.argv[1])
PackageManager(Hanging(), LocalDatabase(home / "rion.db"), home / "packages").install(["demo-stdcells==1.0.0"])
"""


class StaleStagingTests(ManagerCase):
    def staging(self, name: str, owner: str | None, age_seconds: float = 0) -> Path:
        import os
        import time
        path = self.root / "packages" / name
        path.mkdir(parents=True)
        (path / "partial.tar.gz").write_bytes(b"x" * 100)
        if owner is not None:
            (path / ".owner").write_text(owner + "\n")
        if age_seconds:
            old = time.time() - age_seconds
            os.utime(path, (old, old))
        return path

    @staticmethod
    def dead_pid() -> int:
        import subprocess
        import sys
        process = subprocess.Popen([sys.executable, "-c", "pass"])
        process.wait()
        return process.pid

    def test_dead_owner_is_reported_by_check_and_removed_by_the_next_install(self) -> None:
        stale = self.staging(".staging-dead", str(self.dead_pid()))
        problems = self.manager.check()
        self.assertTrue(any(".staging-dead" in line and "next 'rion install'" in line for line in problems), problems)
        self.manager.install(["demo-stdcells==1.0.0"])
        self.assertFalse(stale.exists())
        self.assertEqual(self.manager.check(), [])
        self.assertEqual(self.dirs(), ["demo-stdcells-1.0.0"])

    def test_check_is_read_only(self) -> None:
        stale = self.staging(".staging-dead", str(self.dead_pid()))
        self.manager.check()
        self.assertTrue(stale.exists())

    def test_running_installation_of_another_process_is_left_alone(self) -> None:
        import os
        live = self.staging(".staging-live", str(os.getpid()))
        self.assertEqual(self.manager.check(), [])
        self.manager.install(["demo-stdcells==1.0.0"])
        self.assertTrue(live.exists())

    def test_directory_without_owner_file_is_stale_only_after_the_grace_period(self) -> None:
        fresh = self.staging(".staging-fresh", None)
        old = self.staging(".staging-old", None, age_seconds=3600)
        self.assertEqual(self.manager.stale_staging(), [old])
        self.manager.remove_stale_staging()
        self.assertTrue(fresh.exists())
        self.assertFalse(old.exists())

    def test_unreadable_owner_file_counts_as_missing(self) -> None:
        broken = self.staging(".staging-broken", "not a number", age_seconds=3600)
        self.assertEqual(self.manager.stale_staging(), [broken])

    def test_very_old_directory_is_stale_even_if_the_process_id_is_alive(self) -> None:
        import os
        ancient = self.staging(".staging-ancient", str(os.getpid()), age_seconds=3 * 24 * 3600)
        self.assertEqual(self.manager.stale_staging(), [ancient])

    def test_symlinks_and_files_named_like_staging_are_ignored(self) -> None:
        packages = self.root / "packages"
        packages.mkdir(parents=True)
        (packages / ".staging-file").write_text("not a directory")
        target = self.root / "elsewhere"
        target.mkdir()
        (packages / ".staging-link").symlink_to(target)
        self.assertEqual(self.manager.stale_staging(), [])
        self.manager.remove_stale_staging()
        self.assertTrue(target.exists())

    def test_directory_that_vanishes_during_the_scan_is_skipped(self) -> None:
        from unittest import mock
        self.staging(".staging-dead", str(self.dead_pid()))
        real_stat = Path.stat

        def stat(path, *args, **kwargs):
            if path.name.startswith(".staging-") and kwargs.get("follow_symlinks", True):
                raise FileNotFoundError(path)
            return real_stat(path, *args, **kwargs)

        with mock.patch.object(Path, "stat", stat), \
                mock.patch.object(Path, "is_dir", lambda path: path.name.startswith(".staging-") or real_stat(path).st_mode):
            self.assertEqual(self.manager.stale_staging(), [])

    def test_removal_is_logged_as_a_warning(self) -> None:
        self.staging(".staging-dead", str(self.dead_pid()))
        with self.assertLogs("rion", level="WARNING") as logs:
            self.manager.remove_stale_staging()
        self.assertIn("removed leftover staging directory", logs.output[0])

    def test_real_hard_kill_during_a_download(self) -> None:
        import os
        import signal
        import subprocess
        import sys
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(Path(__file__).parent)] + sys.path))
        child = subprocess.Popen([sys.executable, "-c", CHILD, str(self.root)], env=env,
                                 stdout=subprocess.PIPE, text=True)
        self.addCleanup(child.kill)
        self.assertEqual(child.stdout.readline().strip(), "DOWNLOADING")
        child.send_signal(signal.SIGKILL)
        child.wait(timeout=10)
        leftovers = list((self.root / "packages").glob(".staging-*"))
        self.assertEqual(len(leftovers), 1, "a hard kill must leave the directory behind")
        self.assertEqual(self.database.installed(), [])
        self.assertTrue(any("leftover staging directory" in line for line in self.manager.check()))
        self.manager.install(["demo-stdcells==1.0.0"])
        self.assertEqual(list((self.root / "packages").glob(".staging-*")), [])
        self.assertEqual(self.manager.check(), [])
        self.assertEqual(self.dirs(), ["demo-stdcells-1.0.0"])
