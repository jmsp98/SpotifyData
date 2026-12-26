"""Build or search a local Discogs catalogue."""

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path
from typing import Callable

from src.pipeline.discogs_catalogue import load_catalogue
from src.pipeline.discogs_catalogue_search import search_tracks
from src.pipeline.discogs_scope import Scope, collect_scope

_VERSION = 3
_KINDS = ("releases", "masters", "artists")
_GIB = 1024**3


def _sources(directory: Path) -> dict[str, Path]:
    releases = sorted(directory.glob("*_releases.xml.gz"))
    if not releases:
        raise ValueError(f"No *_releases.xml.gz dump found in {directory}.")
    prefix = releases[-1].name.removesuffix("_releases.xml.gz")
    return {
        kind: path.resolve()
        for kind in _KINDS
        if (path := directory / f"{prefix}_{kind}.xml.gz").is_file()
    }


def _signature(sources: dict[str, Path], scope: Scope | None) -> str:
    entries = {}
    for kind, path in sources.items():
        stat = path.stat()
        entries[kind] = [path.name, stat.st_size, stat.st_mtime_ns]
    scope_hash = None
    if scope is not None:
        scope_hash = hashlib.sha256(
            json.dumps(
                [
                    sorted(scope.artist_ids),
                    sorted(scope.resolved_names.items()),
                    sorted(scope.artist_keys),
                    sorted(scope.title_keys) if scope.artist_keys else [],
                ]
            ).encode()
        ).hexdigest()
    signature = {"version": _VERSION, "sources": entries, "scope": scope_hash}
    if scope is not None:
        signature["scope_inputs"] = {
            "names": sorted(scope.history_names),
            "titles": sorted(scope.title_keys) if scope.artist_keys else None,
        }
    return json.dumps(signature, sort_keys=True)


def _read_only(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def _already_current(output: Path, signature: str) -> bool:
    if not output.exists():
        return False
    try:
        with closing(_read_only(output)) as db:
            return db.execute(
                "SELECT signature FROM catalogue_snapshot"
            ).fetchone() == (signature,)
    except sqlite3.Error:
        return False


def refresh_catalogue(
    sources: dict[str, Path],
    output: Path,
    *,
    minimum_free: int,
    force: bool = False,
    allow_tight_space: bool = False,
    scope: Scope | None = None,
    progress: Callable[[int], None] | None = None,
) -> dict[str, int] | None:
    """Publish a validated replacement, or return None for an unchanged snapshot.

    :param sources: Dump paths, including releases.
    :param output: Database path in an existing destination directory.
    :param minimum_free: Minimum free bytes to leave on the destination volume.
    :param force: Rebuild even if the snapshot signature is unchanged.
    :param allow_tight_space: Skip the initial size estimate, not the free-space floor.
    :param scope: Optional selection derived from local listening credits.
    :param progress: Optional callback receiving the number of records read.
    :return: Imported row counts, or None if unchanged.
    """
    output = output.absolute()
    if minimum_free < 0 or output.suffix.lower() not in {".sqlite", ".sqlite3", ".db"}:
        raise ValueError(
            "Choose a database filename and a non-negative free-space floor."
        )
    if output.is_symlink():
        raise ValueError("Choose a database path, not a symbolic link.")
    if output.exists():
        with output.open("rb") as existing:
            if existing.read(16) != b"SQLite format 3\x00":
                raise ValueError("The output exists and is not a SQLite database.")
        with closing(_read_only(output)) as db:
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='catalogue_snapshot'"
            ).fetchone():
                raise ValueError(
                    "The output is not a database created by this importer."
                )

    def check_space() -> None:
        if shutil.disk_usage(output.parent).free < minimum_free:
            raise OSError(
                "Free space is below the requested floor. Use a larger drive."
            )

    signature = _signature(sources, scope)
    if not force and _already_current(output, signature):
        return None
    check_space()
    if (
        scope is None
        and not allow_tight_space
        and shutil.disk_usage(output.parent).free
        < minimum_free + 2 * sum(path.stat().st_size for path in sources.values())
    ):
        raise OSError(
            "Not enough headroom for a catalogue build on this drive. Choose a roomier --output, or use --allow-tight-space after measuring the build size."
        )
    lock = output.with_name(output.name + ".import-lock")
    try:
        lock.mkdir()
    except FileExistsError:
        raise ValueError(
            f"An import is already running, or left its lock at {lock}."
        ) from None
    try:
        with tempfile.TemporaryDirectory(prefix="catalogue-", dir=lock) as scratch:
            candidate = Path(scratch) / output.name
            with closing(sqlite3.connect(candidate)) as db:
                # This is disposable until validated; the published database is untouched.
                db.execute("PRAGMA journal_mode=OFF")
                db.execute("PRAGMA temp_store=FILE")
                db.execute("PRAGMA cache_size=-32768")
                db.set_progress_handler(_space_progress(check_space), 100_000)
                try:
                    counts = load_catalogue(
                        db, sources, check_space, scope=scope, progress=progress
                    )
                except sqlite3.OperationalError:
                    check_space()
                    raise
                if not counts["releases"] or not counts["tracks"]:
                    raise ValueError("The releases dump did not contain usable tracks.")
                if signature != _signature(sources, scope):
                    raise ValueError(
                        "A source dump changed during the import. Try again."
                    )
                db.execute("CREATE TABLE catalogue_snapshot(signature TEXT NOT NULL)")
                db.execute("INSERT INTO catalogue_snapshot VALUES (?)", (signature,))
                if scope is not None:
                    db.execute(
                        "CREATE TABLE catalogue_artist_seeds(name TEXT PRIMARY KEY, artist_id INTEGER NOT NULL)"
                    )
                    db.executemany(
                        "INSERT INTO catalogue_artist_seeds VALUES (?, ?)",
                        scope.resolved_names.items(),
                    )
                db.commit()
                if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                    raise ValueError("The replacement database failed validation.")
            check_space()
            with candidate.open("r+b") as stream:
                os.fsync(stream.fileno())
            if any(
                output.with_name(output.name + suffix).exists()
                for suffix in ("-wal", "-shm", "-journal")
            ):
                raise ValueError(
                    "The existing catalogue is busy. Close its database connections and retry."
                )
            try:
                candidate.replace(output)
            except PermissionError as error:
                raise OSError(
                    "Couldn't replace the catalogue. Close programs using it and check destination permissions."
                ) from error
        return counts
    finally:
        try:
            lock.rmdir()
        except OSError:
            print(f"Import scratch files remain in {lock}.", file=sys.stderr)


