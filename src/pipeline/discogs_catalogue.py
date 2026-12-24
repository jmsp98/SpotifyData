"""Stream Discogs XML dumps into a local SQLite catalogue.

The importer reads gzipped releases, masters and artists dumps with
``iterparse``, freeing each top-level record as soon as it is written. Only the
releases dump is required. Masters and artists are optional and enrich the
catalogue without changing release rows.

Tables written:

- ``releases``: one row per release; list metadata (formats, labels, genres,
  styles) is stored as JSON text.
- ``tracks``: one row per track, including tracks nested under heading tracks
  (``sub_tracks``). Heading rows themselves are skipped.
- ``credits``: release-level (``track_id`` NULL) and track-level credits. Kind
  is ``primary`` for credited artists and ``extra`` for extra artists. The
  ``scope`` column keeps an explicit extra-artist track scope as supplied.
- ``masters``, ``artists`` and ``artist_aliases``: documented aliases are links
  between artist IDs, never merged profiles.

Titles and names are normalised with ``title_key`` and ``artist_key`` from
``discogs_catalogue_search``.
"""

import gzip
import json
import re
import sqlite3
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator
from pathlib import Path

from src.pipeline.discogs_catalogue_search import artist_key, title_key

CHECK_INTERVAL = 5000
"""Number of records between calls to the disk-space callback during a dump."""

_LOAD_ORDER = ("releases", "masters", "artists")
_DUMP_TAGS = {
    "releases": ("releases", "release"),
    "masters": ("masters", "master"),
    "artists": ("artists", "artist"),
}
_COUNT_KEYS = (
    "releases",
    "tracks",
    "credits",
    "masters",
    "artists",
    "artist_aliases",
)
_TABLES = ("releases", "masters", "artists", "artist_aliases", "tracks", "credits")

_SCHEMA = (
    """CREATE TABLE releases (
        id INTEGER PRIMARY KEY,
        master_id INTEGER,
        title TEXT,
        year INTEGER,
        country TEXT,
        formats TEXT NOT NULL,
        labels TEXT NOT NULL,
        genres TEXT NOT NULL,
        styles TEXT NOT NULL,
        released TEXT
    )""",
    """CREATE TABLE masters (
        id INTEGER PRIMARY KEY,
        main_release_id INTEGER,
        title TEXT,
        year INTEGER,
        genres TEXT NOT NULL,
        styles TEXT NOT NULL,
        artists TEXT NOT NULL
    )""",
    """CREATE TABLE artists (
        id INTEGER PRIMARY KEY,
        name TEXT,
        name_key TEXT,
        name_variations TEXT NOT NULL
    )""",
    """CREATE TABLE artist_aliases (
        id INTEGER PRIMARY KEY,
        artist_id INTEGER NOT NULL,
        alias_id INTEGER NOT NULL,
        name TEXT
    )""",
    """CREATE TABLE tracks (
        id INTEGER PRIMARY KEY,
        release_id INTEGER NOT NULL,
        title TEXT,
        title_key TEXT,
        position TEXT,
        duration TEXT
    )""",
    """CREATE TABLE credits (
        id INTEGER PRIMARY KEY,
        release_id INTEGER NOT NULL,
        track_id INTEGER,
        artist_id INTEGER,
        name TEXT,
        name_key TEXT,
        variation TEXT,
        variation_key TEXT,
        role TEXT,
        kind TEXT NOT NULL CHECK (kind IN ('primary', 'extra')),
        scope TEXT
    )""",
)

_INDEXES = (
    "CREATE INDEX idx_tracks_title_key ON tracks(title_key)",
    "CREATE INDEX idx_credits_track_id ON credits(track_id)",
    "CREATE INDEX idx_credits_release_id ON credits(release_id)",
    "CREATE INDEX idx_artist_aliases_artist_id ON artist_aliases(artist_id)",
)


