"""Rank catalogue release candidates to choose broad genres for one album.

This module is the pure decision step behind the Discogs tagging evaluation.
It takes the candidates returned by ``search_tracks`` for one artist and track
and decides which genres, if any, apply to one listening album. It performs no
database access and never reads the listening history.

Decision order, from strongest to weakest:

1. Only candidates with primary evidence (see ``PRIMARY_EVIDENCE``) can decide.
   A disambiguator-only or title-only match is never enough.
2. Candidates whose release title matches the listening album are preferred.
   Album matching ignores a safe edition suffix ("(Deluxe Edition)",
   "- 2011 Remaster") and an artist name prefix ("D:Ream On Vol. 1" matches
   "On Vol.1"). Titles are compared with ``title_key``.
3. Dedicated releases (not compilations) are preferred over compilations.
4. Among the best candidates, each release family votes once. A family is a
   Discogs master when one exists, or a fallback key built from the normalised
   release title and the artist identity context otherwise.
5. Genres shared by every voting family are returned. Otherwise a unique
   plurality genre is returned when enough families vote. Otherwise the result
   is a conflict.

Status codes match ``scripts/evaluate_discogs_catalogue.py`` so the two can
be reconciled.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from src.pipeline.discogs_catalogue_search import artist_key, title_key

PRIMARY_EVIDENCE = frozenset(
    {"artist_name", "variation_match", "joint_credit", "artist_identity"}
)

STATUS_TAGGED = "tagged"
STATUS_CONFLICT = "conflict"
STATUS_AMBIGUOUS = "ambiguous_identity"
STATUS_NO_GENRE = "no_genre_evidence"
STATUS_NO_PRIMARY = "no_primary_evidence"
STATUS_NO_CANDIDATE = "no_candidate"

# A plurality genre needs at least this many voting families in total...
_PLURALITY_MIN_FAMILIES = 3
# ...and at least this many families must carry the winning genre.
_PLURALITY_MIN_VOTES = 2

_EDITION_WORDS = re.compile(
    r"\b(?:edition|deluxe|remaster(?:ed)?|expanded|anniversary|reissue|mono|stereo)\b",
    re.IGNORECASE,
)
_BRACKETED_SUFFIX = re.compile(r"\s*[\(\[][^\)\]]*[\)\]]\s*$")
_DASH_SUFFIX = re.compile(r"\s+[-\u2013\u2014]\s+([^-\u2013\u2014]*)$")


def rank_release_genres(
    candidates: list[dict[str, Any]],
    album: str | None,
    artist: str,
    *,
    name_search: bool,
) -> tuple[str, frozenset[str], bool]:
    """Choose the broad genres for one listening album from shared candidates.

    :param candidates: Candidates from ``search_tracks`` for the artist and
        track. Each needs ``release`` (with ``title``, ``formats`` and
        ``genres``), ``evidence`` and ``matched_artist_ids``. ``master_id`` is
        optional and read with ``.get``.
    :param album: Raw listening album name, or None when there is none.
    :param artist: Raw artist name from the history, used for the album prefix
        variant and as fallback identity context.
    :param name_search: True when the artist was found by name, not by seed ID.
        Distinct matched artist identities then make the result ambiguous.
    :return: Tuple of (status code, genres, album_matched).
    """
    if not candidates:
        return STATUS_NO_CANDIDATE, frozenset(), False

    scored: list[tuple[tuple[bool, bool, bool, bool], dict[str, Any]]] = []
    for candidate in candidates:
        release = candidate["release"]
        evidence = set(candidate.get("evidence") or [])
        supported = bool(PRIMARY_EVIDENCE & evidence or "remixer_credit" in evidence)
        album_match = supported and _album_matches(
            release.get("title") or "", album, artist
        )
        dedicated = not _is_compilation(release.get("formats") or [])
        release_primaries = [
            credit
            for credit in candidate.get("artist_credits", [])
            if credit["scope"] == "release" and credit["kind"] == "primary"
        ]
        if release_primaries:
            dedicated = dedicated and all(
                credit["artist_id"] in candidate["matched_artist_ids"]
                for credit in release_primaries
            )
        single = dedicated and bool(
            _album_keys(release.get("title") or "", artist)
            & _album_keys(candidate.get("version") or "", artist)
        )
        if "out_of_set_name_match" in candidate["evidence"] and not album_match:
            continue
        scored.append(((supported, album_match, dedicated, single), candidate))

    if not scored:
        return STATUS_NO_CANDIDATE, frozenset(), False
    best = max(key for key, _ in scored)
    if not best[0]:
        return STATUS_NO_PRIMARY, frozenset(), False
    album_matched = best[1]
    top = [candidate for key, candidate in scored if key == best]

    identities = {
        frozenset(c.get("matched_artist_ids") or [])
        for c in top
        if c.get("matched_artist_ids")
    }
    if (
        name_search or any("out_of_set_name_match" in c["evidence"] for c in top)
    ) and len(identities) > 1:
        return STATUS_AMBIGUOUS, frozenset(), album_matched

    families = _family_genres(top, artist)
    if any(genres is None for genres in families.values()):
        return STATUS_CONFLICT, frozenset(), album_matched
    voting = [genres for genres in families.values() if genres]
    if not voting:
        return STATUS_NO_GENRE, frozenset(), album_matched

    shared = frozenset.intersection(*voting)
    if shared:
        return STATUS_TAGGED, shared, album_matched

    plurality = _plurality(voting)
    if plurality is not None:
        return STATUS_TAGGED, plurality, album_matched
    return STATUS_CONFLICT, frozenset(), album_matched


def _family_genres(
    candidates: list[dict[str, Any]], artist: str
) -> dict[tuple[Any, ...], frozenset[str] | None]:
    """Group candidates into release families and use their leading genres.

    Each family counts once, however many of its releases are in the top set.

    :param candidates: Top-ranked candidates.
    :param artist: Raw artist name, used when no identity IDs are present.
    :return: Mapping of family key to the genres its releases carry.
    """
    genres: dict[tuple[Any, ...], dict[int, set[str]]] = {}
    for candidate in candidates:
        key = _family_key(candidate, artist)
        bucket = genres.setdefault(key, {}).setdefault(candidate["release_id"], set())
        bucket.update(candidate["release"].get("genres") or [])
    votes: dict[tuple[Any, ...], frozenset[str] | None] = {}
    for key, editions in genres.items():
        tagged = [values for values in editions.values() if values]
        shared = set.intersection(*tagged) if tagged else set()
        if shared:
            votes[key] = frozenset(shared)
        elif tagged:
            votes[key] = _plurality([frozenset(values) for values in tagged])
    return votes


def _family_key(candidate: dict[str, Any], artist: str) -> tuple[Any, ...]:
    """Return the family key of one candidate.

    A Discogs master is the family when present. Otherwise the family is the
    normalised release title within the artist identity context: the matched
    artist IDs when known, else the artist name key.

    :param candidate: One candidate from ``search_tracks``.
    :param artist: Raw artist name from the history.
    :return: A hashable family key.
    """
    master_id = candidate.get("master_id")
    if master_id is not None:
        return ("master", master_id)
    identity_ids = tuple(sorted(candidate.get("matched_artist_ids") or []))
    identity: tuple[Any, ...] = (
        ("ids", identity_ids) if identity_ids else ("name", artist_key(artist))
    )
    title = _strip_edition(candidate["release"].get("title") or "")
    return ("title", identity, title_key(title))


def _plurality(voting: list[frozenset[str]]) -> frozenset[str] | None:
    """Return the unique plurality genre across voting families, if any.

    :param voting: Genre sets of the families that carry genres.
    :return: A one-genre set, or None when there are too few families, too
        few votes for the leader, or a tie for first place.
    """
    if len(voting) < _PLURALITY_MIN_FAMILIES:
        return None
    ranked = Counter(genre for genres in voting for genre in genres).most_common()
    leader_votes = ranked[0][1]
    if leader_votes < _PLURALITY_MIN_VOTES:
        return None
    leaders = [genre for genre, votes in ranked if votes == leader_votes]
    if len(leaders) != 1:
        return None
    return frozenset(leaders)


def _album_matches(release_title: str, album: str | None, artist: str) -> bool:
    """Say whether a release title is the listening album.

    Both sides are reduced to a set of comparison keys: the plain title, the
    title without a safe edition suffix, and that with an artist name prefix
    removed. Any shared key counts as a match.

    :param release_title: Release title from the catalogue.
    :param album: Raw listening album name, or None.
    :param artist: Raw artist name from the history.
    :return: True when the title and album share a comparison key.
    """
    if not album:
        return False
    release_keys = _album_keys(release_title, artist)
    album_keys = _album_keys(album, artist)
    return bool(release_keys & album_keys)


def _album_keys(title: str, artist: str) -> set[str]:
    """Build the comparison keys of one album title.

    :param title: Raw release or listening album title.
    :param artist: Raw artist name, used to strip an artist name prefix.
    :return: Non-empty set of ``title_key`` variants.
    """
    base = _strip_edition(title.strip())
    base_without_ep = re.sub(r"\s+\(?ep\)?$", "", base, flags=re.IGNORECASE)
    variants = {title, base, base_without_ep, _strip_artist_prefix(base, artist)}
    return {key for key in (title_key(v) for v in variants) if key}


def _strip_edition(title: str) -> str:
    """Remove trailing edition or remaster qualifiers from a title.

    Only a bracketed or dash-separated suffix that contains an edition word
    (edition, deluxe, remaster, expanded, anniversary, reissue, bonus, version,
    mono, stereo) is removed. Other brackets, such as "(Live)", are kept.

    :param title: Raw title.
    :return: The title without edition suffixes.
    """
    text = title.strip()
    while True:
        match = _BRACKETED_SUFFIX.search(text)
        if match and match.start() > 0 and _EDITION_WORDS.search(match.group(0)):
            text = text[: match.start()].rstrip()
            continue
        match = _DASH_SUFFIX.search(text)
        if match and match.start() > 0 and _EDITION_WORDS.search(match.group(1)):
            text = text[: match.start()].rstrip()
            continue
        return text


def _strip_artist_prefix(title: str, artist: str) -> str:
    """Remove a leading artist name and separator from a title.

    The artist name must appear literally at the start, followed by a colon,
    dash, slash, pipe or whitespace. "D:Ream On Vol. 1" becomes "On Vol. 1".
    "Dreamland" is left alone because it has no separator.

    :param title: Title to strip.
    :param artist: Raw artist name.
    :return: The remainder after the prefix, or the title unchanged.
    """
    name = (artist or "").strip()
    if not name:
        return title
    pattern = re.compile(
        re.escape(name) + r"(?:\s*[:\-\u2013\u2014|/]\s*|\s+)(.+)$", re.IGNORECASE
    )
    match = pattern.match(title)
    return match.group(1).strip() if match else title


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
