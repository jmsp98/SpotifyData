"""Synthetic-only catalogue lifecycle experiment; not a production importer."""

from __future__ import annotations

import fcntl
import gzip
import hashlib
import json
import os
import resource
import sqlite3
import stat
import sys
import time
import uuid
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from typing import Callable, Iterator

MAX_RECORDS = 1000
MAX_TARGETS = 100
MAX_DISK = 32 * 1024 * 1024
MAX_DATABASE = 4 * 1024 * 1024
MAX_RSS = 256 * 1024 * 1024
MAX_SECONDS = 30.0
CHECK_INTERVAL = 50
MARKER = "synthetic-catalogue-experiment-v1"


def create_sandbox(path: Path) -> None:
    """Exclusively create a directory reserved for synthetic experiment outputs.

    :param path: New directory under an existing parent.
    :return: None.
    """
    if not path.parent.resolve().is_relative_to(Path(__file__).resolve().parent):
        raise ValueError("Sandbox must be inside the prototype directory")
    path.mkdir()
    (path / "EXPERIMENT").write_text(MARKER, encoding="ascii")


def _check_sandbox(path: Path) -> None:
    marker = path / "EXPERIMENT"
    try:
        valid = (
            path.resolve().is_relative_to(Path(__file__).resolve().parent)
            and not path.is_symlink()
            and not marker.is_symlink()
            and marker.read_text(encoding="ascii") == MARKER
        )
    except (OSError, UnicodeError):
        valid = False
    if not valid:
        raise ValueError("Not an experiment sandbox")


def _disk_bytes(path: Path) -> int:
    total = 0
    for root, dirs, files in os.walk(path, followlinks=False):
        dirs[:] = [name for name in dirs if not (Path(root) / name).is_symlink()]
        for name in files:
            file = Path(root) / name
            if not file.is_symlink():
                total += file.stat().st_size
    return total


def _rss_bytes() -> int:
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(rss if sys.platform == "darwin" else rss * 1024)


def _check_limits(path: Path, start: float) -> None:
    if time.monotonic() - start > MAX_SECONDS:
        raise RuntimeError("Elapsed time limit exceeded")
    if _rss_bytes() > MAX_RSS:
        raise RuntimeError("Process peak RSS limit exceeded")
    if _disk_bytes(path) > MAX_DISK:
        raise RuntimeError("Sandbox disk limit exceeded")


def _record(index: int, generation: int) -> dict[str, object]:
    return {
        "release_id": index,
        "release": f"Synthetic release {index}",
        "artist_id": index % 20,
        "artist": f"Synthetic artist {index % 20}",
        "track": f"Synthetic track {index % 100}",
        "label": f"Synthetic label {index % 7}",
        "generation": generation,
    }


def _read_metadata(db: sqlite3.Connection) -> dict[str, str]:
    metadata = dict(db.execute("SELECT key, value FROM metadata"))
    if metadata.get("complete") != "yes":
        raise ValueError("Existing catalogue is incomplete")
    return metadata


def _active_path(path: Path) -> Path | None:
    active = path / "catalogue.sqlite3"
    try:
        mode = active.lstat().st_mode
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(mode):
        raise ValueError("Active catalogue must be a regular file, not a symlink")
    return active


def _active_metadata(path: Path) -> dict[str, str] | None:
    active = _active_path(path)
    if active is None:
        return None
    with closing(
        sqlite3.connect(f"{active.absolute().as_uri()}?mode=ro", uri=True)
    ) as db:
        if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError("Existing catalogue failed integrity check")
        return _read_metadata(db)