def load_catalogue(
    db: sqlite3.Connection,
    sources: dict[str, Path],
    check_space: Callable[[], None],
) -> dict[str, int]:
    """Build the Discogs catalogue tables from gzipped XML dumps.

    The releases dump is required; ``masters`` and ``artists`` are optional.
    Dumps load in the order releases, masters, artists. The schema must not
    already exist in ``db``. The connection is committed on success and rolled
    back on failure, but it is never closed; the caller owns it.

    :param db: Open SQLite connection to a scratch database. Tables are created
        on this connection.
    :param sources: Maps ``"releases"``, ``"masters"`` and/or ``"artists"`` to
        paths of ``.xml.gz`` dumps. ``"releases"`` is required; no other keys
        are accepted.
    :param check_space: Callable invoked periodically while streaming (every
        ``CHECK_INTERVAL`` records per dump), before each dump starts and before
        index creation. It should raise if free disk space is too low.
    :return: Row counts written, keyed by ``releases``, ``tracks``, ``credits``,
        ``masters``, ``artists`` and ``artist_aliases``.
    :raises ValueError: If ``releases`` is missing, an unknown source is given,
        the schema already exists, a dump has the wrong root element, a dump is
        malformed or truncated, or a record ID is duplicated or missing.
    """
    _validate_sources(sources)
    writer = _CatalogueWriter(db, check_space)
    try:
        writer.create_schema()
        for kind in _LOAD_ORDER:
            if kind in sources:
                writer.load_dump(kind, Path(sources[kind]))
        writer.create_indexes()
        db.commit()
    except BaseException:
        db.rollback()
        raise
    return dict(writer.counts)


def _validate_sources(sources: dict[str, Path]) -> None:
    """Check that the source mapping names a releases dump and nothing else.

    :param sources: Source mapping as passed to ``load_catalogue``.
    :return: None.
    :raises ValueError: If ``releases`` is missing or an unknown key is present.
    """
    if "releases" not in sources:
        raise ValueError("A releases dump is required to build the catalogue.")
    unknown = sorted(set(sources) - set(_LOAD_ORDER))
    if unknown:
        raise ValueError(f"Unknown catalogue source(s): {', '.join(unknown)}.")


