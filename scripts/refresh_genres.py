"""Refresh the private genre snapshot, or offer a refresh before dashboard launch."""

import argparse
import fcntl
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET
import zlib
from contextlib import closing
from pathlib import Path
from typing import Any

import pandas as pd

from scripts import import_discogs
from scripts.evaluate_discogs_catalogue import (
    _aggregate,
    _read_alias_graph,
    _read_seeds,
)
from scripts.refine_discogs_genres import refine
from src.pipeline.constants import MIN_PLAY_MS
from src.pipeline.discogs_enrichment import DUMP_DIR, GENRE_SNAPSHOT, LOOKUP
from src.pipeline.discogs_evaluation_matching import evaluation_candidates
from src.pipeline.discogs_evaluation_ranking import (
    STATUS_NO_CANDIDATE,
    STATUS_TAGGED,
    rank_release_genres,
)
from src.pipeline.discogs_lookup import (
    build_discogs_lookup,
    decode_discogs_lookup,
    read_discogs_lookup,
)
from src.pipeline.discogs_scope import listening_scope_inputs
from src.pipeline.genre_snapshot import decode_genre_snapshot
from src.pipeline.loader import DATA_DIR, Loader
from src.pipeline.sources import SourceChangedError, compute_source_hash


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _matcher_revision() -> str:
    """Detect matching changes independently of the catalogue schema version."""
    root = Path(__file__).resolve().parents[1]
    paths = [
        root / "scripts" / name
        for name in (
            "evaluate_discogs_catalogue.py",
            "refine_discogs_genres.py",
            "refresh_genres.py",
        )
    ]
    paths += [
        root / "src/pipeline" / f"discogs_{name}.py"
        for name in (
            "catalogue_search",
            "evaluation_matching",
            "evaluation_ranking",
            "genre_fallback",
            "artist_estimates",
        )
    ]
    return _digest([hashlib.sha256(path.read_bytes()).hexdigest() for path in paths])


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return None


def _publish(path: Path, payload: Any) -> None:
    """Atomically replace a private file only after the new contents are durable."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}-",
            delete=False,
        ) as stream:
            temp = Path(stream.name)
            json.dump(payload, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def _key(row: dict) -> tuple[str, str, str | None]:
    album = row["album"]
    return row["artist"], row["track"], album if album and album.strip() else None


def _catalogue_revision(path: Path) -> dict | None:
    """Read the import signature without treating a busy catalogue as absent."""
    if not path.exists():
        return None
    try:
        with closing(import_discogs._read_only(path)) as db:
            row = db.execute("SELECT signature FROM catalogue_snapshot").fetchone()
            revision = json.loads(row[0]) if row else None
            if isinstance(revision, dict):
                return revision
    except (sqlite3.Error, ValueError, TypeError) as error:
        raise ValueError("Could not read the existing Discogs catalogue") from error
    return None


def _file_revision(path: Path) -> tuple[int, int, int, int]:
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


def _coverage(rows: list[dict], qualifying: dict) -> None:
    tagged = [row for row in rows if row["genres"]]
    for label, covered, total in (
        (
            "Songs",
            len({_key(row)[:2] for row in tagged}),
            len({_key(row)[:2] for row in rows}),
        ),
        (
            "Plays",
            sum(qualifying.get(_key(row), 0) for row in tagged),
            sum(qualifying.values()),
        ),
        (
            "Listening minutes",
            sum(row["minutes"] for row in tagged),
            sum(row["minutes"] for row in rows),
        ),
    ):
        share = f" ({covered / total:.1%})" if total else ""
        print(
            f"{label}: {covered:,.2f} / {total:,.2f}{share}"
            if label == "Listening minutes"
            else f"{label}: {covered:,} / {total:,}{share}"
        )


def _confirm(message: str) -> bool:
    if not sys.stdin.isatty():
        return False
    try:
        return input(message).strip().casefold() in {"y", "yes"}
    except EOFError:
        return False


def _classify(db: sqlite3.Connection, pending: list[dict]) -> None:
    """Try the evaluator's exact release ranking before estimating genres."""
    seeds = _read_seeds(db) or {}
    aliases = _read_alias_graph(db)
    pairs: dict[tuple[str, str], list[dict]] = {}
    estimate_pairs = set()
    for row in pending:
        pairs.setdefault(_key(row)[:2], []).append(row)
    print(f"Looking up Discogs releases for {len(pairs):,} songs.", flush=True)
    for index, ((artist, track), contexts) in enumerate(pairs.items(), 1):
        seed = seeds.get(artist.strip())
        identity = {seed} | aliases.get(seed, set()) if seed is not None else None
        albums = {row["album"] for row in contexts}
        candidates = evaluation_candidates(db, track, artist, identity, albums)
        statuses = set()
        for row in contexts:
            status, genres, _ = rank_release_genres(
                candidates, row["album"], artist, name_search=identity is None
            )
            if status == STATUS_TAGGED and genres:
                row.update(genres=sorted(genres), source="track")
            statuses.add(status)
        if statuses == {STATUS_NO_CANDIDATE}:
            estimate_pairs.add((artist, track))
        if index % 100 == 0 or index == len(pairs):
            print(f"Searched releases for {index:,}/{len(pairs):,} songs.", flush=True)
    if any(not row["genres"] for row in pending):
        refine(db, pending, estimate_pairs=estimate_pairs)


