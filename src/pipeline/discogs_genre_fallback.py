"""Conservative song-family evidence for unclassified listening contexts."""

import re
import sqlite3
from collections import defaultdict
from difflib import SequenceMatcher
from typing import Any

from src.pipeline.discogs_catalogue_search import (
    artist_key,
    search_tracks,
    song_key,
    song_title,
    title_key,
)
from src.pipeline.discogs_evaluation_matching import (
    _guests_verified,
    split_featured_title,
)
from src.pipeline.discogs_evaluation_ranking import (
    PRIMARY_EVIDENCE,
    _album_matches,
    _is_compilation,
    rank_release_genres,
)


def artist_identities(db: sqlite3.Connection, names: set[str]) -> dict[str, set[int]]:
    """Resolve requested profile names and ANVs in one catalogue scan."""
    if not names:
        return {}
    keys = {artist_key(name) for name in names}
    matches: dict[str, set[int]] = defaultdict(set)
    for ident, name in db.execute(
        "SELECT id, name FROM artists UNION ALL "
        "SELECT artists.id, value FROM artists, json_each(artists.name_variations)"
    ):
        key = artist_key(name)
        if key in keys:
            matches[key].add(ident)
    return {name: matches.get(artist_key(name), set()) for name in names}


def song_family_genres(
    db: sqlite3.Connection,
    artist: str,
    track: str,
    albums: set[str | None],
    identity: set[int] | None,
) -> tuple[dict[str | None, tuple[str, list[str]]], str]:
    """Return genres for missing contexts plus the most useful failure reason."""
    lead, artist_guests = split_featured_title(artist)
    title, title_guests = split_featured_title(track)
    base = song_title(title)
    guests = artist_guests + title_guests
    base_key = title_key(base)
    if not base_key:
        return {}, "no_title_key"
    exact_key = title_key(title)
    keys = {exact_key, base_key}
    # Prefix search is indexed. Do not expand very short or crowded prefixes.
    if len(base_key) >= 5:
        prefix = base_key[:-1] if len(base_key) >= 8 else base_key
        variants = db.execute(
            "SELECT DISTINCT title_key FROM tracks WHERE title_key >= ? AND title_key < ? LIMIT 33",
            (prefix, prefix + "\U0010ffff"),
        ).fetchall()
        if len(variants) <= 32:
            keys.update(row[0] for row in variants)
    words = base.split()
    if 3 <= len(words) <= 8:
        keys.update(
            title_key(" ".join(words[:i] + words[i + 1 :])) for i in range(len(words))
        )

    indexed = db.execute(
        "SELECT 1 FROM sqlite_master WHERE name = 'idx_tracks_song_key'"
    ).fetchone()
    queries = [(key, False) for key in sorted(keys)]
    if indexed:
        queries.insert(0, (title, True))
    found: dict[int, dict[str, Any]] = {}
    for query, family in queries:
        for candidate in search_tracks(
            db,
            query,
            lead,
            artist_ids=identity,
            limit=None,
            song_family=family,
            include_remixers=title != base,
        ):
            found.setdefault(candidate["track_id"], candidate)
    # A seed is a hint, not an override for a corroborated namesake recording.
    if identity and (guests or any(albums)):
        for candidate in search_tracks(
            db,
            title,
            lead,
            limit=None,
            song_family=bool(indexed),
            include_remixers=title != base,
        ):
            found.setdefault(candidate["track_id"], candidate)

    # A single's title can provide another spelling to check, never evidence by itself.
    master_anchors: dict[int, set[int]] = defaultdict(set)
    for candidate in tuple(found.values()):
        if (
            song_key(candidate["version"]) != base_key
            or not _is_single_lead(candidate)
            or not PRIMARY_EVIDENCE.intersection(candidate["evidence"])
            or (guests and not _guests_verified(candidate, guests))
        ):
            continue
        master_anchors[candidate["master_id"]].update(candidate["matched_artist_ids"])
    for album in sorted(a for a in albums if a and song_key(a) != base_key):
        if not master_anchors:
            break
        for candidate in search_tracks(
            db, album, lead, artist_ids=identity, limit=None
        ):
            if _is_single_lead(candidate) and master_anchors[
                candidate["master_id"]
            ].intersection(candidate["matched_artist_ids"]):
                found.setdefault(candidate["track_id"], candidate)

    matches: dict[str | None, list[tuple[tuple[bool, bool, int], dict[str, Any]]]] = (
        defaultdict(list)
    )
    for candidate in found.values():
        version = split_featured_title(candidate["version"])[0]
        candidate_base = song_key(version)
        exact = title_key(version) == exact_key
        same_song = candidate_base == base_key
        if not (exact or same_song) and re.findall(
            r"\d+", candidate_base
        ) != re.findall(r"\d+", base_key):
            continue
        master_variant = (
            not same_song
            and _is_single_lead(candidate)
            and title_key(candidate["release"]["title"] or "") == title_key(version)
            and bool(
                master_anchors.get(candidate["master_id"], set()).intersection(
                    candidate["matched_artist_ids"]
                )
            )
        )
        remixer = "remixer_credit" in candidate["evidence"]
        if remixer:
            if not exact or title == base:
                continue
        elif not PRIMARY_EVIDENCE.intersection(candidate["evidence"]):
            continue
        if guests and not _guests_verified(candidate, guests):
            continue
        fuzzy = (
            not (exact or same_song)
            and not _extends_title(base_key, candidate_base)
            and min(len(base_key), len(candidate_base)) >= 6
            and SequenceMatcher(None, base_key, candidate_base, autojunk=False).ratio()
            >= 0.84
        )
        if not (exact or same_song or master_variant or fuzzy):
            continue
        matched_ids = set(candidate["matched_artist_ids"])
        outside = identity is not None and not identity.intersection(matched_ids)
        # An album title alone cannot corroborate a conflicting namesake.
        if outside and "artist_disambiguator_candidate" in candidate["evidence"]:
            continue
        track_credit = any(
            c["kind"] == "primary"
            and c["scope"] == "track"
            and c["artist_id"] in matched_ids
            for c in candidate["artist_credits"]
        )
        release_credit = any(
            c["kind"] == "primary"
            and c["scope"] == "release"
            and c["artist_id"] in matched_ids
            for c in candidate["artist_credits"]
        )
        release = candidate["release"]
        compilation = _is_compilation(release["formats"])
        group_release = any(
            c["kind"] == "primary"
            and c["scope"] == "release"
            and c["artist_id"] not in matched_ids
            for c in candidate["artist_credits"]
        )
        dedicated = not (remixer or group_release or compilation)
        for album in albums:
            album_match = _album_matches(release["title"] or "", album, lead)
            if master_variant and not fuzzy and not album_match:
                continue
            if outside and not (
                (album_match and (track_credit or (dedicated and release_credit)))
                or (exact and guests and track_credit)
            ):
                continue
            if not (
                exact
                or same_song
                or album_match
                or (
                    identity
                    and track_credit
                    and abs(len(base_key) - len(candidate_base)) == 1
                )
            ):
                continue
            if identity is None and not (track_credit or album_match or remixer):
                continue
            if identity is None and not album_match and fuzzy:
                continue
            tier = (
                4
                if exact
                else (
                    3
                    if same_song and title_key(version) == candidate_base
                    else 2 if same_song else 1
                )
            )
            matches[album].append(((album_match, dedicated, tier), candidate))

    result = {}
    reason = "no_credible_song_family"
    for album, candidates in matches.items():
        best = max(rank for rank, _ in candidates)
        tier = best[2]
        top = [c for rank, c in candidates if rank == best]
        if tier == 1 and len({song_key(c["version"]) for c in top}) != 1:
            reason = "ambiguous_title_variant"
            continue
        status, genres, _ = rank_release_genres(
            top,
            album,
            lead,
            name_search=identity is None
            or any(not identity.intersection(c["matched_artist_ids"]) for c in top),
        )
        if tier in {2, 3} and not best[1] and len(genres) > 1:
            # A mixed compilation alone does not establish which genre a song carries.
            status, genres = "mixed_compilation", frozenset()
        # If the exact mix only supplies conflicting compilation tags, prefer the original song.
        if status in {"conflict", "no_genre_evidence"} and tier == 4:
            top_ids = {i for c in top for i in c["matched_artist_ids"]}
            base_candidates = [
                c
                for rank, c in candidates
                if rank[1]
                and rank[2] == 3
                and top_ids.intersection(c["matched_artist_ids"])
            ]
            status, genres, _ = (
                rank_release_genres(
                    base_candidates, album, lead, name_search=identity is None
                )
                if base_candidates
                else (status, genres, False)
            )
            if genres:
                tier = 3
        if genres:
            result[album] = (
                (
                    (
                        "remix_credit"
                        if all("remixer_credit" in c["evidence"] for c in top)
                        else "track"
                    )
                    if tier == 4
                    else (
                        "related_version_estimate"
                        if tier >= 2
                        else "title_variant_estimate"
                    )
                ),
                sorted(genres),
            )
        else:
            reason = status
    return result, reason


def _extends_title(first: str, second: str) -> bool:
    """Say whether one title key is the other with extra trailing letters.

    Such pairs, like "nightdrive" and "nightdrives", are usually distinct songs,
    so they must not be admitted as fuzzy spelling variants.

    :param first: Title key.
    :param second: Title key.
    :return: True when the shorter key is a prefix of the longer one.
    """
    shorter, longer = sorted((first, second), key=len)
    return bool(shorter) and longer.startswith(shorter)


def _is_single_lead(candidate: dict[str, Any]) -> bool:
    """Require a master-linked A-side or leading track on an explicit single."""
    return bool(
        candidate.get("master_id")
        and (candidate.get("position") or "").upper() in {"A", "A1", "1", "1-1"}
        and any(
            str(description).casefold() == "single"
            for item in candidate["release"]["formats"]
            if isinstance(item, dict)
            for description in item.get("descriptions", ())
        )
    )
