"""Focused synthetic tests; no project data or external services are used."""

import os
import fcntl
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import catalogue


class CatalogueTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "sandbox"
        catalogue.create_sandbox(self.path)

    def build(self, **overrides: object) -> dict[str, str]:
        options = dict(generation=1, records=120, strategy="song", targets=1)
        options.update(overrides)
        return catalogue.build(self.path, **options)

    def test_strategies_lookup_and_refresh(self) -> None:
        song = self.build()
        self.assertEqual((song["scanned"], song["retained"]), ("120", "2"))
        metadata, rows = catalogue.lookup(
            self.path, "Synthetic artist 0", "Synthetic track 0"
        )
        self.assertEqual(len(rows), 2)
        self.assertEqual(
            rows[0],
            (
                0,
                "Synthetic release 0",
                0,
                "Synthetic artist 0",
                "Synthetic track 0",
                "Synthetic label 0",
            ),
        )
        self.assertEqual(metadata["complete"], "yes")
        self.assertEqual(
            catalogue.lookup(self.path, "Synthetic artist 0", "Synthetic track 20")[1],
            [],
        )
        artist = self.build(strategy="artist")
        self.assertEqual(artist["retained"], "6")
        full = self.build(generation=2, records=121, strategy="full")
        self.assertEqual(full["retained"], "121")
        self.assertNotEqual(song["source_sha256"], full["source_sha256"])
        self.assertEqual(
            len(
                catalogue.lookup(self.path, "Synthetic artist 0", "Synthetic track 20")[
                    1
                ]
            ),
            2,
        )
        self.assertEqual(
            catalogue.lookup(self.path, "Synthetic artist 0", "Synthetic track 20")[1],
            catalogue.lookup(self.path, "Synthetic artist 0", "Synthetic track 20")[1],
        )

    def test_failure_retains_previous_and_cleans_stage(self) -> None:
        self.build()
        before = (self.path / "catalogue.sqlite3").read_bytes()

        def fail(phase: str, stage: Path) -> None:
            if phase == "before_publish":
                raise RuntimeError("simulated publication failure")

        with self.assertRaisesRegex(RuntimeError, "publication"):
            self.build(generation=2, _phase=fail)
        self.assertEqual(before, (self.path / "catalogue.sqlite3").read_bytes())
        self.assertEqual(list(self.path.glob("incomplete-*")), [])
        self.assertEqual(
            catalogue.lookup(self.path, "Synthetic artist 0", "Synthetic track 0")[0][
                "generation"
            ],
            "1",
        )
        self.build(generation=2)
        self.assertEqual(
            catalogue.lookup(self.path, "Synthetic artist 0", "Synthetic track 0")[0][
                "generation"
            ],
            "2",
        )

    def test_process_crash_and_restart(self) -> None:
        self.build()
        before = (self.path / "catalogue.sqlite3").read_bytes()
        pid = os.fork()
        if pid == 0:

            def crash(phase: str, stage: Path) -> None:
                if phase == "before_publish":
                    os._exit(73)

            self.build(generation=2, _phase=crash)
            os._exit(99)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(os.waitstatus_to_exitcode(status), 73)
        self.assertEqual(before, (self.path / "catalogue.sqlite3").read_bytes())
        self.assertEqual(len(list(self.path.glob("incomplete-*"))), 1)
        self.build(generation=2)
        self.assertEqual(
            catalogue.lookup(self.path, "Synthetic artist 0", "Synthetic track 0")[0][
                "generation"
            ],
            "2",
        )

    def test_crash_after_replacement_leaves_published_generation(self) -> None:
        self.build()
        pid = os.fork()
        if pid == 0:
            replace = os.replace

            def replace_then_crash(source: object, destination: object) -> None:
                replace(source, destination)
                os._exit(74)

            with patch.object(catalogue.os, "replace", side_effect=replace_then_crash):
                self.build(generation=2)
            os._exit(99)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(os.waitstatus_to_exitcode(status), 74)
        self.assertEqual(
            catalogue.lookup(self.path, "Synthetic artist 0", "Synthetic track 0")[0][
                "generation"
            ],
            "2",
        )
        self.assertEqual(len(list(self.path.glob("incomplete-*"))), 1)
        self.build(generation=3)

    def test_corrupt_source_and_stale_version_are_not_published(self) -> None:
        self.build(generation=2)
        before = (self.path / "catalogue.sqlite3").read_bytes()

        def corrupt(phase: str, stage: Path) -> None:
            if phase == "source":
                (stage / "generated.jsonl.gz").write_bytes(b"not gzip")

        with self.assertRaises((OSError, EOFError, ValueError)):
            self.build(generation=3, _phase=corrupt)
        self.assertEqual(list(self.path.glob("incomplete-*")), [])
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.build(generation=1)
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            self.build(generation=2, records=119)
        self.assertEqual(before, (self.path / "catalogue.sqlite3").read_bytes())

    def test_limits_and_incomplete_or_corrupt_active(self) -> None:
        self.build()
        before = (self.path / "catalogue.sqlite3").read_bytes()
        with self.assertRaises(ValueError):
            self.build(records=1001)
        with patch.object(catalogue, "MAX_DISK", 1):
            with self.assertRaisesRegex(RuntimeError, "disk"):
                self.build(generation=2)
        with patch.object(catalogue, "MAX_SECONDS", -1):
            with self.assertRaisesRegex(RuntimeError, "time"):
                self.build(generation=2)
        with patch.object(catalogue, "MAX_RSS", 1):
            with self.assertRaisesRegex(RuntimeError, "RSS"):
                self.build(generation=2)
        self.assertEqual(before, (self.path / "catalogue.sqlite3").read_bytes())
        with sqlite3.connect(self.path / "catalogue.sqlite3") as db:
            db.execute("UPDATE metadata SET value='no' WHERE key='complete'")
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.build(generation=2)
        (self.path / "catalogue.sqlite3").write_bytes(b"corrupt")
        with self.assertRaises(sqlite3.DatabaseError):
            self.build(generation=2)

    def test_replace_failure_and_sqlite_page_limit_preserve_active(self) -> None:
        self.build()
        before = (self.path / "catalogue.sqlite3").read_bytes()
        with patch.object(
            catalogue.os, "replace", side_effect=OSError("publish failed")
        ):
            with self.assertRaisesRegex(OSError, "publish failed"):
                self.build(generation=2)
        with patch.object(catalogue, "MAX_DATABASE", 4096):
            with self.assertRaises(sqlite3.DatabaseError):
                self.build(generation=2, strategy="full")
        self.assertEqual(before, (self.path / "catalogue.sqlite3").read_bytes())
        self.assertEqual(list(self.path.glob("incomplete-*")), [])

    def test_sandbox_rejects_outside_and_existing_paths(self) -> None:
        with self.assertRaises(ValueError):
            catalogue.create_sandbox(Path(__file__).parent.parent / "not-allowed")
        with self.assertRaises(FileExistsError):
            catalogue.create_sandbox(self.path)

    def test_missing_or_symlink_marker_rejected(self) -> None:
        marker = self.path / "EXPERIMENT"
        marker.unlink()
        for operation in (
            lambda: self.build(),
            lambda: catalogue.lookup(self.path, "a", "b"),
        ):
            with self.assertRaisesRegex(ValueError, "Not an experiment sandbox"):
                operation()
        marker.symlink_to(Path(self.temp.name) / "missing")
        with self.assertRaisesRegex(ValueError, "Not an experiment sandbox"):
            self.build()

    def test_active_symlinks_are_rejected_without_touching_target(self) -> None:
        self.build()
        active = self.path / "catalogue.sqlite3"
        outside = Path(self.temp.name) / "other.sqlite3"
        active.rename(outside)
        before = outside.read_bytes()
        active.symlink_to(outside)
        for operation in (
            lambda: self.build(generation=2),
            lambda: catalogue.lookup(self.path, "a", "b"),
        ):
            with self.assertRaisesRegex(ValueError, "regular file"):
                operation()
        self.assertEqual(outside.read_bytes(), before)
        active.unlink()
        active.symlink_to(Path(self.temp.name) / "missing")
        with self.assertRaisesRegex(ValueError, "regular file"):
            self.build(generation=2)

    def test_active_symlink_introduced_before_publication_is_rejected(self) -> None:
        self.build()
        active = self.path / "catalogue.sqlite3"
        saved = self.path / "saved.sqlite3"
        outside = Path(self.temp.name) / "other.sqlite3"
        outside.write_bytes(b"untouched")

        def replace_active(phase: str, stage: Path) -> None:
            if phase == "before_publish":
                active.rename(saved)
                active.symlink_to(outside)

        with self.assertRaisesRegex(ValueError, "regular file"):
            self.build(generation=2, _phase=replace_active)
        self.assertTrue(active.is_symlink())
        self.assertEqual(outside.read_bytes(), b"untouched")
        self.assertTrue(saved.exists())
        self.assertEqual(list(self.path.glob("incomplete-*")), [])

    def test_symlink_lock_is_not_followed(self) -> None:
        target = Path(self.temp.name) / "lock-target"
        target.write_bytes(b"untouched")
        (self.path / ".lock").symlink_to(target)
        with self.assertRaises(OSError):
            self.build()
        self.assertEqual(target.read_bytes(), b"untouched")

    def test_unexpected_stage_contents_are_not_deleted(self) -> None:
        self.build()
        target = Path(self.temp.name) / "do-not-touch"
        target.write_text("untouched", encoding="ascii")

        def inject(phase: str, stage: Path) -> None:
            if phase == "source":
                (stage / "generated.jsonl.gz").unlink()
                (stage / "generated.jsonl.gz").symlink_to(target)
                (stage / "unexpected").mkdir()
                raise RuntimeError("stop")

        with self.assertRaisesRegex(RuntimeError, "stop"):
            self.build(generation=2, _phase=inject)
        (stage,) = self.path.glob("incomplete-*")
        self.assertTrue((stage / "generated.jsonl.gz").is_symlink())
        self.assertTrue((stage / "unexpected").is_dir())
        self.assertEqual(target.read_text(encoding="ascii"), "untouched")

    def test_replaced_stage_is_not_cleaned(self) -> None:
        outside = Path(self.temp.name) / "other"
        outside.mkdir()
        sentinel = outside / "generated.jsonl.gz"
        sentinel.write_bytes(b"untouched")

        def replace_stage(phase: str, stage: Path) -> None:
            if phase == "source":
                stage.rename(stage.with_name("moved-stage"))
                stage.symlink_to(outside, target_is_directory=True)
                raise RuntimeError("stop")

        with self.assertRaisesRegex(RuntimeError, "stop"):
            self.build(_phase=replace_stage)
        self.assertEqual(sentinel.read_bytes(), b"untouched")
        self.assertTrue((self.path / "moved-stage" / "generated.jsonl.gz").exists())

    def test_lock_excludes_another_process_and_is_released(self) -> None:
        self.build()
        ready_r, ready_w = os.pipe()
        release_r, release_w = os.pipe()
        pid = os.fork()
        if pid == 0:
            os.close(ready_r)
            os.close(release_w)
            try:
                with (self.path / ".lock").open("r+b") as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    os.write(ready_w, b"1")
                    os.read(release_r, 1)
            finally:
                os._exit(0)
        os.close(ready_w)
        os.close(release_r)
        try:
            self.assertEqual(os.read(ready_r, 1), b"1")
            with self.assertRaises(BlockingIOError):
                self.build(generation=2)
            self.assertEqual(list(self.path.glob("incomplete-*")), [])
        finally:
            os.close(ready_r)
            os.close(release_w)
            _, status = os.waitpid(pid, 0)
        self.assertEqual(os.waitstatus_to_exitcode(status), 0)
        self.build(generation=2)

    def test_resource_checks_are_sampled_and_lookup_skips_quick_check(self) -> None:
        with patch.object(
            catalogue, "_disk_bytes", wraps=catalogue._disk_bytes
        ) as disk:
            self.build(records=120, strategy="full")
        self.assertLess(disk.call_count, 20)
        statements = []
        connect = sqlite3.connect

        def traced_connect(*args: object, **kwargs: object) -> sqlite3.Connection:
            db = connect(*args, **kwargs)
            db.set_trace_callback(statements.append)
            return db

        with patch.object(catalogue.sqlite3, "connect", side_effect=traced_connect):
            catalogue.lookup(self.path, "Synthetic artist 0", "Synthetic track 0")
            catalogue.lookup(self.path, "Synthetic artist 0", "Synthetic track 0")
        self.assertFalse(
            any("quick_check" in statement.lower() for statement in statements)
        )


if __name__ == "__main__":
    unittest.main()
