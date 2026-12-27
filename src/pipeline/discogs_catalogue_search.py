"""Read-only title and artist search over the local Discogs catalogue.

The search returns candidate tracks with the evidence that supports them. It
never asserts that a listening event is a match; a later caller decides what
the evidence means.
"""

import json
import re
import sqlite3
import unicodedata
from typing import Any

APPROVED_FEATURED_ROLES = frozenset({"featuring"})
"""Extra-credit roles that count as the artist performing on a track."""

_FEATURED_PARENTHESIS = re.compile(
    r"\s*[\(\[]\s*(?:feat\.?|ft\.?|featuring)\b[^\)\]]*[\)\]]", re.IGNORECASE
)
_DISAMBIGUATOR = re.compile(r"\s*\((\d+)\)\s*$")
_FEATURED_DASH = re.compile(
    r"\s+[-\u2013\u2014]\s*(?:feat\.?|ft\.?|featuring)\s+[^()\[\]]+$", re.I
)
_VERSION = re.compile(
    r"\s*(?:\(([^()]*)\)|\[([^\[\]]*)\]|"
    r"\s+[-\u2013\u2014]\s+((?:(?!\s[-\u2013\u2014]\s).)+))\s*$"
)
_VERSION_WORD = re.compile(
    r"\b(?:mix|remix|edit|version|remaster(?:ed)?|instrumental|acoustic|live|extended|radio)\b",
    re.I,
)
_JOINT_SEPARATORS = re.compile(
    r"\s*(?:,|&|\+|\band\b|\bx\b|\bwith\b)\s*", re.IGNORECASE
)
_TRANSLITERATIONS = str.maketrans(
    {"ø": "o", "æ": "ae", "œ": "oe", "đ": "d", "ł": "l", "ħ": "h"}
)

_TIER_TRACK = 3
_TIER_RELEASE = 2
_TIER_FEATURED = 1

_TRACK_SELECT = """
    SELECT t.id, t.release_id, t.title, t.position, t.duration,
           r.master_id, r.title, r.year, r.country, r.formats, r.labels,
           r.genres, r.styles, r.released
    FROM tracks AS t
    JOIN releases AS r ON r.id = t.release_id
    WHERE t.title_key = ?
    ORDER BY t.id
"""

# Seek by matching releases rather than scanning every credit with a NULL track ID.
_CREDIT_SELECT = """
    SELECT c.track_id, c.release_id, c.artist_id, c.name, c.name_key,
           c.variation, c.variation_key, c.role, c.kind
    FROM credits AS c
    JOIN tracks AS t ON t.id = c.track_id
    WHERE t.title_key = ?
    UNION ALL
    SELECT c.track_id, c.release_id, c.artist_id, c.name, c.name_key,
           c.variation, c.variation_key, c.role, c.kind
    FROM credits AS c INDEXED BY idx_credits_release_id
    WHERE c.track_id IS NULL
      AND c.release_id IN (SELECT release_id FROM tracks WHERE title_key = ?)
"""
_SONG_TRACK_SELECT = _TRACK_SELECT.replace("t.title_key", "t.song_key")
_SONG_CREDIT_SELECT = _CREDIT_SELECT.replace("title_key", "song_key")


def title_key(value: str) -> str:
    """Build the comparison key for a track title.

    Explicit featured clauses in parentheses or brackets are removed, so
    "Song (feat. Guest)" and "Song" share a key. Mix, edit, version and
    instrumental qualifiers are kept, so "Diana (Instrumental)" does not share
    a key with "Diana". Case, diacritics and punctuation are ignored, and
    spacing is dropped, so "Men Suro" and "Mensuro" share a key.

    :param value: Track title as written in a listening export or in Discogs.
    :return: Lowercase ASCII-style key containing only letters and digits.
    """
    if not value:
        return ""
    return _alphanumeric(_fold(_FEATURED_PARENTHESIS.sub(" ", value)))


