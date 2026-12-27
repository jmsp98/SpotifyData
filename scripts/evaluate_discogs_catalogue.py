"""Estimate how a local Discogs catalogue would tag listening history.

Reads the history export, an optional legacy lookup and a built catalogue, all
read-only. Prints aggregate counts only, plus genre names with their song and
minute totals: no artist, track or album names, no years, and no files are
written.

Artist identity for each distinct artist name:

1. If the catalogue has a ``catalogue_artist_seeds`` table and the exact
   stripped name is in it, the name resolves to that artist ID. Its
    direct ``artist_aliases`` links are read in both directions, and the
    resulting IDs are passed to ``search_tracks``.
2. Otherwise the name is searched as written, with no identity restriction.

Evidence rules for each distinct artist and track pair. Candidates are searched
once per pair and reused for every album the pair was played under:

1. Candidates come from ``search_tracks``, which already requires a primary
   artist credit for a track, joint credit, or an approved featured role.
2. Candidates with a primary credit outrank featured-only ones.
3. A candidate whose release title matches the listening album (same key from
   ``title_key``) outranks one that does not. Album matches count only with
   primary credit support.
4. Dedicated releases outrank compilations.
5. Per listening album, the top tier is taken and genres common to every
   candidate in that tier are used. Disagreement is reported as a conflict and
   no genre is assigned.
6. When the artist was found by name search (not by seed ID), the top tier must
   resolve to one artist identity. Competing non-empty sets of matched artist
    IDs are reported as ambiguous and receive no credit. Album evidence can
    narrow the top tier before this check.

A pair's summary status is tagged if any of its albums is tagged. Otherwise it
is the most informative status across its albums.
"""

import argparse
import json
import sqlite3
import sys
import time
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.pipeline.constants import MAX_PLAY_MS
from src.pipeline.discogs_artist_estimates import load_artist_genre_estimates
from src.pipeline.discogs_catalogue_search import search_tracks, title_key
from src.pipeline.discogs_evaluation_matching import evaluation_candidates
from src.pipeline.discogs_evaluation_ranking import rank_release_genres
from src.pipeline.loader import Loader

_SEARCH_LIMIT = 50
_PRIMARY_EVIDENCE = frozenset(
    {"artist_name", "variation_match", "joint_credit", "artist_identity"}
)
_MS_PER_MINUTE = 60_000

_STATUS_TAGGED = "tagged"
_STATUS_CONFLICT = "conflict"
_STATUS_AMBIGUOUS = "ambiguous_identity"
_STATUS_NO_GENRE = "no_genre_evidence"
_STATUS_NO_PRIMARY = "no_primary_evidence"
_STATUS_NO_CANDIDATE = "no_candidate"

_STATUS_PRIORITY = (
    _STATUS_TAGGED,
    _STATUS_CONFLICT,
    _STATUS_AMBIGUOUS,
    _STATUS_NO_GENRE,
    _STATUS_NO_PRIMARY,
    _STATUS_NO_CANDIDATE,
)


@dataclass(frozen=True)
class _Resolution:
    """Outcome of catalogue evidence for one artist, track and listening album.

    :param status: One of the ``_STATUS_*`` codes.
    :param genres: Broad genres assigned when the status is tagged, else empty.
    :param album_matched: True when the decisive candidates matched the album.
    """

    status: str
    genres: frozenset[str]
    album_matched: bool


def _valid_text(value: Any) -> str | None:
    """Return the text if it is a non-blank string, else None.

    :param value: Raw history field.
    :return: The original string, or None when missing or blank.
    """
    if isinstance(value, str) and value.strip():
        return value
    return None