@contextmanager
def _stage(path: Path) -> Iterator[Path]:
    """Clean only known regular files in this invocation's stage on normal exit."""
    stage = path / f"incomplete-{uuid.uuid4().hex}"
    stage.mkdir()
    fd = os.open(stage, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        yield stage
    finally:
        try:
            current = stage.lstat()
            opened = os.fstat(fd)
            if (current.st_dev, current.st_ino) == (opened.st_dev, opened.st_ino):
                for name in (
                    "generated.jsonl.gz",
                    "catalogue.sqlite3",
                    "catalogue.sqlite3-journal",
                    "catalogue.sqlite3-wal",
                    "catalogue.sqlite3-shm",
                ):
                    try:
                        if stat.S_ISREG(
                            os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode
                        ):
                            os.unlink(name, dir_fd=fd)
                    except FileNotFoundError:
                        pass
                stage.rmdir()
        except OSError:
            # Unknown contents, changed paths or cleanup failures remain for inspection.
            pass
        finally:
            os.close(fd)


def build(
    path: Path,
    *,
    generation: int,
    records: int,
    strategy: str,
    targets: int,
    _phase: Callable[[str, Path], None] | None = None,
) -> dict[str, str]:
    """Build from an internally generated gzip stream and atomically publish it.

    :param path: Existing experiment sandbox, created by create_sandbox.
    :param generation: Non-negative synthetic source version.
    :param records: Number of generated releases, at most 1,000.
    :param strategy: One of song, artist or full.
    :param targets: Number of generated provisional target keys, at most 100.
    :param _phase: Optional fault-injection hook, for tests only.
    :return: Published metadata, including source identity and scope.
    """
    if not (0 <= generation <= 1_000_000 and 0 <= records <= MAX_RECORDS):
        raise ValueError("Synthetic source parameters out of range")
    if strategy not in {"song", "artist", "full"} or not 0 <= targets <= MAX_TARGETS:
        raise ValueError("Invalid strategy or target count")
    _check_sandbox(path)
    start = time.monotonic()
    _check_limits(path, start)
    # A crashed process releases this lock; other builds fail rather than race.
    lock_fd = os.open(path / ".lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(lock_fd, "r+b") as lock, ExitStack() as stack:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        previous = _active_metadata(path)
        if previous and (
            generation < int(previous["generation"])
            or (
                generation == int(previous["generation"])
                and records != int(previous["source_records"])
            )
        ):
            raise ValueError("Stale or inconsistent synthetic source")

        stage = stack.enter_context(_stage(path))
        source = stage / "generated.jsonl.gz"
        database = stage / "catalogue.sqlite3"
        with source.open("xb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as zipped:
                for index in range(records):
                    zipped.write(
                        (json.dumps(_record(index, generation)) + "\n").encode()
                    )
                    if (index + 1) % CHECK_INTERVAL == 0:
                        _check_limits(path, start)
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        _check_limits(path, start)
        if _phase:
            _phase("source", stage)

        selected_songs = {(i % 20, i % 100) for i in range(targets)}
        selected_artists = {i % 20 for i in range(targets)}
        db = sqlite3.connect(database)
        try:
            db.execute("PRAGMA page_size=4096")
            db.execute(f"PRAGMA max_page_count={MAX_DATABASE // 4096}")
            db.execute("PRAGMA journal_mode=DELETE")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA temp_store=MEMORY")
            db.execute(
                "CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE releases (id INTEGER PRIMARY KEY, title TEXT NOT NULL, artist_id INTEGER NOT NULL, artist TEXT NOT NULL, track TEXT NOT NULL, label TEXT NOT NULL)"
            )
            db.execute("CREATE INDEX song_lookup ON releases (artist, track)")
            db.execute("BEGIN")
            scanned = retained = 0
            with gzip.open(source, "rt", encoding="utf-8") as stream:
                for line in stream:
                    item = json.loads(line)
                    if item != _record(scanned, generation):
                        raise ValueError("Corrupt or inconsistent synthetic source")
                    scanned += 1
                    artist_id = int(item["artist_id"])
                    track_id = (scanned - 1) % 100
                    if (
                        strategy == "full"
                        or strategy == "artist"
                        and artist_id in selected_artists
                        or strategy == "song"
                        and (artist_id, track_id) in selected_songs
                    ):
                        db.execute(
                            "INSERT INTO releases VALUES (?, ?, ?, ?, ?, ?)",
                            (
                                item["release_id"],
                                item["release"],
                                artist_id,
                                item["artist"],
                                item["track"],
                                item["label"],
                            ),
                        )
                        retained += 1
                    if scanned % CHECK_INTERVAL == 0:
                        _check_limits(path, start)
            if scanned != records:
                raise ValueError("Synthetic source ended early")
            metadata = {
                "complete": "yes",
                "source": "internally generated synthetic gzip JSONL v1",
                "source_sha256": digest,
                "generation": str(generation),
                "source_records": str(records),
                "scanned": str(scanned),
                "retained": str(retained),
                "strategy": strategy,
                "targets": str(targets),
                "scope": "entire synthetic source scanned; retained subset depends on strategy",
            }
            db.executemany("INSERT INTO metadata VALUES (?, ?)", metadata.items())
            _check_limits(path, start)
            db.commit()
            if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise ValueError("Staged catalogue failed integrity check")
        finally:
            db.close()
        _check_limits(path, start)
        if _phase:
            _phase("before_publish", stage)
        _check_limits(path, start)
        _active_path(path)
        os.replace(database, path / "catalogue.sqlite3")
        return metadata


def lookup(path: Path, artist: str, track: str) -> tuple[dict[str, str], list[tuple]]:
    """Return exact candidates and scope, without reading the generated source.

    :param path: Experiment sandbox containing a published catalogue.
    :param artist: Exact synthetic artist name.
    :param track: Exact synthetic track title.
    :return: Catalogue metadata and release evidence rows, not identity assertions.
    """
    _check_sandbox(path)
    active = _active_path(path)
    if active is None:
        raise FileNotFoundError("No published catalogue")
    with closing(
        sqlite3.connect(f"{active.absolute().as_uri()}?mode=ro", uri=True)
    ) as db:
        db.execute("BEGIN")
        metadata = _read_metadata(db)
        rows = db.execute(
            "SELECT id, title, artist_id, artist, track, label FROM releases WHERE artist=? AND track=? ORDER BY id",
            (artist, track),
        ).fetchall()
    return metadata, rows