def artist_key(value: str) -> str:
    """Build the comparison key for an artist name.

    A terminal Discogs numeric disambiguator such as "Name (2)" is removed.
    The result is a candidate key only: two artists with the same key may be
    different people, so the disambiguator must never be used as identity.

    :param value: Artist name or name variation as stored or as exported.
    :return: Lowercase key containing only letters and digits.
    """
    if not value:
        return ""
    return _alphanumeric(_fold(_DISAMBIGUATOR.sub("", value)))


def song_title(value: str) -> str:
    """Remove featured credits and recognised trailing recording qualifiers."""
    title = _FEATURED_PARENTHESIS.sub(" ", _FEATURED_DASH.sub("", value)).strip()
    while match := _VERSION.search(title):
        qualifier = next(part for part in match.groups() if part is not None)
        if not match.start() or not _VERSION_WORD.search(qualifier):
            break
        title = title[: match.start()].strip()
    return title


def song_key(value: str) -> str:
    """Return a broad song-family lookup key, not an exact recording key."""
    return title_key(song_title(value))


def artist_disambiguator(value: str) -> int | None:
    """Return the terminal Discogs disambiguator number, if present.

    :param value: Artist name as stored or exported, for example "Name (2)".
    :return: The number as an int, or None when no terminal disambiguator exists.
    """
    match = _DISAMBIGUATOR.search(value or "")
    return int(match.group(1)) if match else None


def search_tracks(
    db: sqlite3.Connection,
    title: str,
    artist: str,
    *,
    limit: int | None = 20,
    artist_ids: set[int] | None = None,
    song_family: bool = False,
    include_remixers: bool = False,
) -> list[dict[str, Any]]:
    """Find catalogue tracks whose title and artist credits fit the query.

    Only tracks with the same title key are considered, using the indexed
    ``tracks.title_key`` column. Artist evidence comes from, in order of
    strength:

    1. Track-level primary credits (scope "track").
    2. Release-level primary credits, used only when the track has no
       track-level primary credits. Explicit track credits therefore block a
       release-level credit from overriding them (scope "release").
    3. Track-level extra credits with an approved role in
       ``APPROVED_FEATURED_ROLES`` (kind "extra"), treated as featured.

    Matching accepts the stored name key or the Discogs ANV (variation key).
    A multi-artist query such as "A & B" is accepted as a joint credit only
    when every part matches a primary credit on the same track, and only after
    the whole string fails to match. Tracks without artist evidence are dropped.

    The function does not write to the database and does not assert a match.

    :param db: Open catalogue connection. Only reads are issued.
    :param title: Track title from the query.
    :param artist: Artist name from the query.
    :param limit: Maximum results, or None to consider all matching evidence.
    :param artist_ids: Resolved artist IDs including documented aliases, if known.
    :param song_family: Seek by the indexed song-family key instead of exact title.
    :param include_remixers: Include explicit track-scoped remix credits as candidates.
    :return: Candidate dicts ordered strongest first. Each dict has ``track_id``,
        ``release_id``, ``master_id``, ``position``, ``duration``, ``version``
        (the track title exactly as stored), ``release`` (title, year, country,
        formats, labels, genres, styles, released), ``artist_credits`` (each with
        artist_id, name, variation, scope, kind and role), ``matched_artist_ids``
        and ``evidence`` (a list of evidence codes).
    """
    track_key = song_key(title) if song_family else title_key(title)
    query_key = artist_key(artist)
    if not track_key or not query_key or (limit is not None and limit < 1):
        return []

    tracks = db.execute(
        _SONG_TRACK_SELECT if song_family else _TRACK_SELECT, (track_key,)
    ).fetchall()
    if not tracks:
        return []
    credits = _group_credits(
        db.execute(
            _SONG_CREDIT_SELECT if song_family else _CREDIT_SELECT,
            (track_key, track_key),
        ).fetchall()
    )

    candidates = []
    for row in tracks:
        candidate = _build_candidate(
            row, credits, artist, query_key, artist_ids, include_remixers
        )
        if candidate is not None:
            if song_family:
                candidate["evidence"][0] = "song_key"
            candidates.append(candidate)
    candidates.sort(key=lambda item: (-item["_tier"], item["track_id"]))
    for candidate in candidates:
        del candidate["_tier"]
    return candidates[:limit]


