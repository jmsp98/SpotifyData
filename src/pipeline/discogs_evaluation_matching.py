"""Candidate retrieval for evaluating listening tracks against the Discogs catalogue.

This module wraps :func:`search_tracks` for the evaluation script. It adds two
recoveries and one fallback, each with explicit evidence:

1. Featured-credit recovery. A listened title such as "Song - feat. Guest" or
   "Song (feat. Guest)" is searched both as written and as its base title
   ("Song"). Every named guest must have an explicit track-scoped credit on
   the candidate, verified by ``artist_key``. Track-scoped "Vocals" credits
   count as guest evidence; release-scoped credits never do. Remix, edit and
   instrumental qualifiers stay in the base title, so they are not dropped.
2. Out-of-set name fallback. Only when an ID-scoped search finds nothing, a
   name-only search may accept a candidate whose artist IDs lie outside the
   resolved set. This needs all of: an exact title key, a release title that
   matches a listened album after safe edition and EP normalisation, and a
   dedicated primary credit for the queried artist (no other primary artist).
3. No cap. Candidates are returned in full; the caller decides what to do.

Nothing here writes to the database, merges identities globally, or swaps a
versioned title for its plain form. Collaborations with joint primary credits
are not recovered by the fallback; see the limitation notes in the tests.
"""

import re
import sqlite3
from collections.abc import Iterable
from typing import Any

from src.pipeline.discogs_catalogue_search import artist_key, search_tracks, title_key

_GUEST_ROLES = frozenset({"featuring", "vocals"})
"""Track-scoped extra-credit roles that count as a named guest's presence."""

_TRAILING_FEATURED_DASH = re.compile(
    r"\s+[-\u2013\u2014]\s*(?:feat\.?|ft\.?|featuring)\s+(?P<guests>[^\(\)\[\]]+?)\s*$",
    re.IGNORECASE,
)
_FEATURED_BRACKET = re.compile(
    r"\s*[\(\[]\s*(?:feat\.?|ft\.?|featuring)\s+(?P<guests>[^\)\]]+?)\s*[\)\]]",
    re.IGNORECASE,
)
_GUEST_SEPARATORS = re.compile(
    r"\s*(?:,|&|\+|\band\b|\bwith\b|\bx\b)\s*", re.IGNORECASE
)
_EDITION_SUFFIX = re.compile(
    r"\s*[\(\[][^\)\]]*\b(?:edition|remaster(?:ed)?|deluxe|expanded|anniversary|version)\b"
    r"[^\)\]]*[\)\]]\s*$",
    re.IGNORECASE,
)
_EP_SUFFIX = re.compile(
    r"(?:\s*[-\u2013\u2014:]\s*|\s+)[\(\[]?(?:ep|e\.p\.)[\)\]]?\s*$", re.IGNORECASE
)


def evaluation_candidates(
    db: sqlite3.Connection,
    track: str,
    artist: str,
    artist_ids: set[int] | None,
    albums: Iterable[str | None],
) -> list[dict[str, Any]]:
    """Return every catalogue candidate for one listened artist and track.

    :param db: Open read-only catalogue connection.
    :param track: Track title as listened, possibly with a featured credit.
    :param artist: Artist name as listened.
    :param artist_ids: Resolved artist IDs including documented aliases, or
        None for a name-only search.
    :param albums: Listening album names for this pair; None entries are
        ignored. Used only by the out-of-set fallback.
    :return: Candidate dicts from ``search_tracks`` ordered as found, with
        ``evidence`` extended by ``featured_title_base``,
        ``guest_credit_verified`` or ``out_of_set_name_match`` where relevant,
        and ``guest_names`` listing the verified guests. Empty when nothing fits.
    """
    base_title, guests = split_featured_title(track)
    query_titles = {title_key(title): title for title in (track, base_title)}.values()

    found: dict[int, dict[str, Any]] = {}
    for title in query_titles:
        for candidate in search_tracks(
            db, title, artist, limit=None, artist_ids=artist_ids
        ):
            if guests and not _guests_verified(candidate, guests):
                continue
            found.setdefault(candidate["track_id"], candidate)

    if not found and artist_ids:
        for candidate in _out_of_set_candidates(
            db, track, base_title, artist, artist_ids, albums, guests
        ):
            found.setdefault(candidate["track_id"], candidate)

    results = list(found.values())
    for candidate in results:
        if guests:
            candidate["evidence"] = _unique(
                candidate["evidence"] + ["featured_title_base", "guest_credit_verified"]
            )
            candidate["guest_names"] = list(guests)
        else:
            candidate["guest_names"] = []
    return results