class _CatalogueWriter:
    """Write streamed Discogs records into the catalogue tables.

    Holds the connection, the disk-space callback and running row counts. It
    does not commit or close the connection; ``load_catalogue`` does that.
    """

    def __init__(self, db: sqlite3.Connection, check_space: Callable[[], None]) -> None:
        """Store the connection and disk-space callback.

        :param db: Open SQLite connection to write into.
        :param check_space: Disk-space callback, called periodically.
        """
        self._db = db
        self._check_space = check_space
        self.counts: dict[str, int] = dict.fromkeys(_COUNT_KEYS, 0)

    def create_schema(self) -> None:
        """Create all catalogue tables on an empty database.

        Opens a transaction when none is active so a failed load also removes
        the schema it created.

        :return: None.
        :raises ValueError: If any catalogue table already exists.
        """
        existing = {
            row[0]
            for row in self._db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        clashes = sorted(existing.intersection(_TABLES))
        if clashes:
            raise ValueError(
                "Catalogue tables already exist; build into an empty database "
                f"(found: {', '.join(clashes)})."
            )
        if not self._db.in_transaction:
            self._db.execute("BEGIN")
        for statement in _SCHEMA:
            self._db.execute(statement)

    def create_indexes(self) -> None:
        """Create the lookup indexes after all rows are written.

        Calls the disk-space callback before each index is built.

        :return: None.
        """
        for statement in _INDEXES:
            self._check_space()
            self._db.execute(statement)

    def load_dump(self, kind: str, path: Path) -> None:
        """Stream one gzipped XML dump and write each top-level record.

        Each record is written at its ``end`` event, then cleared along with
        its parent root so earlier records are not retained in memory.

        :param kind: ``"releases"``, ``"masters"`` or ``"artists"``.
        :param path: Path to the ``.xml.gz`` dump.
        :return: None.
        :raises ValueError: On a wrong root element, malformed or truncated
            input, or a duplicate or missing record ID.
        """
        root_tag, record_tag = _DUMP_TAGS[kind]
        writers = {
            "releases": self._write_release,
            "masters": self._write_master,
            "artists": self._write_artist,
        }
        self._check_space()
        try:
            with gzip.open(path, "rb") as stream:
                events = ET.iterparse(stream, events=("start", "end"))
                root = _read_root(events, root_tag, path)
                seen = 0
                for event, element in events:
                    if event != "end" or element.tag != record_tag:
                        continue
                    try:
                        writers[kind](element)
                    except sqlite3.IntegrityError as error:
                        raise ValueError(
                            f"Duplicate or invalid {kind} record in {path}: {error}"
                        ) from error
                    element.clear()
                    root.clear()
                    seen += 1
                    if seen % CHECK_INTERVAL == 0:
                        self._check_space()
        except (ET.ParseError, EOFError, gzip.BadGzipFile) as error:
            raise ValueError(
                f"Malformed or truncated {kind} dump {path}: {error}"
            ) from error

    def _write_release(self, element: ET.Element) -> None:
        """Write one release row with its tracks and credits.

        :param element: A parsed ``<release>`` element with all children.
        :return: None.
        :raises ValueError: If the release ID is missing or invalid.
        """
        release_id = _int(element.get("id"))
        if release_id is None:
            raise ValueError("A release record has no valid id attribute.")
        released = _text(element, "released")
        self._db.execute(
            "INSERT INTO releases (id, master_id, title, year, country, formats, "
            "labels, genres, styles, released) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                release_id,
                _nonzero_int(_text(element, "master_id")),
                _text(element, "title"),
                _year(released),
                _text(element, "country"),
                json.dumps(_formats(element), ensure_ascii=False),
                json.dumps(_labels(element), ensure_ascii=False),
                json.dumps(_texts(element, "./genres/genre"), ensure_ascii=False),
                json.dumps(_texts(element, "./styles/style"), ensure_ascii=False),
                released,
            ),
        )
        self.counts["releases"] += 1
        positions = self._write_tracks(release_id, element)
        self._write_credits(release_id, None, element, positions)

    def _write_tracks(
        self, release_id: int, element: ET.Element
    ) -> dict[str, list[int]]:
        """Write the tracks of one release, flattening nested sub-tracks.

        Heading tracks (those with ``sub_tracks``) are not stored; their
        children are. Track-level credits are written alongside each track.

        :param release_id: ID of the owning release.
        :param element: The parsed ``<release>`` element.
        :return: Maps a normalised position (for example ``"A1"``) to the track
            IDs carrying it, used to resolve explicit extra-artist scopes.
        """
        positions: dict[str, list[int]] = {}
        tracklist = element.find("./tracklist")
        if tracklist is None:
            return positions
        for track in tracklist.iter("track"):
            if track.find("./sub_tracks") is not None:
                continue
            title = _text(track, "title")
            position = _text(track, "position")
            cursor = self._db.execute(
                "INSERT INTO tracks (release_id, title, title_key, position, "
                "duration) VALUES (?, ?, ?, ?, ?)",
                (
                    release_id,
                    title,
                    title_key(title) if title else None,
                    position,
                    _text(track, "duration"),
                ),
            )
            track_id = cursor.lastrowid
            if track_id is None:
                raise ValueError("SQLite did not return a track id.")
            self.counts["tracks"] += 1
            if position:
                positions.setdefault(_position_key(position), []).append(track_id)
            self._write_credits(release_id, track_id, track, None)
        return positions

    def _write_credits(
        self,
        release_id: int,
        track_id: int | None,
        container: ET.Element,
        positions: dict[str, list[int]] | None,
    ) -> None:
        """Write primary and extra credits found under one container element.

        Release-level extra artists with an explicit ``tracks`` scope are written
        against each matching track. An unmatched scope keeps the release-level
        row and its scope text.

        :param release_id: ID of the owning release.
        :param track_id: Track ID for track-level credits, or None for
            release-level credits.
        :param container: A ``<release>`` or ``<track>`` element.
        :param positions: Track IDs by normalised position, or None when the
            container is a track.
        :return: None.
        """
        for artist in container.findall("./artists/artist"):
            self._insert_credit(release_id, track_id, artist, "primary", None, None)
        for artist in container.findall("./extraartists/artist"):
            role = _text(artist, "role")
            scope = _text(artist, "tracks")
            targets = _scope_track_ids(scope, positions) if scope and positions else []
            if targets:
                for target in targets:
                    self._insert_credit(
                        release_id, target, artist, "extra", role, scope
                    )
            else:
                self._insert_credit(release_id, track_id, artist, "extra", role, scope)

    def _insert_credit(
        self,
        release_id: int,
        track_id: int | None,
        artist: ET.Element,
        kind: str,
        role: str | None,
        scope: str | None,
    ) -> None:
        """Insert one credit row, keeping the name variation separate.

        :param release_id: ID of the owning release.
        :param track_id: Track ID, or None for a release-level credit.
        :param artist: An ``<artist>`` element with ``id``, ``name`` and ``anv``.
        :param kind: ``"primary"`` or ``"extra"``.
        :param role: Extra-artist role text as supplied, or None.
        :param scope: Explicit track scope text as supplied, or None.
        :return: None. Credits without a name are skipped.
        """
        name = _text(artist, "name")
        if name is None:
            return
        variation = _text(artist, "anv")
        self._db.execute(
            "INSERT INTO credits (release_id, track_id, artist_id, name, name_key, "
            "variation, variation_key, role, kind, scope) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                release_id,
                track_id,
                _int(_text(artist, "id")),
                name,
                artist_key(name),
                variation,
                artist_key(variation) if variation else None,
                role,
                kind,
                scope,
            ),
        )
        self.counts["credits"] += 1

    def _write_master(self, element: ET.Element) -> None:
        """Write one master row, including its main release ID.

        :param element: A parsed ``<master>`` element.
        :return: None.
        :raises ValueError: If the master ID is missing or invalid.
        """
        master_id = _int(element.get("id"))
        if master_id is None:
            raise ValueError("A master record has no valid id attribute.")
        self._db.execute(
            "INSERT INTO masters (id, main_release_id, title, year, genres, styles, artists) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                master_id,
                _nonzero_int(_text(element, "main_release")),
                _text(element, "title"),
                _nonzero_int(_text(element, "year")),
                json.dumps(_texts(element, "./genres/genre"), ensure_ascii=False),
                json.dumps(_texts(element, "./styles/style"), ensure_ascii=False),
                json.dumps(
                    [
                        {
                            "id": _int(_text(artist, "id")),
                            "name": _text(artist, "name"),
                            "variation": _text(artist, "anv"),
                        }
                        for artist in element.findall("./artists/artist")
                    ],
                    ensure_ascii=False,
                ),
            ),
        )
        self.counts["masters"] += 1

    def _write_artist(self, element: ET.Element) -> None:
        """Write one artist profile and links to its documented aliases.

        Aliases are stored as links to other artist IDs. They do not merge
        profiles.

        :param element: A parsed ``<artist>`` element from the artists dump.
        :return: None.
        :raises ValueError: If the artist ID is missing or invalid.
        """
        artist_id = _int(_text(element, "id"))
        if artist_id is None:
            raise ValueError("An artist record has no valid id element.")
        name = _text(element, "name")
        self._db.execute(
            "INSERT INTO artists (id, name, name_key, name_variations) VALUES (?, ?, ?, ?)",
            (
                artist_id,
                name,
                artist_key(name) if name else None,
                json.dumps(
                    _texts(element, "./namevariations/name"), ensure_ascii=False
                ),
            ),
        )
        self.counts["artists"] += 1
        for alias in element.findall("./aliases/name"):
            alias_id = _int(alias.get("id"))
            alias_name = (alias.text or "").strip() or None
            if alias_id is None:
                continue
            self._db.execute(
                "INSERT INTO artist_aliases (artist_id, alias_id, name) "
                "VALUES (?, ?, ?)",
                (artist_id, alias_id, alias_name),
            )
            self.counts["artist_aliases"] += 1