def _space_progress(check_space: Callable[[], None]) -> Callable[[], int]:
    last = 0.0

    def progress() -> int:
        nonlocal last
        now = time.monotonic()
        if now - last >= 0.5:
            last = now
            try:
                check_space()
            except OSError:
                return 1
        return 0

    return progress


def main(argv: list[str] | None = None) -> int:
    """Import the latest local dumps, or search a built database without writing."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dump-dir", type=Path, default=Path("data/discogs"))
    parser.add_argument(
        "--history",
        type=Path,
        help="Build a selective catalogue using the artists in this listening history directory.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="SQLite path; defaults to discogs.sqlite in the dump folder.",
    )
    parser.add_argument("--minimum-free-gib", type=int, default=10)
    parser.add_argument(
        "--force", action="store_true", help="Rebuild unchanged sources."
    )
    parser.add_argument(
        "--allow-tight-space",
        action="store_true",
        help="Skip the initial disk estimate; keep the free-space floor.",
    )
    parser.add_argument(
        "--track", help="Search a built catalogue instead of importing."
    )
    parser.add_argument("--artist", help="Credited artist to narrow a track search.")
    args = parser.parse_args(argv)
    if bool(args.track) != bool(args.artist):
        parser.error("Provide both --track and --artist for a search.")
    output = args.output or args.dump_dir / (
        "discogs-listening.sqlite" if args.history else "discogs.sqlite"
    )
    try:
        if args.track:
            with closing(_read_only(output)) as db:
                print(
                    json.dumps(
                        search_tracks(db, args.track, args.artist),
                        indent=2,
                        ensure_ascii=False,
                    )
                )
            return 0
        sources = _sources(args.dump_dir)
        scope = None
        if args.history is not None:
            if "artists" not in sources:
                raise ValueError(
                    "A selective build needs the artists dump from the same snapshot as releases."
                )
            print("Resolving listening artists and their Discogs aliases.", flush=True)
            scope = collect_scope(args.history, sources["artists"])
            print(json.dumps(scope.report, sort_keys=True), flush=True)
        print(f"Checking Discogs catalogue at {output}.", flush=True)
        started = time.monotonic()
        last_report = started

        def progress(records: int) -> None:
            nonlocal last_report
            now = time.monotonic()
            if now - last_report >= 20:
                last_report = now
                print(
                    f"Read {records:,} catalogue records ({now - started:.0f} seconds).",
                    flush=True,
                )

        counts = refresh_catalogue(
            sources,
            output,
            minimum_free=args.minimum_free_gib * _GIB,
            force=args.force,
            allow_tight_space=args.allow_tight_space,
            scope=scope,
            progress=progress if scope is not None else None,
        )
    except KeyboardInterrupt:
        print("Import cancelled.", file=sys.stderr)
        return 130
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"Discogs catalogue: {error}", file=sys.stderr)
        return 1
    if counts is None:
        print("The catalogue already uses these dumps. No import needed.")
    else:
        print(
            f"Catalogue ready: {counts['releases']:,} releases and {counts['tracks']:,} tracks."
        )
        if scope is not None:
            print(
                f"Read all {counts['releases_scanned']:,} releases. Database: {output.stat().st_size:,} bytes."
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