def split_featured_title(track: str) -> tuple[str, list[str]]:
    """Split a trailing or bracketed featured credit from a track title.

    Only "feat.", "ft." and "featuring" clauses are removed. Qualifiers such as
    "(Remix)", "(Instrumental)" or "(Edit)" remain in the base title.

    :param track: Track title as listened.
    :return: The base title and the named guests in order of appearance.
    """
    guests: list[str] = []
    base = track
    dash = _TRAILING_FEATURED_DASH.search(base)
    if dash:
        guests.extend(_split_guests(dash.group("guests")))
        base = base[: dash.start()]
    while True:
        bracket = _FEATURED_BRACKET.search(base)
        if not bracket:
            break
        guests[:0] = _split_guests(bracket.group("guests"))
        base = base[: bracket.start()] + " " + base[bracket.end() :]
    base = re.sub(r"\s+", " ", base).strip()
    return (base or track), [g for g in guests if artist_key(g)]


def _split_guests(text: str) -> list[str]:
    """Split a featured clause into individual guest names.

    :param text: The text after "feat." in a featured clause.
    :return: Trimmed guest names, without empty parts.
    """
    return [part.strip() for part in _GUEST_SEPARATORS.split(text) if part.strip()]


def _guests_verified(candidate: dict[str, Any], guests: list[str]) -> bool:
    """Check every named guest against track-scoped credits on the candidate.

    :param candidate: Candidate dict from ``search_tracks``.
    :param guests: Guest names parsed from the listened title.
    :return: True only when each guest has an explicit track-scoped credit.
    """
    track_credits = [c for c in candidate["artist_credits"] if c["scope"] == "track"]
    return all(
        any(_is_guest_credit(credit, artist_key(guest)) for credit in track_credits)
        for guest in guests
    )


def _is_guest_credit(credit: dict[str, Any], guest_key: str) -> bool:
    """Say whether one track-scoped credit names the guest.

    :param credit: Public credit dict with name, variation, kind and role.
    :param guest_key: Artist key of the guest.
    :return: True for a primary credit, or an extra credit in ``_GUEST_ROLES``.
    """
    names = {artist_key(credit["name"] or ""), artist_key(credit["variation"] or "")}
    if not guest_key or guest_key not in names:
        return False
    if credit["kind"] == "primary":
        return True
    return (credit["role"] or "").casefold().strip() in _GUEST_ROLES


def _out_of_set_candidates(
    db: sqlite3.Connection,
    track: str,
    base_title: str,
    artist: str,
    artist_ids: set[int],
    albums: Iterable[str | None],
    guests: list[str],
) -> list[dict[str, Any]]:
    """Find name-only matches that carry strong context, outside the ID set.

    :param db: Open read-only catalogue connection.
    :param track: Track title as listened.
    :param base_title: Track title without featured clauses.
    :param artist: Artist name as listened.
    :param artist_ids: Resolved artist IDs that the ID-scoped search missed.
    :param albums: Listening album names for this pair.
    :param guests: Guest names parsed from the listened title.
    :return: Candidates that pass every strong-context check.
    """
    album_keys = {_album_key(album) for album in albums if album}
    album_keys.discard("")
    if not album_keys:
        return []
    query_key = artist_key(artist)
    exact_key = title_key(base_title)
    accepted: dict[int, dict[str, Any]] = {}
    for title in {title_key(value): value for value in (track, base_title)}.values():
        for candidate in search_tracks(db, title, artist, limit=None):
            if set(candidate["matched_artist_ids"]) & artist_ids:
                continue
            if title_key(candidate["version"]) != exact_key:
                continue
            if _album_key(candidate["release"]["title"]) not in album_keys:
                continue
            if not _dedicated_to(candidate, query_key):
                continue
            if guests and not _guests_verified(candidate, guests):
                continue
            candidate["evidence"] = _unique(
                candidate["evidence"]
                + [
                    "out_of_set_name_match",
                    "exact_title",
                    "album_title_match",
                    "dedicated_primary_credit",
                ]
            )
            accepted.setdefault(candidate["track_id"], candidate)
    return list(accepted.values())


def _dedicated_to(candidate: dict[str, Any], query_key: str) -> bool:
    """Check that the queried artist is the only primary credit on the release.

    :param candidate: Candidate dict from ``search_tracks``.
    :param query_key: Artist key of the query.
    :return: True when primary credits exist and every one names the query artist.
    """
    primary = [c for c in candidate["artist_credits"] if c["kind"] == "primary"]
    if not any(c["scope"] == "release" for c in primary):
        return False
    return all(
        query_key in {artist_key(c["name"] or ""), artist_key(c["variation"] or "")}
        for c in primary
    )


def _album_key(value: str | None) -> str:
    """Normalise an album or release title for comparison.

    Trailing edition, remaster and deluxe qualifiers and a trailing EP marker
    are removed, then the title is reduced by ``title_key``. Nothing else is
    stripped, so "Live" or "Remix" albums keep their identity.

    :param value: Album or release title.
    :return: Comparison key, or an empty string.
    """
    text = value or ""
    previous = None
    while previous != text:
        previous = text
        text = _EDITION_SUFFIX.sub("", text)
        text = _EP_SUFFIX.sub("", text)
    return title_key(text)


def _unique(values: list[Any]) -> list[Any]:
    """Drop repeated values while keeping the first occurrence order.

    :param values: Values to de-duplicate.
    :return: List without duplicates.
    """
    return list(dict.fromkeys(values))