def _stage_album_lookup(dump: Path, albums: list[tuple[str, str]], saved: dict) -> dict:
    """Build album metadata privately, retaining existing broad classifications."""
    with tempfile.TemporaryDirectory(dir=LOOKUP.parent) as directory:
        candidate = Path(directory) / LOOKUP.name
        build_discogs_lookup(
            dump, pd.DataFrame(albums, columns=["albumName", "artistName"]), candidate
        )
        updated = read_discogs_lookup(candidate)
    for key, metadata in updated.items():
        for field in ("genres", "styles"):
            if existing := saved.get(key, {}).get(field):
                metadata[field] = existing
    return saved | updated


def _workflow(args: argparse.Namespace, staged: list[Path]) -> int:
    """Plan the refresh against current inputs and publish only after success."""
    snapshot = _read_json(args.snapshot)
    previous = {}
    if snapshot is not None or args.snapshot.exists():
        decode_genre_snapshot(snapshot)
        previous = {_key(row): row for row in snapshot["decisions"]}
    elif args.seed is not None:
        seed = _read_json(args.seed)
        decode_genre_snapshot(seed)
        previous = {_key(row): row for row in seed["decisions"] if row["genres"]}
    base_catalogue = args.catalogue
    generation = (snapshot or {}).get("catalogue_generation")
    if generation is not None:
        if (
            not isinstance(generation, str)
            or uuid.UUID(hex=generation).hex != generation
        ):
            raise ValueError("Invalid saved catalogue generation")
        args.catalogue = base_catalogue.with_name(
            f"{base_catalogue.stem}.{generation}{base_catalogue.suffix}"
        )
    previous_catalogue = args.catalogue
    catalogue = _catalogue_revision(args.catalogue)
    try:
        sources = import_discogs._sources(args.dump_dir)
        dump_revision = json.loads(import_discogs._signature(sources, None))
    except ValueError:
        sources, dump_revision = {}, None
    compatible = (
        catalogue is not None and catalogue.get("version") == import_discogs._VERSION
    )
    rebuild = (
        args.rebuild_scope
        or not compatible
        or (
            dump_revision is not None
            and catalogue.get("sources") != dump_revision["sources"]
        )
    )
    masters = sorted(args.dump_dir.glob("*masters.xml.gz"))
    master_dump = masters[-1] if masters else None
    master_revision = (
        [master_dump.name, *_file_revision(master_dump)] if master_dump else None
    )
    can_rebuild = "artists" in sources
    if rebuild and not can_rebuild:
        if sources or not args.on_launch:
            print(
                "To use release-based genres, put matching releases and artists dumps in data/discogs."
            )
        if not master_dump and not compatible:
            return 0 if args.on_launch else 1
        rebuild = False
    if not compatible:
        catalogue = None

    matcher = _matcher_revision()
    revision = _digest([matcher, catalogue])
    if (
        args.on_launch
        and not rebuild
        and snapshot
        and snapshot.get("revision") == revision
        and snapshot.get("master_revision") == master_revision
        and "album_lookup" in snapshot
        and not (snapshot.get("catalogue_out_of_scope") and can_rebuild)
    ):
        if snapshot.get("history_hash") == compute_source_hash(args.history):
            return 0

    loader = Loader(args.history).load()
    raw = loader.raw_records or []
    catalogue_out_of_scope = False
    if compatible and catalogue.get("scope") is not None and not rebuild:
        inputs = catalogue.get("scope_inputs")
        if inputs is None:
            # Older imports cannot prove which artists and titles they covered.
            catalogue_out_of_scope = True
        else:
            required = listening_scope_inputs(loader.raw_dataframe)
            catalogue_out_of_scope = not required.names.issubset(inputs["names"]) or (
                inputs["titles"] is not None
                and not required.title_keys.issubset(inputs["titles"])
            )
        rebuild = catalogue_out_of_scope and can_rebuild
        if catalogue_out_of_scope and not can_rebuild and not args.on_launch:
            print(
                "New listening may be outside the catalogue. Add matching Discogs dumps to rebuild it."
            )
    history = _aggregate(raw)
    qualifying = {
        key: int(value[0])
        for key, value in _aggregate(
            [
                row
                for row in raw
                if isinstance(row.get("ms_played"), (int, float))
                and row["ms_played"] >= MIN_PLAY_MS
            ]
        ).items()
    }
    album_keys = sorted({(album, artist) for artist, _, album in history if album})
    master_scope = _digest(album_keys)
    if snapshot is not None and "album_lookup" in snapshot:
        album_lookup = decode_discogs_lookup(snapshot["album_lookup"])
    else:
        try:
            album_lookup = read_discogs_lookup(LOOKUP)
        except (OSError, ValueError, KeyError, TypeError):
            album_lookup = {}
    refresh_masters = master_dump is not None and (
        (not album_lookup and "album_lookup" not in (snapshot or {}))
        or (snapshot or {}).get("master_revision") != master_revision
        or (snapshot or {}).get("master_scope") != master_scope
    )
    active = []
    pending = []
    for (artist, track, album), (events, minutes) in history.items():
        key = artist, track, album
        row = {
            **previous.get(key, {}),
            "artist": artist,
            "track": track,
            "album": album,
            "events": int(events),
            "minutes": minutes,
        }
        if not row.get("genres"):
            genres = album_lookup.get((album, artist), {}).get("genres") or []
            row.update(genres=genres, source="album_lookup" if genres else None)
        active.append(row)
        if not row["genres"] and (
            rebuild
            or compatible
            and not catalogue_out_of_scope
            and row.get("checked") != revision
        ):
            pending.append(row)

    dismissal = args.snapshot.with_name(args.snapshot.name + ".reminder")
    if args.on_launch:
        if not rebuild and not pending and not refresh_masters:
            return 0
        token = _digest(
            [
                rebuild,
                matcher,
                dump_revision,
                catalogue,
                # A scope change can require a rebuild even with no untagged rows.
                loader.source_hash if rebuild and not pending else None,
                master_revision,
                master_scope if refresh_masters else None,
                sorted((_key(row) for row in pending), key=repr),
            ]
        )
        try:
            dismissed = _read_json(dismissal)
        except ValueError:
            dismissed = None
        if dismissed == token:
            return 0
        if rebuild:
            print(
                "New Discogs data or a catalogue rebuild is needed. This can take a while."
            )
        elif pending:
            print(
                f"Genres can be refreshed for {len(pending):,} unclassified song and album combinations."
            )
        if refresh_masters:
            print("The Discogs album lookup can be refreshed for genres and styles.")
        print("You can also double-click refresh-genres.command later.")
        if not _confirm("Refresh genres before opening the dashboard? [y/N] "):
            _publish(dismissal, token)
            return 0

    if rebuild:
        if (
            not args.on_launch
            and not args.yes
            and not _confirm(
                "Building the Discogs catalogue may take a while. Continue? [y/N] "
            )
        ):
            print("Refresh skipped. Existing genres are unchanged.")
            return 0
        generation = uuid.uuid4().hex
        args.catalogue = base_catalogue.with_name(
            f"{base_catalogue.stem}.{generation}{base_catalogue.suffix}"
        )
        staged.append(args.catalogue)
        result = import_discogs.main(
            [
                "--history",
                str(args.history),
                "--dump-dir",
                str(args.dump_dir),
                "--output",
                str(args.catalogue),
                "--minimum-free-gib",
                str(args.minimum_free_gib),
                *(["--force"] if args.rebuild_scope else []),
            ]
        )
        if result:
            return result
        catalogue = _catalogue_revision(args.catalogue)
        if not catalogue or catalogue.get("sources") != dump_revision["sources"]:
            raise ValueError("The Discogs inputs changed. Try the refresh again.")
        revision = _digest([matcher, catalogue])

    if refresh_masters:
        print("Refreshing the Discogs album lookup for genres and styles.", flush=True)
        LOOKUP.parent.mkdir(parents=True, exist_ok=True)
        album_lookup = _stage_album_lookup(master_dump, album_keys, album_lookup)
        for row in active:
            key = row["album"], row["artist"]
            if not row["genres"] and (
                genres := album_lookup.get(key, {}).get("genres")
            ):
                row.update(genres=genres, source="album_lookup")
        pending = [row for row in pending if not row["genres"]]

    catalogue_stat = _file_revision(args.catalogue) if catalogue else None
    if pending:
        with closing(import_discogs._read_only(args.catalogue)) as db:
            _classify(db, pending)
        for row in pending:
            row["checked"] = revision
    else:
        print("Nothing new to classify.")
    if compute_source_hash(args.history) != loader.source_hash:
        raise SourceChangedError()
    if catalogue and (
        _file_revision(args.catalogue) != catalogue_stat
        or _catalogue_revision(args.catalogue) != catalogue
    ):
        raise ValueError("The catalogue changed during the refresh. Try again.")
    if (
        refresh_masters
        and [master_dump.name, *_file_revision(master_dump)] != master_revision
    ):
        raise ValueError("The masters dump changed during the refresh")
    for row in active:
        key = _key(row)
        if row["source"] == "album_lookup":
            # The separate album lookup is authoritative for these labels.
            if key in previous and previous[key]["source"] == "album_lookup":
                previous[key] = row
            continue
        previous[key] = row
    payload = {
        "schema": 1,
        "revision": revision,
        "history_hash": loader.source_hash,
        "master_revision": master_revision,
        "master_scope": master_scope,
        "catalogue_generation": generation,
        "catalogue_out_of_scope": catalogue_out_of_scope and not rebuild,
        "album_lookup": [
            {"albumName": album, "artistName": artist, **metadata}
            for (album, artist), metadata in sorted(album_lookup.items())
        ],
        "decisions": list(previous.values()),
    }
    decode_genre_snapshot(payload)
    decode_discogs_lookup(payload["album_lookup"])
    if snapshot != payload:
        _publish(args.snapshot, payload)
    staged.clear()
    if previous_catalogue not in (base_catalogue, args.catalogue):
        try:
            previous_catalogue.unlink(missing_ok=True)
        except OSError:
            print("The previous catalogue could not be removed.", file=sys.stderr)
    _coverage(active, qualifying)
    if any(not row["genres"] for row in active):
        print(
            "Some music is still unclassified. A listening-scoped catalogue may not contain all releases."
        )
    print("The dashboard will use these genres the next time it opens.")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run the shared workflow without overlapping another genre refresh."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--on-launch", action="store_true")
    parser.add_argument(
        "--yes", action="store_true", help="Allow a catalogue rebuild without a prompt."
    )
    parser.add_argument(
        "--rebuild-scope",
        action="store_true",
        help="Rescan for newly listened artists or titles.",
    )
    parser.add_argument("--history", type=Path, default=DATA_DIR)
    parser.add_argument("--dump-dir", type=Path, default=DUMP_DIR)
    parser.add_argument(
        "--catalogue", type=Path, default=DUMP_DIR / "discogs-listening.sqlite"
    )
    parser.add_argument("--snapshot", type=Path, default=GENRE_SNAPSHOT)
    parser.add_argument(
        "--seed",
        type=Path,
        help="Start from validated private decisions if no snapshot exists yet.",
    )
    parser.add_argument("--minimum-free-gib", type=int, default=10)
    args = parser.parse_args(argv)
    if args.on_launch and not sys.stdin.isatty():
        return 0
    try:
        args.snapshot.parent.mkdir(parents=True, exist_ok=True)
        lock = args.snapshot.with_name(args.snapshot.name + ".lock")
        with lock.open("a") as stream:
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print(
                    "A genre refresh is already running. Using the last saved genres."
                )
                return 0 if args.on_launch else 1
            staged: list[Path] = []
            try:
                return _workflow(args, staged)
            finally:
                for path in staged:
                    try:
                        # A cancellation just after publication must not delete its catalogue.
                        published = _read_json(args.snapshot) or {}
                        if (
                            published.get("catalogue_generation")
                            != path.stem.rsplit(".", 1)[-1]
                        ):
                            path.unlink(missing_ok=True)
                    except (OSError, ValueError):
                        print(
                            "An unpublished catalogue may remain on disk.",
                            file=sys.stderr,
                        )
    except KeyboardInterrupt:
        print("Genre refresh cancelled.", file=sys.stderr)
        return 130
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        RuntimeError,
        sqlite3.Error,
        ET.ParseError,
        zlib.error,
        EOFError,
        StopIteration,
    ) as error:
        print(
            f"Genre refresh stopped: {error}. Existing genres are unchanged.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
