#!/usr/bin/env python3
"""Build a bounded, local-only Discogs release index for measurement."""

from __future__ import annotations

import argparse
import gzip
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import statistics
import time
import uuid
import xml.etree.ElementTree as ET
from typing import BinaryIO, Callable

WORKTREE = Path(__file__).resolve().parent.parent
OUTPUT_DIR = WORKTREE / "data" / "discogs"
MIN_FREE = 10 * 1024**3
MAX_RELEASES = 200_000
MAX_SCANNED_RELEASES = 1_000_000

SCHEMA = """
CREATE TABLE releases (id INTEGER PRIMARY KEY, master_id INTEGER, title TEXT);
CREATE TABLE tracks (
    id INTEGER PRIMARY KEY, release_id INTEGER NOT NULL, parent_id INTEGER,
    ordinal INTEGER NOT NULL, position TEXT, title TEXT, duration TEXT
);
CREATE TABLE credits (
    id INTEGER PRIMARY KEY, release_id INTEGER NOT NULL, track_id INTEGER,
    kind TEXT NOT NULL, ordinal INTEGER NOT NULL, artist_id INTEGER,
    name TEXT, name_variation TEXT, join_text TEXT, role TEXT, credited_tracks TEXT
);
CREATE TABLE labels (release_id INTEGER NOT NULL, kind TEXT NOT NULL,
                     ordinal INTEGER NOT NULL, value TEXT NOT NULL);
"""
INDEXES = (
    "CREATE INDEX releases_master ON releases(master_id)",
    "CREATE INDEX releases_title ON releases(title)",
    "CREATE INDEX tracks_title ON tracks(title)",
    "CREATE INDEX tracks_release ON tracks(release_id)",
    "CREATE INDEX tracks_parent ON tracks(parent_id)",
    "CREATE INDEX credits_name ON credits(name)",
    "CREATE INDEX credits_release ON credits(release_id)",
    "CREATE INDEX credits_track ON credits(track_id)",
    "CREATE INDEX labels_release ON labels(release_id)",
)


def _check_space(output_dir: Path) -> None:
    """Stop before continuing if the output volume is below the safety floor."""
    if shutil.disk_usage(output_dir).free < MIN_FREE:
        raise RuntimeError("Free disk space fell below 10 GiB; output retained")


def _integer(text: str | None) -> int | None:
    return int(text) if text and text.isdecimal() else None


def _insert_credits(
    db: sqlite3.Connection, element: ET.Element, release_id: int, track_id: int | None
) -> None:
    for kind in ("artists", "extraartists"):
        for ordinal, artist in enumerate(element.findall(f"{kind}/artist")):
            db.execute(
                "INSERT INTO credits (release_id, track_id, kind, ordinal, artist_id, "
                "name, name_variation, join_text, role, credited_tracks) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    release_id,
                    track_id,
                    kind,
                    ordinal,
                    _integer(artist.findtext("id")),
                    artist.findtext("name"),
                    artist.findtext("anv"),
                    artist.findtext("join"),
                    artist.findtext("role"),
                    artist.findtext("tracks"),
                ),
            )


def _insert_tracks(
    db: sqlite3.Connection,
    tracks: list[ET.Element],
    release_id: int,
    parent_id: int | None = None,
) -> None:
    for ordinal, track in enumerate(tracks):
        cursor = db.execute(
            "INSERT INTO tracks (release_id, parent_id, ordinal, position, title, duration) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                release_id,
                parent_id,
                ordinal,
                track.findtext("position"),
                track.findtext("title"),
                track.findtext("duration"),
            ),
        )
        track_id = cursor.lastrowid
        if track_id is None:
            raise RuntimeError("Track insert did not return a row ID")
        _insert_credits(db, track, release_id, track_id)
        _insert_tracks(db, track.findall("sub_tracks/track"), release_id, track_id)


def _insert_release(db: sqlite3.Connection, release: ET.Element) -> None:
    release_id = _integer(release.get("id"))
    if release_id is None:
        raise ValueError("Release without a numeric ID")
    db.execute(
        "INSERT INTO releases VALUES (?, ?, ?)",
        (
            release_id,
            _integer(release.findtext("master_id")),
            release.findtext("title"),
        ),
    )
    _insert_credits(db, release, release_id, None)
    _insert_tracks(db, release.findall("tracklist/track"), release_id)
    for kind in ("genres", "styles"):
        for ordinal, label in enumerate(release.findall(f"{kind}/{kind[:-1]}")):
            if label.text is not None:
                db.execute(
                    "INSERT INTO labels VALUES (?, ?, ?, ?)",
                    (release_id, kind, ordinal, label.text),
                )


