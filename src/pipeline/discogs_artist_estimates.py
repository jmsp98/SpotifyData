"""Estimate one genre per artist from their dedicated Discogs catalogue releases.

The estimate reads only the catalogue tables written by
``src/pipeline/discogs_catalogue.py``. It never reads estimates it produced
before (no feedback loop) and never uses styles, only release genres.

Evidence rules:

- Only release-level primary credits count, and only where the artist is the
  sole primary artist of the release. Split and shared releases are excluded.
- Various Artists releases and releases with a ``Compilation`` format
  description are excluded.
- Releases are grouped into families: one family per ``master_id``, or per
  ``title_key`` for releases with no master. A family casts at most one vote
  per genre, so several variants of one master do not add votes.
- A genre wins only when it is the unique plurality across families and is
  backed by at least ``MIN_FAMILIES`` families. One release is weak evidence
  and is never enough on its own.
"""

import json
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Hashable, Iterable

from src.pipeline.discogs_catalogue_search import artist_key, title_key

MIN_FAMILIES = 2
"""Practical minimum number of distinct families backing a winning genre.

Chosen as two so that a single master or single unmastered release, which can
be a one-off or a mislabelled entry, never decides an artist's genre alone.
"""

_VARIOUS_KEYS = frozenset({"various", "variousartists"})

_QUERY = """
SELECT c.artist_id, c.name, r.id, r.master_id, r.title, r.genres, r.formats
FROM credits AS c
JOIN releases AS r ON r.id = c.release_id
WHERE c.track_id IS NULL
  AND c.kind = 'primary'
  AND c.artist_id IN (SELECT value FROM json_each(?))
  AND NOT EXISTS (
      SELECT 1 FROM credits AS other
      WHERE other.release_id = r.id
        AND other.track_id IS NULL
        AND other.kind = 'primary'
        AND (other.artist_id IS NULL OR other.artist_id <> c.artist_id)
  )
"""
"""One bulk query: primary, release-level, sole-artist credits for the ids.

The id list is passed as one JSON array parameter, so no temp table or
per-id query is needed. The ``NOT EXISTS`` clause drops shared and split
releases. Dedicated releases with duplicate credit rows for the same artist are
kept.
"""


def load_artist_genre_estimates(
    db: sqlite3.Connection, artist_ids: set[int]
) -> dict[int, str]:
    """Estimate a genre for each artist that has enough dedicated evidence.

    Uses the connection read-only: it issues a single SELECT and writes nothing
    and creates no temporary tables. The caller owns the connection.

    :param db: Open connection to a built Discogs catalogue database.
    :param artist_ids: Discogs artist IDs to estimate.
    :return: Maps each artist ID with a unique plurality genre to that genre.
        Artists without enough evidence, or with a tie, are omitted.
    """
    if not artist_ids:
        return {}
    rows = db.execute(_QUERY, (json.dumps(sorted(artist_ids)),)).fetchall()
    families_by_artist: dict[int, dict[Hashable, set[str]]] = defaultdict(
        lambda: defaultdict(set)
    )
    for artist_id, name, release_id, master_id, title, genres, formats in rows:
        if _is_excluded_release(name, formats):
            continue
        family = _family_key(release_id, master_id, title)
        families_by_artist[artist_id][family].update(_genre_list(genres))

    estimates: dict[int, str] = {}
    for artist_id, families in families_by_artist.items():
        genre = _plurality_genre(families.values())
        if genre is not None:
            estimates[artist_id] = genre
    return estimates


def _is_excluded_release(name: str | None, formats: str | None) -> bool:
    """Check whether a release is Various Artists or a compilation.

    :param name: Primary credit name as stored.
    :param formats: Releases ``formats`` JSON text.
    :return: True when the credit is Various or a format is a compilation.
    """
    if artist_key(name or "") in _VARIOUS_KEYS:
        return True
    for item in _json_list(formats):
        if not isinstance(item, dict):
            continue
        descriptions = item.get("descriptions")
        if not isinstance(descriptions, list):
            continue
        if any(str(text).strip().lower() == "compilation" for text in descriptions):
            return True
    return False


def _family_key(release_id: int, master_id: int | None, title: str | None) -> Hashable:
    """Return the vote family of one release.

    :param release_id: Release ID, used only when nothing else identifies it.
    :param master_id: Master ID, or None when the release has no master.
    :param title: Release title, or None.
    :return: ``("master", id)`` when mastered, else ``("title", key)``, else
        ``("release", id)``.
    """
    if master_id is not None:
        return ("master", master_id)
    key = title_key(title) if title else ""
    if key:
        return ("title", key)
    return ("release", release_id)


def _plurality_genre(families: Iterable[set[str]]) -> str | None:
    """Pick the unique plurality genre across an artist's families.

    :param families: One genre set per family.
    :return: The genre with the most families, provided it has at least
        ``MIN_FAMILIES`` families and is strictly ahead of the runner-up; else
        None.
    """
    votes: Counter[str] = Counter()
    for genres in families:
        votes.update(genres)
    ranked = votes.most_common(2)
    if not ranked or ranked[0][1] < MIN_FAMILIES:
        return None
    if len(ranked) > 1 and ranked[1][1] == ranked[0][1]:
        return None
    return ranked[0][0]


def _genre_list(raw: str | None) -> set[str]:
    """Parse a releases ``genres`` JSON array into distinct stripped genres.

    :param raw: JSON text such as ``'["Rock", "Pop"]'``, or None.
    :return: Non-empty genre strings.
    """
    return {str(item).strip() for item in _json_list(raw) if str(item).strip()}


def _json_list(raw: object) -> list[object]:
    """Decode a JSON array, treating missing or invalid text as empty.

    :param raw: JSON text or None.
    :return: The decoded list, or an empty list.
    """
    if not raw or not isinstance(raw, str):
        return []
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return value if isinstance(value, list) else []