def _valid_minutes(value: Any) -> float | None:
    """Return the played minutes if the duration is a valid positive play.

    Booleans, non-finite values, non-positive values and overlong plays are
    rejected, matching the dashboard's overlong exclusion.

    :param value: Raw ``ms_played`` field.
    :return: Minutes as a float, or None when the play is not valid.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    if not 0 < value <= MAX_PLAY_MS:
        return None
    return value / _MS_PER_MINUTE


def _aggregate(
    records: list[dict[str, Any]],
) -> dict[tuple[str, str, str | None], list[float]]:
    """Aggregate valid plays by raw artist, track and album.

    :param records: Raw history records as loaded from the export.
    :return: Mapping of (artist, track, album) to ``[events, minutes]``. The
        album is None when the export has no album name.
    """
    rows: dict[tuple[str, str, str | None], list[float]] = {}
    for record in records:
        artist = _valid_text(record.get("master_metadata_album_artist_name"))
        track = _valid_text(record.get("master_metadata_track_name"))
        minutes = _valid_minutes(record.get("ms_played"))
        if artist is None or track is None or minutes is None:
            continue
        album = _valid_text(record.get("master_metadata_album_album_name"))
        row = rows.setdefault((artist, track, album), [0, 0.0])
        row[0] += 1
        row[1] += minutes
    return rows


def _read_lookup(path: Path) -> dict[tuple[str, str], frozenset[str]]:
    """Read a legacy or current Discogs lookup, keyed by raw album and artist.

    The ``year`` field is ignored entirely. Lookups written before it existed
    are accepted unchanged.

    :param path: Lookup JSON file, a top-level array of records.
    :return: Mapping of (album, artist) to the genres recorded for it.
    :raises ValueError: If the structure is not a list of valid records.
    """
    with path.open(encoding="utf-8") as stream:
        records = json.load(stream)
    if not isinstance(records, list):
        raise ValueError("Lookup must be a JSON array")
    lookup: dict[tuple[str, str], frozenset[str]] = {}
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("Lookup records must be JSON objects")
        album = record.get("albumName")
        artist = record.get("artistName")
        genres = record.get("genres") or []
        if not isinstance(album, str) or not isinstance(artist, str):
            raise ValueError("Lookup records need string albumName and artistName")
        if not isinstance(genres, list) or not all(
            isinstance(genre, str) for genre in genres
        ):
            raise ValueError("Lookup genres must be a list of strings")
        lookup[(album, artist)] = frozenset(
            genre.strip() for genre in genres if genre.strip()
        )
    return lookup


def _has_table(db: sqlite3.Connection, name: str) -> bool:
    """Say whether the catalogue database has a table of the given name.

    :param db: Open catalogue connection.
    :param name: Table name to look for.
    :return: True when the table exists.
    """
    row = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone()
    return row is not None


def _read_seeds(db: sqlite3.Connection) -> dict[str, int] | None:
    """Read the exact name to artist ID seeds, if the catalogue provides them.

    :param db: Open catalogue connection.
    :return: Mapping of name to artist ID, or None when the table is absent.
    """
    if not _has_table(db, "catalogue_artist_seeds"):
        return None
    rows = db.execute("SELECT name, artist_id FROM catalogue_artist_seeds").fetchall()
    return {str(name): int(artist_id) for name, artist_id in rows}


def _read_alias_graph(db: sqlite3.Connection) -> dict[int, set[int]]:
    """Read the alias links as an undirected graph between artist IDs.

    :param db: Open catalogue connection.
    :return: Mapping of artist ID to linked IDs in either direction. Empty when
        the ``artist_aliases`` table is absent.
    """
    graph: dict[int, set[int]] = defaultdict(set)
    if not _has_table(db, "artist_aliases"):
        return graph
    for artist_id, alias_id in db.execute(
        "SELECT artist_id, alias_id FROM artist_aliases"
    ):
        graph[int(artist_id)].add(int(alias_id))
        graph[int(alias_id)].add(int(artist_id))
    return graph


def _is_compilation(formats: list[Any]) -> bool:
    """Say whether a release's formats mark it as a compilation.

    :param formats: Parsed ``formats`` list from the catalogue.
    :return: True when any format description says "Compilation".
    """
    for item in formats:
        if not isinstance(item, dict):
            continue
        for description in item.get("descriptions") or []:
            if isinstance(description, str) and "compilation" in description.casefold():
                return True
    return False


def _album_key(album: str | None) -> str | None:
    """Return the comparison key of a listening album, if it has one.

    :param album: Raw album name from the history, or None.
    :return: The ``title_key`` of the album, or None when absent or empty.
    """
    if album is None:
        return None
    return title_key(album) or None


def _choose(
    candidates: list[dict[str, Any]], album_key: str | None, name_search: bool
) -> _Resolution:
    """Choose the broad genres for one listening album from shared candidates.

    :param candidates: Candidates from ``search_tracks`` for the artist and track.
    :param album_key: ``title_key`` of the listening album, or None.
    :param name_search: True when the artist was found by name, not by seed ID.
    :return: The resolution outcome for this album.
    """
    if not candidates:
        return _Resolution(_STATUS_NO_CANDIDATE, frozenset(), False)

    scored = []
    for candidate in candidates:
        release = candidate["release"]
        supported = bool(_PRIMARY_EVIDENCE & set(candidate["evidence"]))
        album_match = (
            supported
            and album_key is not None
            and title_key(release["title"] or "") == album_key
        )
        dedicated = not _is_compilation(release["formats"])
        scored.append(((album_match, supported, dedicated), candidate))

    best = max(key for key, _ in scored)
    if not best[1]:
        return _Resolution(_STATUS_NO_PRIMARY, frozenset(), False)
    album_matched = best[0]
    top = [candidate for key, candidate in scored if key == best]

    identities = {
        frozenset(c["matched_artist_ids"]) for c in top if c["matched_artist_ids"]
    }
    if name_search and len(identities) > 1:
        return _Resolution(_STATUS_AMBIGUOUS, frozenset(), album_matched)

    genre_sets = [frozenset(c["release"]["genres"]) for c in top]
    common = frozenset.intersection(*genre_sets)
    if common:
        return _Resolution(_STATUS_TAGGED, common, album_matched)
    if not any(genre_sets):
        return _Resolution(_STATUS_NO_GENRE, frozenset(), album_matched)
    return _Resolution(_STATUS_CONFLICT, frozenset(), album_matched)


def _resolve_pair(
    db: sqlite3.Connection,
    artist: str,
    track: str,
    identity: set[int] | None,
    albums: set[str | None],
) -> dict[str | None, _Resolution]:
    """Search once for an artist and track, then resolve each listening album.

    :param db: Open read-only catalogue connection.
    :param artist: Raw artist name from the history.
    :param track: Raw track name from the history.
    :param identity: Artist IDs from seeds and aliases, or None for name search.
    :param albums: Every listening album the pair was played under, or None.
    :return: Mapping of listening album (or None) to its resolution.
    """
    candidates = search_tracks(
        db, track, artist, limit=_SEARCH_LIMIT, artist_ids=identity
    )
    return {
        album: _choose(candidates, _album_key(album), identity is None)
        for album in albums
    }


def _pair_status(resolutions: dict[str | None, _Resolution]) -> str:
    """Summarise the per-album outcomes of one artist and track pair.

    :param resolutions: Resolution for each listening album of the pair.
    :return: ``tagged`` if any album is tagged, else the most informative status.
    """
    statuses = {resolution.status for resolution in resolutions.values()}
    for status in _STATUS_PRIORITY:
        if status in statuses:
            return status
    return _STATUS_NO_CANDIDATE


def _round_minutes(minutes: float) -> float:
    """Round minutes for display without changing the underlying sums.

    :param minutes: Exact minutes.
    :return: Minutes rounded to two decimal places.
    """
    return round(minutes, 2)


def _stage_totals(
    rows: dict[tuple[str, str, str | None], list[float]],
    tagged: dict[tuple[str, str, str | None], bool],
    album_tagged: dict[tuple[str, str], bool],
) -> dict[str, Any]:
    """Count untagged events, minutes and albums for one stage.

    :param rows: Aggregated plays keyed by (artist, track, album).
    :param tagged: Whether each row is tagged at this stage.
    :param album_tagged: Whether any play of each album is tagged at this stage.
    :return: Untagged events, minutes and album counts.
    """
    events = 0
    minutes = 0.0
    for key, (count, row_minutes) in rows.items():
        if not tagged[key]:
            events += int(count)
            minutes += row_minutes
    albums = {
        (album, artist)
        for (artist, _track, album) in rows
        if album is not None and not album_tagged[(album, artist)]
    }
    return {
        "untagged_events": events,
        "untagged_minutes": _round_minutes(minutes),
        "untagged_albums": len(albums),
    }


def _estimate_summary(
    rows: dict[tuple[str, str, str | None], list[float]],
    supported: set[tuple[str, str, str | None]],
    estimated: set[tuple[str, str, str | None]],
    total_songs: int,
) -> dict[str, Any]:
    """Summarise artist-estimate gains beyond evidence-backed songs.

    :param rows: Aggregated plays keyed by (artist, track, album).
    :param supported: Contexts with song-level genre evidence.
    :param estimated: Contexts tagged only by an artist estimate; disjoint from
        ``supported``.
    :param total_songs: Distinct artist-track pairs in the history.
    :return: The ``artist_estimates`` summary block.
    """
    supported_songs = {key[:2] for key in supported}
    estimated_songs = {key[:2] for key in estimated} - supported_songs
    return {
        "additional_songs": len(estimated_songs),
        "additional_minutes": _round_minutes(sum(rows[key][1] for key in estimated)),
        "combined_songs": len(supported_songs) + len(estimated_songs),
        "combined_minutes": _round_minutes(
            sum(rows[key][1] for key in supported | estimated)
        ),
        "remaining_songs": total_songs - len(supported_songs) - len(estimated_songs),
    }


def evaluate(
    history_dir: Path,
    catalogue: Path,
    lookup: Path | None = None,
    *,
    progress: bool = False,
    improved: bool = False,
    song_families: bool = False,
    decisions_out: Path | None = None,
    compare_decisions: Path | None = None,
) -> dict[str, Any]:
    """Evaluate catalogue tagging coverage over a listening history.

    :param history_dir: Folder containing ``Streaming_History_Audio_*.json`` files.
    :param catalogue: Built SQLite Discogs catalogue, opened read-only.
    :param lookup: Optional existing lookup JSON used as the "before" tagging.
    :param progress: Report aggregate progress to stderr.
    :param improved: Use the experimental matching, ranking and artist fallback.
    :param song_families: Fill only empty contexts with the song-family refinement.
    :param decisions_out: Optional new private file for per-context decisions.
    :param compare_decisions: Optional frozen decisions for aggregate regression counts.
    :return: Aggregate counts and genre totals, with no artist, track or album
        names, years or identifiers.
    """
    improved = improved or song_families
    if progress:
        print("Loading listening history and baseline.", file=sys.stderr, flush=True)
    records = Loader(history_dir).load().raw_records or []
    rows = _aggregate(records)
    lookup_map = _read_lookup(lookup) if lookup is not None else {}

    pair_albums: dict[tuple[str, str], set[str | None]] = defaultdict(set)
    for artist, track, album in rows:
        pair_albums[(artist, track)].add(album)

    resolutions: dict[tuple[str, str], dict[str | None, _Resolution]] = {}
    uri = catalogue.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        if progress:
            print("Loading catalogue artist identities.", file=sys.stderr, flush=True)
        seeds = _read_seeds(db)
        graph = _read_alias_graph(db)
        total = len(pair_albums)
        started = last_report = time.monotonic()
        if progress:
            print(
                f"Checking {total:,} artist-track pairs.", file=sys.stderr, flush=True
            )
        for checked, ((artist, track), albums) in enumerate(pair_albums.items(), 1):
            identity = None
            if seeds is not None and artist.strip() in seeds:
                seed = seeds[artist.strip()]
                # Import the whole alias network, but require a direct link as match evidence.
                identity = {seed} | graph.get(seed, set())
            if improved:
                candidates = evaluation_candidates(db, track, artist, identity, albums)
                resolutions[(artist, track)] = {
                    album: _Resolution(
                        *rank_release_genres(
                            candidates, album, artist, name_search=identity is None
                        )
                    )
                    for album in albums
                }
            else:
                resolutions[(artist, track)] = _resolve_pair(
                    db, artist, track, identity, albums
                )
            if progress:
                now = time.monotonic()
                if checked == total or now - last_report >= 20:
                    print(
                        f"Checked {checked:,}/{total:,} pairs "
                        f"({checked / total:.1%}, {now - started:.0f}s elapsed).",
                        file=sys.stderr,
                        flush=True,
                    )
                    last_report = now
        estimates = {}
        if improved and seeds:
            if progress:
                print(
                    "Estimating genres from dedicated artist releases.",
                    file=sys.stderr,
                    flush=True,
                )
            estimate_ids = {
                seeds[artist.strip()]
                for (artist, track), outcomes in resolutions.items()
                if artist.strip() in seeds
                and _pair_status(outcomes) == _STATUS_NO_CANDIDATE
            }
            estimates = load_artist_genre_estimates(db, estimate_ids)

    if progress:
        print("Summarising genre coverage.", file=sys.stderr, flush=True)
    tagged_before: dict[tuple[str, str, str | None], bool] = {}
    tagged_after: dict[tuple[str, str, str | None], bool] = {}
    album_before: dict[tuple[str, str], bool] = defaultdict(bool)
    album_after: dict[tuple[str, str], bool] = defaultdict(bool)
    genres_by_row: dict[tuple[str, str, str | None], frozenset[str]] = {}
    estimated_rows = {}
    for key in rows:
        artist, track, album = key
        lookup_genres = lookup_map.get((album, artist)) if album is not None else None
        before = bool(lookup_genres)
        resolution = resolutions[(artist, track)][album]
        catalogue_tagged = resolution.status == _STATUS_TAGGED
        after = before or catalogue_tagged
        tagged_before[key] = before
        tagged_after[key] = after
        if before:
            genres_by_row[key] = lookup_genres or frozenset()
        elif catalogue_tagged:
            genres_by_row[key] = resolution.genres
        else:
            genres_by_row[key] = frozenset()
        if album is not None:
            album_before[(album, artist)] |= before
            album_after[(album, artist)] |= after
        # Song-family mode leaves artist estimates to the refinement, which tries
        # sibling-version evidence first and gates the fallback itself.
        if (
            not after
            and not song_families
            and resolution.status == _STATUS_NO_CANDIDATE
            and seeds
        ):
            genre = estimates.get(seeds.get(artist.strip()))
            if (
                genre is not None
                and _pair_status(resolutions[(artist, track)]) == _STATUS_NO_CANDIDATE
            ):
                estimated_rows[key] = genre

    pair_status = {pair: _pair_status(res) for pair, res in resolutions.items()}
    statuses = defaultdict(int)
    for status in pair_status.values():
        statuses[status] += 1
    album_matched = sum(
        1 for res in resolutions.values() if any(r.album_matched for r in res.values())
    )

    genre_songs: dict[str, set[tuple[str, str]]] = defaultdict(set)
    genre_minutes: dict[str, float] = defaultdict(float)
    for key, genres in genres_by_row.items():
        artist, track, _album = key
        for genre in genres:
            genre_songs[genre].add((artist, track))
            genre_minutes[genre] += rows[key][1]

    total_events = sum(int(count) for count, _ in rows.values())
    total_minutes = sum(minutes for _, minutes in rows.values())
    distinct_albums = {(album, artist) for (artist, _, album) in rows if album}
    summary = {
        "history": {
            "eligible_events": total_events,
            "eligible_minutes": _round_minutes(total_minutes),
            "distinct_songs": len(resolutions),
            "distinct_albums": len(distinct_albums),
        },
        "lookup": {
            "provided": lookup is not None,
            "records": len(lookup_map),
        },
        "catalogue": {
            "songs_with_candidates": len(resolutions) - statuses[_STATUS_NO_CANDIDATE],
            "songs_tagged": statuses[_STATUS_TAGGED],
            "songs_conflicting": statuses[_STATUS_CONFLICT],
            "songs_ambiguous_identity": statuses[_STATUS_AMBIGUOUS],
            "songs_no_genre_evidence": statuses[_STATUS_NO_GENRE],
            "songs_no_primary_evidence": statuses[_STATUS_NO_PRIMARY],
            "songs_no_candidate": statuses[_STATUS_NO_CANDIDATE],
            "songs_resolved_by_album_match": album_matched,
        },
        "untagged": {
            "before": _stage_totals(rows, tagged_before, album_before),
            "after": _stage_totals(rows, tagged_after, album_after),
        },
        "genre_coverage": {
            "songs_before": len(
                {key[:2] for key, tagged in tagged_before.items() if tagged}
            ),
            "songs_after": len(
                {key[:2] for key, tagged in tagged_after.items() if tagged}
            ),
            "minutes_before": _round_minutes(
                sum(rows[key][1] for key, tagged in tagged_before.items() if tagged)
            ),
            "minutes_after": _round_minutes(
                sum(rows[key][1] for key, tagged in tagged_after.items() if tagged)
            ),
        },
        "baseline": {
            "songs": len(resolutions),
            "events": total_events,
            "minutes": _round_minutes(total_minutes),
            "genres": {
                genre: {
                    "songs": len(genre_songs[genre]),
                    "minutes": _round_minutes(genre_minutes[genre]),
                }
                for genre in sorted(genre_songs)
            },
        },
    }
    if improved and not song_families:
        summary["artist_estimates"] = _estimate_summary(
            rows,
            {key for key, tagged in tagged_after.items() if tagged},
            set(estimated_rows),
            len(resolutions),
        )
    if decisions_out is not None or song_families or compare_decisions is not None:
        decisions = []
        for (artist, track, album), (events, minutes) in rows.items():
            key = (artist, track, album)
            genre = estimated_rows.get(key)
            source = (
                "lookup"
                if tagged_before[key]
                else (
                    "track"
                    if tagged_after[key]
                    else "artist_estimate" if genre else None
                )
            )
            decisions.append(
                {
                    "artist": artist,
                    "track": track,
                    "album": album,
                    "events": int(events),
                    "minutes": minutes,
                    "genres": [genre] if genre else sorted(genres_by_row[key]),
                    "source": source,
                    "status": resolutions[(artist, track)][album].status,
                }
            )
        if song_families:
            from scripts.refine_discogs_genres import refine

            with closing(sqlite3.connect(uri, uri=True)) as db:
                summary["refinement"] = refine(
                    db,
                    decisions,
                    estimate_pairs={
                        pair
                        for pair, albums in resolutions.items()
                        if _pair_status(albums) == _STATUS_NO_CANDIDATE
                    },
                )
            summary["artist_estimates"] = _estimate_summary(
                rows,
                {
                    (row["artist"], row["track"], row["album"])
                    for row in decisions
                    if row["genres"] and row["source"] != "artist_estimate"
                },
                {
                    (row["artist"], row["track"], row["album"])
                    for row in decisions
                    if row["source"] == "artist_estimate"
                },
                len(resolutions),
            )
        if compare_decisions is not None:
            with compare_decisions.open(encoding="utf-8") as stream:
                frozen = json.load(stream)
            if (
                frozen.get("schema") != 1
                or frozen["summary"]["history"] != summary["history"]
            ):
                raise ValueError(
                    "Frozen decisions must describe the same listening history."
                )
            current = {(r["artist"], r["track"], r["album"]): r for r in decisions}
            previous = {
                (r["artist"], r["track"], r["album"]): r for r in frozen["decisions"]
            }
            if current.keys() != previous.keys():
                raise ValueError(
                    "Frozen decisions do not have the same album contexts."
                )
            lost = changed = added = source_changed = 0
            for key, old in previous.items():
                new = current[key]
                if new["events"] != old["events"] or new["minutes"] != old["minutes"]:
                    raise ValueError(
                        "Frozen decisions do not have the same context totals."
                    )
                if old["genres"]:
                    if not new["genres"]:
                        lost += 1
                    elif set(new["genres"]) != set(old["genres"]):
                        changed += 1
                    elif new["source"] != old["source"]:
                        source_changed += 1
                elif new["genres"]:
                    added += 1
            summary["comparison"] = {
                "lost_contexts": lost,
                "changed_genre_contexts": changed,
                "changed_source_only_contexts": source_changed,
                "added_contexts": added,
            }
        if decisions_out is not None:
            with decisions_out.open("x", encoding="utf-8") as stream:
                json.dump(
                    {"schema": 1, "summary": summary, "decisions": decisions}, stream
                )
    return summary


def main(argv: list[str] | None = None) -> int:
    """Run the evaluation and print aggregate counts as JSON.

    :param argv: Command-line arguments, or None to use ``sys.argv``.
    :return: Process exit status; 2 when an input is missing or invalid.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--history",
        type=Path,
        required=True,
        help="Folder containing the Streaming_History_Audio_*.json files.",
    )
    parser.add_argument(
        "--catalogue",
        type=Path,
        required=True,
        help="Built SQLite Discogs catalogue (opened read-only).",
    )
    parser.add_argument(
        "--lookup",
        type=Path,
        help="Optional existing Discogs lookup JSON; read-only.",
    )
    parser.add_argument(
        "--progress", action="store_true", help="Report aggregate progress to stderr."
    )
    parser.add_argument(
        "--improved",
        action="store_true",
        help="Evaluate improved matches and separate artist estimates.",
    )
    parser.add_argument(
        "--song-families",
        action="store_true",
        help="Recompute improved matching, then refine only empty contexts.",
    )
    parser.add_argument(
        "--compare-decisions",
        type=Path,
        help="Compare the independently computed results with private frozen decisions.",
    )
    parser.add_argument(
        "--decisions-out",
        type=Path,
        help="Write private per-context decisions to a new local JSON file.",
    )
    args = parser.parse_args(argv)
    if args.decisions_out is not None and args.decisions_out.exists():
        parser.error("--decisions-out must be a new file")
    if not args.catalogue.is_file():
        print(f"Catalogue not found: {args.catalogue}", file=sys.stderr)
        return 2
    if args.lookup is not None and not args.lookup.is_file():
        print("Lookup file not found.", file=sys.stderr)
        return 2
    try:
        summary = evaluate(
            args.history,
            args.catalogue,
            args.lookup,
            progress=args.progress,
            improved=args.improved,
            song_families=args.song_families,
            decisions_out=args.decisions_out,
            compare_decisions=args.compare_decisions,
        )
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"Evaluation failed: {type(error).__name__}", file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