def _read_root(
    events: Iterator[tuple[str, ET.Element]], root_tag: str, path: Path
) -> ET.Element:
    """Return the root element of a dump after checking its tag.

    :param events: The ``iterparse`` event iterator, not yet consumed.
    :param root_tag: Required root tag, for example ``"releases"``.
    :param path: Dump path, used in error messages.
    :return: The root element, whose children are cleared as records are written.
    :raises ValueError: If the document is empty or the root tag is wrong.
    """
    try:
        _, root = next(events)
    except (StopIteration, ET.ParseError) as error:
        raise ValueError(f"Dump {path} contains no XML root element.") from error
    if root.tag != root_tag:
        raise ValueError(f"Dump {path} has root <{root.tag}>; expected <{root_tag}>.")
    return root


def _formats(element: ET.Element) -> list[dict[str, object]]:
    """Collect a release's formats with quantity, text and descriptors.

    :param element: A parsed ``<release>`` element.
    :return: One dict per format with ``name``, ``qty``, ``text`` and
        ``descriptions`` keys. Missing attributes are None.
    """
    formats: list[dict[str, object]] = []
    for item in element.findall("./formats/format"):
        formats.append(
            {
                "name": item.get("name"),
                "qty": item.get("qty"),
                "text": item.get("text"),
                "descriptions": _texts(item, "./descriptions/description"),
            }
        )
    return formats


