"""Read the private, published broad-genre decisions without opening Discogs."""

import hashlib
import json
from pathlib import Path

from src.pipeline.discogs_lookup import decode_discogs_lookup

GenreKey = tuple[str, str, str | None]
GenreDecisions = dict[GenreKey, tuple[list[str], str]]
ESTIMATE_SOURCES = frozenset(
    {"artist_estimate", "related_version_estimate", "title_variant_estimate"}
)


def read_genre_snapshot(path: Path) -> tuple[GenreDecisions, str | None, dict | None]:
    """Load validated, versioned decisions and a fingerprint of the same bytes.

    :param path: Published snapshot, never an in-progress evaluator output. Keys
        use exact original export strings; a blank album is equivalent to None.
    :return: Decisions, fingerprint and optional album lookup from the same file.
    """
    try:
        contents = path.read_bytes()
        payload = json.loads(contents)
        decisions = decode_genre_snapshot(payload)
    except (OSError, ValueError, KeyError, TypeError):
        return {}, None, None
    try:
        lookup = (
            decode_discogs_lookup(payload["album_lookup"])
            if "album_lookup" in payload
            else None
        )
    except (ValueError, KeyError, TypeError):
        lookup = None
    return decisions, hashlib.sha256(contents).hexdigest(), lookup


def decode_genre_snapshot(payload: object) -> GenreDecisions:
    """Validate the published format and index tagged original contexts.

    :param payload: Decoded JSON snapshot.
    :return: Tagged decisions keyed by raw artist, track and album.
    """
    if (
        not isinstance(payload, dict)
        or type(payload.get("schema")) is not int
        or payload["schema"] != 1
        or not isinstance(payload.get("decisions"), list)
    ):
        raise ValueError("Invalid saved genre snapshot format")
    decisions: GenreDecisions = {}
    seen: set[GenreKey] = set()
    for row in payload["decisions"]:
        if not isinstance(row, dict):
            raise ValueError("Invalid saved genre decision")
        artist, track, album = row.get("artist"), row.get("track"), row.get("album")
        genres, source = row.get("genres"), row.get("source")
        if (
            not all(isinstance(name, str) and name.strip() for name in (artist, track))
            or "album" not in row
            or (album is not None and not isinstance(album, str))
            or not isinstance(genres, list)
            or not all(isinstance(genre, str) and genre.strip() for genre in genres)
            or (genres and (not isinstance(source, str) or not source.strip()))
        ):
            raise ValueError("Invalid saved genre decision")
        key = artist, track, album if album and album.strip() else None
        if key in seen:
            raise ValueError("Duplicate saved genre context")
        seen.add(key)
        if genres:
            decisions[key] = genres, source
    return decisions