def _load(
    db: sqlite3.Connection,
    source: BinaryIO,
    limit: int,
    skip: int = 0,
    check_space: Callable[[], None] | None = None,
) -> tuple[int, int, int]:
    """Stream a bounded window without retaining skipped releases.

    :param db: Open destination database.
    :param source: Seekable compressed source opened for reading.
    :param limit: Maximum number of releases to insert.
    :param skip: Number of releases to scan before inserting.
    :param check_space: Optional sampled free-space check.
    :return: Scanned count, inserted count and compressed bytes including read-ahead.
    """
    scanned = 0
    count = 0
    with gzip.GzipFile(fileobj=source, mode="rb") as compressed:
        events = ET.iterparse(compressed, events=("start", "end"))
        event, root = next(events)
        if event != "start" or root.tag != "releases":
            raise ValueError("Expected releases root")
        depth = 1
        for event, element in events:
            if event == "start":
                depth += 1
                continue
            if depth == 2:
                if element.tag != "release":
                    raise ValueError("Unexpected child of releases root")
                scanned += 1
                if scanned > skip:
                    _insert_release(db, element)
                    count += 1
                root.clear()
                if scanned % 100 == 0:
                    if check_space is None:
                        _check_space(OUTPUT_DIR)
                    else:
                        check_space()
                if count and count % 1000 == 0:
                    db.commit()
                if count >= limit:
                    break
            depth -= 1
    db.commit()
    return scanned, count, source.tell()


def _make_indexes(db: sqlite3.Connection, output_dir: Path) -> None:
    # SQLite calls the progress handler during long-running index creation.
    def check_progress() -> int:
        return int(shutil.disk_usage(output_dir).free < MIN_FREE)

    db.set_progress_handler(check_progress, 100_000)
    try:
        for statement in INDEXES:
            _check_space(output_dir)
            db.execute(statement)
        db.commit()
    finally:
        db.set_progress_handler(None, 0)