def _labels(element: ET.Element) -> list[dict[str, object]]:
    """Collect a release's label credits with IDs, names and catalogue numbers.

    :param element: A parsed ``<release>`` element.
    :return: One dict per label with ``id`` (int or None), ``name`` and ``catno``.
    """
    return [
        {
            "id": _int(item.get("id")),
            "name": item.get("name"),
            "catno": item.get("catno"),
        }
        for item in element.findall("./labels/label")
    ]


def _texts(element: ET.Element, path: str) -> list[str]:
    """Return the non-empty stripped text of every match under ``element``.

    :param element: Parent element to search.
    :param path: ElementTree path to the matching children.
    :return: Stripped texts in document order, excluding empty values.
    """
    values = [(item.text or "").strip() for item in element.findall(path)]
    return [value for value in values if value]


def _text(element: ET.Element, path: str) -> str | None:
    """Return the stripped text of the first child at ``path``, or None.

    :param element: Parent element to search.
    :param path: ElementTree path to a child element, or ``"."`` for itself.
    :return: Stripped text, or None when the child is missing or blank.
    """
    child = element.find(path)
    if child is None or child.text is None:
        return None
    return child.text.strip() or None


def _int(value: str | None) -> int | None:
    """Parse an integer from XML text.

    :param value: Raw text such as ``"123"``, or None.
    :return: The integer, or None when the text is missing or not an integer.
    """
    if value is None:
        return None
    try:
        return int(value.strip())
    except ValueError:
        return None


def _nonzero_int(value: str | None) -> int | None:
    """Parse an integer ID, treating Discogs' zero placeholder as missing.

    :param value: Raw text such as ``"123"``, ``"0"`` or None.
    :return: The positive integer, or None for missing, zero or invalid text.
    """
    parsed = _int(value)
    return parsed if parsed else None


def _year(released: str | None) -> int | None:
    """Return the year from a release date kept as supplied.

    :param released: Date text such as ``"2001-03-04"``, ``"2001"`` or
        ``"2001-00-00"``, or None.
    :return: The four-digit year, or None if the text does not start with one.
    """
    if not released:
        return None
    match = re.match(r"([1-9][0-9]{3})(?:-|$)", released)
    return int(match.group(1)) if match else None


def _position_key(position: str) -> str:
    """Normalise a track position for matching explicit extra-artist scopes.

    :param position: Raw position text such as ``"A1"`` or ``"1"``.
    :return: The upper-case position with internal whitespace removed.
    """
    return re.sub(r"\s+", "", position).upper()


def _scope_track_ids(
    scope: str | None, positions: dict[str, list[int]] | None
) -> list[int]:
    """Resolve an extra-artist ``tracks`` scope to track IDs.

    The scope is a comma-separated list of positions. Tokens that match no track
    are ignored; the caller keeps the release-level credit when nothing matches.

    :param scope: Raw scope text such as ``"A1, A2"``, or None.
    :param positions: Track IDs by normalised position for the release.
    :return: Matching track IDs in scope order, without duplicates.
    """
    if not scope or not positions:
        return []
    matched: list[int] = []
    for token in scope.split(","):
        key = _position_key(token)
        for track_id in positions.get(key, []):
            if track_id not in matched:
                matched.append(track_id)
    return matched