def _fold(value: str) -> str:
    """Casefold, transliterate and strip combining marks from text.

    :param value: Text to fold.
    :return: Casefolded text with diacritics removed.
    """
    folded = unicodedata.normalize("NFKD", value.casefold())
    folded = folded.translate(_TRANSLITERATIONS)
    return "".join(char for char in folded if not unicodedata.combining(char))


def _alphanumeric(value: str) -> str:
    """Keep only letters and digits, dropping spaces and punctuation.

    :param value: Folded text.
    :return: The letters and digits of the text, in order.
    """
    return "".join(char for char in value if char.isalnum())


def _group_credits(rows: list[tuple]) -> dict[str, list[dict[str, Any]]]:
    """Group raw credit rows by track id, keeping release-level rows separately.

    :param rows: Credit rows selected by ``_CREDIT_SELECT``.
    :return: Mapping with ``"release:<id>"`` keys for release-level credits and
        ``"track:<id>"`` keys for track-level credits.
    """
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        track_id, release_id, artist_id, name, name_key, variation, variation_key = row[
            :7
        ]
        role, kind = row[7], row[8]
        if track_id is None:
            group = f"release:{release_id}"
            scope = "release"
        else:
            group = f"track:{track_id}"
            scope = "track"
        grouped.setdefault(group, []).append(
            {
                "artist_id": artist_id,
                "name": name,
                "name_key": name_key or "",
                "variation": variation,
                "variation_key": variation_key or "",
                "scope": scope,
                "kind": kind,
                "role": role,
            }
        )
    return grouped


def _build_candidate(
    row: tuple,
    credits: dict[str, list[dict[str, Any]]],
    artist: str,
    query_key: str,
    artist_ids: set[int] | None,
    include_remixers: bool,
) -> dict[str, Any] | None:
    """Assemble one candidate, or None when the artist has no evidence.

    :param row: Track and release row selected by ``_TRACK_SELECT``.
    :param credits: Grouped credits from ``_group_credits``.
    :param artist: Artist name as queried, used for joint-credit splitting.
    :param query_key: Artist key of the query.
    :param artist_ids: Resolved identity and its documented aliases, if known.
    :param include_remixers: Include explicit track remix credits.
    :return: Candidate dict including a private ``_tier`` sort key, or None.
    """
    track_id, release_id = row[0], row[1]
    track_credits = credits.get(f"track:{track_id}", [])
    release_credits = credits.get(f"release:{release_id}", [])
    track_primary = [c for c in track_credits if c["kind"] == "primary"]
    release_primary = [c for c in release_credits if c["kind"] == "primary"]

    evidence: list[str] = []
    matched_ids: list[str] = []
    tier = 0

    if track_primary:
        effective = track_primary
        effective_scope = "track"
        if release_primary:
            evidence.append("release_credit_overridden")
    else:
        effective = release_primary
        effective_scope = "release"

    if artist_ids:
        ids = [
            credit["artist_id"]
            for credit in effective
            if credit["artist_id"] in artist_ids
        ]
        primary_hits = (["artist_identity"], ids) if ids else None
        track_credits_for_matching = [
            credit for credit in track_credits if credit["artist_id"] in artist_ids
        ]
    else:
        primary_hits = _primary_hits(effective, artist, query_key)
        track_credits_for_matching = track_credits
    if primary_hits:
        basis, hit_ids = primary_hits
        evidence.extend(basis)
        matched_ids.extend(hit_ids)
        tier = _TIER_TRACK if effective_scope == "track" else _TIER_RELEASE

    featured_hits = _featured_hits(track_credits_for_matching, query_key)
    if featured_hits:
        evidence.extend(featured_hits[0])
        matched_ids.extend(featured_hits[1])
        if tier == 0:
            tier = _TIER_FEATURED

    if include_remixers and not primary_hits:
        remixers = [
            c["artist_id"]
            for c in track_credits_for_matching
            if c["kind"] == "extra"
            and (c["role"] or "").casefold().strip() in {"remix", "remixed by"}
            and (artist_ids or _credit_basis(c, query_key))
        ]
        if remixers:
            evidence.append("remixer_credit")
            matched_ids = remixers
            tier = max(tier, _TIER_FEATURED)

    if tier == 0:
        return None

    evidence.insert(0, "title_key")
    if artist_disambiguator(artist) is not None or any(
        artist_disambiguator(c["name"]) is not None
        for c in track_credits + release_credits
        if c["artist_id"] in matched_ids
    ):
        evidence.append("artist_disambiguator_candidate")

    return {
        "track_id": track_id,
        "release_id": release_id,
        "master_id": row[5],
        "position": row[3],
        "duration": row[4],
        "version": row[2],
        "release": {
            "title": row[6],
            "year": row[7],
            "country": row[8],
            "formats": _json_list(row[9]),
            "labels": _json_list(row[10]),
            "genres": _json_list(row[11]),
            "styles": _json_list(row[12]),
            "released": row[13],
        },
        "artist_credits": [
            _public_credit(credit) for credit in track_credits + release_credits
        ],
        "matched_artist_ids": _unique(matched_ids),
        "evidence": _unique(evidence),
        "_tier": tier,
    }