def _measure_queries(db: sqlite3.Connection) -> dict[str, dict[str, float | int | str]]:
    """Time indexed exact-value count queries without exposing sampled values."""
    results = {}
    for name, table, column, index in (
        ("release_title", "releases", "title", "releases_title"),
        ("master_id", "releases", "master_id", "releases_master"),
        ("track_title", "tracks", "title", "tracks_title"),
        ("credit_name", "credits", "name", "credits_name"),
    ):
        query = f"SELECT count(*) FROM {table} WHERE {column} = ?"
        plan = db.execute("EXPLAIN QUERY PLAN " + query, (None,)).fetchall()
        details = [row[3] for row in plan]
        if not any(
            detail.startswith(f"SEARCH {table} USING ")
            and (
                f"INDEX {index} ({column}=?)" in detail
                or f"COVERING INDEX {index} ({column}=?)" in detail
            )
            for detail in details
        ):
            raise RuntimeError(f"Unexpected query plan for {name}: {details}")
        condition = f"{column} > 0" if name == "master_id" else f"{column} IS NOT NULL"
        values = db.execute(
            f"SELECT {column} FROM {table} NOT INDEXED WHERE {condition} LIMIT 100"
        ).fetchall()
        timings = []
        for (value,) in values:
            start = time.perf_counter()
            db.execute(query, (value,)).fetchone()
            timings.append((time.perf_counter() - start) * 1000)
        if timings:
            timings.sort()
            results[name] = {
                "queries": len(timings),
                "mean_ms": statistics.mean(timings),
                "p95_ms": timings[(95 * len(timings) + 99) // 100 - 1],
                "query_plan": "; ".join(details),
            }
    return results


def _verify_synthetic(db: sqlite3.Connection) -> None:
    checks = (
        (
            "releases",
            "SELECT id, master_id FROM releases ORDER BY id",
            [(1, 9), (2, None)],
        ),
        (
            "track positions",
            "SELECT position, parent_id IS NOT NULL FROM tracks ORDER BY id",
            [("A", 0), ("A.1", 1), ("A.1.a", 1)],
        ),
        (
            "credits",
            "SELECT kind, track_id IS NOT NULL, artist_id, role FROM credits ORDER BY id",
            [
                ("artists", 0, 10, None),
                ("extraartists", 0, 11, "Producer"),
                ("artists", 1, 12, None),
                ("extraartists", 1, 13, "Voice"),
            ],
        ),
        (
            "genre and style tags",
            "SELECT kind, value FROM labels ORDER BY kind",
            [("genres", "Genre"), ("styles", "Style")],
        ),
        (
            "track hierarchy",
            "SELECT id, parent_id, title FROM tracks ORDER BY id",
            [(1, None, "Parent"), (2, 1, "Child"), (3, 2, "Grandchild")],
        ),
        (
            "credit name variation and join",
            "SELECT name_variation, join_text FROM credits WHERE artist_id = 10",
            [("A", "and")],
        ),
    )
    for name, query, expected in checks:
        actual = db.execute(query).fetchall()
        if actual != expected:
            raise RuntimeError(
                f"Synthetic verification failed for {name}: expected {expected!r}, got {actual!r}"
            )


SYNTHETIC_XML = b"""<releases>
<release id="1"><title>Release</title><master_id>9</master_id>
<artists><artist><id>10</id><name>Alpha</name><anv>A</anv><join>and</join></artist></artists>
<extraartists><artist><id>11</id><name>Beta</name><role>Producer</role></artist></extraartists>
<genres><genre>Genre</genre></genres><styles><style>Style</style></styles>
<tracklist><track><position>A</position><title>Parent</title><artists><artist><id>12</id><name>Gamma</name></artist></artists>
<sub_tracks><track><position>A.1</position><title>Child</title><extraartists><artist><id>13</id><name>Delta</name><role>Voice</role></artist></extraartists>
<sub_tracks><track><position>A.1.a</position><title>Grandchild</title></track></sub_tracks>
</track></sub_tracks></track></tracklist></release>
<release id="2"><title>Other</title></release><release id="3"><title>Excluded</title></release>
</releases>"""


def main() -> None:
    """Run the offline benchmark or its synthetic fixture."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dump", type=Path, help="Local gzipped release dump (read-only)"
    )
    parser.add_argument("--limit", type=int, default=100_000)
    parser.add_argument(
        "--skip", type=int, default=0, help="Releases to scan before indexing"
    )
    parser.add_argument(
        "--synthetic", action="store_true", help="Run the bounded synthetic fixture"
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="Create a new worktree-local directory for this run; parent must exist",
    )
    args = parser.parse_args()
    if not 1 <= args.limit <= MAX_RELEASES:
        parser.error("--limit must be between 1 and 200000")
    if args.skip < 0 or args.skip + args.limit > MAX_SCANNED_RELEASES:
        parser.error("--skip must be non-negative and --skip + --limit at most 1000000")
    if args.synthetic == (args.dump is not None):
        parser.error("Specify exactly one of --dump or --synthetic")
    if args.synthetic and args.skip:
        parser.error("--skip is not supported with --synthetic")
    if args.output_dir is not None and not args.output_dir.parent.is_dir():
        parser.error("--output-dir parent must already exist")

    source = (
        io.BytesIO(gzip.compress(SYNTHETIC_XML))
        if args.synthetic
        else args.dump.open("rb")
    )
    with source:
        _run(args, source)


def _run(args: argparse.Namespace, source: BinaryIO) -> None:
    """Run the benchmark with the input already open.

    :param args: Validated command-line options.
    :param source: Open compressed input.
    """
    if args.output_dir is None:
        output_dir = OUTPUT_DIR.resolve()
        if not output_dir.is_relative_to(WORKTREE.resolve()):
            raise RuntimeError("Output directory must be inside the worktree")
        output_dir.mkdir(parents=True, exist_ok=True)
    else:
        parent = args.output_dir.parent.resolve(strict=True)
        if not parent.is_relative_to(WORKTREE.resolve()):
            raise RuntimeError("Output directory must be inside the worktree")
        output_dir = parent / args.output_dir.name
        output_dir.mkdir(mode=0o700)
    _check_space(output_dir)
    output = output_dir / f"release-benchmark-{uuid.uuid4().hex}.sqlite3"
    fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    print(f"Output database: {output}", flush=True)
    started = time.perf_counter()
    with sqlite3.connect(output) as db:
        db.execute("PRAGMA journal_mode = MEMORY")
        db.execute("PRAGMA temp_store = MEMORY")
        db.executescript(SCHEMA)
        start = time.perf_counter()
        scanned, count, compressed_bytes = _load(
            db,
            source,
            2 if args.synthetic else args.limit,
            args.skip,
            lambda: _check_space(output_dir),
        )
        load_seconds = time.perf_counter() - start
        start = time.perf_counter()
        _make_indexes(db, output_dir)
        index_seconds = time.perf_counter() - start
        if args.synthetic:
            _verify_synthetic(db)
        counts = {
            table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in ("releases", "tracks", "credits", "labels")
        }
        counts["nested_tracks"] = db.execute(
            "SELECT count(*) FROM tracks WHERE parent_id IS NOT NULL"
        ).fetchone()[0]
        counts["release_credits"] = db.execute(
            "SELECT count(*) FROM credits WHERE track_id IS NULL"
        ).fetchone()[0]
        counts["track_credits"] = db.execute(
            "SELECT count(*) FROM credits WHERE track_id IS NOT NULL"
        ).fetchone()[0]
        counts["genres"] = db.execute(
            "SELECT count(*) FROM labels WHERE kind = 'genres'"
        ).fetchone()[0]
        counts["styles"] = db.execute(
            "SELECT count(*) FROM labels WHERE kind = 'styles'"
        ).fetchone()[0]
        counts["releases_with_positive_master"] = db.execute(
            "SELECT count(*) FROM releases WHERE master_id > 0"
        ).fetchone()[0]
        counts["releases_with_zero_master"] = db.execute(
            "SELECT count(*) FROM releases WHERE master_id = 0"
        ).fetchone()[0]
        queries = _measure_queries(db)
    print(
        json.dumps(
            {
                "synthetic_verified": args.synthetic,
                "release_limit": 2 if args.synthetic else args.limit,
                "releases_skipped_requested": args.skip,
                "releases_scanned": scanned,
                "releases_indexed": count,
                "compressed_bytes_read_with_readahead": compressed_bytes,
                "load_seconds": load_seconds,
                "index_seconds": index_seconds,
                "total_seconds_including_counts_and_queries": time.perf_counter()
                - started,
                "database_bytes": output.stat().st_size,
                "free_bytes_after": shutil.disk_usage(output_dir).free,
                "counts": counts,
                "queries": queries,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