def _primary_hits(
    primary: list[dict[str, Any]], artist: str, query_key: str
) -> tuple[list[str], list[str]] | None:
    """Match the query against primary credits, directly or as a joint credit.

    :param primary: Primary credits that apply to the track.
    :param artist: Artist name as queried.
    :param query_key: Artist key of the query.
    :return: Tuple of evidence codes and matched artist ids, or None.
    """
    direct = [c for c in primary if _credit_basis(c, query_key)]
    if direct:
        codes = [_credit_basis(c, query_key) for c in direct]
        return list(dict.fromkeys(codes)), [c["artist_id"] for c in direct]

    parts = [part for part in _JOINT_SEPARATORS.split(artist) if artist_key(part)]
    if len(parts) < 2:
        return None
    matched: list[str] = []
    for part in parts:
        part_key = artist_key(part)
        hit = next((c for c in primary if _credit_basis(c, part_key)), None)
        if hit is None:
            return None
        matched.append(hit["artist_id"])
    return ["joint_credit"], matched


def _featured_hits(
    track_credits: list[dict[str, Any]], query_key: str
) -> tuple[list[str], list[str]] | None:
    """Match the query against approved featured-role extra credits.

    :param track_credits: Track-level credits.
    :param query_key: Artist key of the query.
    :return: Tuple of evidence codes and matched artist ids, or None.
    """
    hits = [
        c
        for c in track_credits
        if c["kind"] == "extra"
        and (c["role"] or "").casefold().strip() in APPROVED_FEATURED_ROLES
        and _credit_basis(c, query_key)
    ]
    if not hits:
        return None
    return ["featured_credit", "approved_featured_role"], [c["artist_id"] for c in hits]


def _credit_basis(credit: dict[str, Any], query_key: str) -> str | None:
    """Say how a credit matches an artist key, if it does.

    :param credit: Grouped credit dict.
    :param query_key: Artist key to compare.
    :return: "artist_name", "variation_match", or None.
    """
    if not query_key:
        return None
    if credit["name_key"] == query_key:
        return "artist_name"
    if credit["variation_key"] and credit["variation_key"] == query_key:
        return "variation_match"
    return None


def _public_credit(credit: dict[str, Any]) -> dict[str, Any]:
    """Return the public view of a credit, without the internal keys.

    :param credit: Grouped credit dict.
    :return: Dict with artist_id, name, variation, scope, kind and role.
    """
    return {
        "artist_id": credit["artist_id"],
        "name": credit["name"],
        "variation": credit["variation"],
        "scope": credit["scope"],
        "kind": credit["kind"],
        "role": credit["role"],
    }


def _json_list(raw: str | None) -> list[Any]:
    """Parse a JSON list stored as text, returning an empty list on failure.

    :param raw: JSON text, or None.
    :return: The parsed list, or an empty list when parsing fails.
    """
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


def _unique(values: list[Any]) -> list[Any]:
    """Drop repeated values while keeping the first occurrence order.

    :param values: Values to de-duplicate.
    :return: List without duplicates.
    """
    return list(dict.fromkeys(values))
