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
from dataclasses import dataclass, field
from pathlib import Path

from src.pipeline.discogs_catalogue_search import artist_key, song_key, title_key

CHECK_INTERVAL = 5000
"""Number of records between calls to the disk-space and progress callbacks."""

_PERFORMER_ROLE_WORDS = ("performer", "vocal", "featuring", "feat", "remix")
"""Role words marking an extra-artist credit as a performer, featuring or remix credit."""
_VARIOUS_KEYS = frozenset({"various", "variousartists"})
"""``artist_key`` values that mark a Various Artists release."""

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
        song_key TEXT,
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
    "CREATE INDEX idx_tracks_song_key ON tracks(song_key)",
    "CREATE INDEX idx_credits_track_id ON credits(track_id)",
    "CREATE INDEX idx_credits_release_id ON credits(release_id)",
    "CREATE INDEX idx_artist_aliases_artist_id ON artist_aliases(artist_id)",
)


@dataclass
class CatalogueScope:
    """Selects which parts of the dumps a selective load keeps.

    All sets default to empty. Matching rules:

    - ``artist_ids``: Discogs artist IDs. A release whose primary artist has one
      of these IDs (or a name in ``selected_names``) is dedicated to that artist
      and keeps all its tracks, unless it is a compilation or split. Elsewhere,
      a track is kept when a performer, featuring or remix credit names one of
      these IDs, or when an explicit extra-artist track scope for such a credit
      points at it.
    - ``selected_names``: exact primary artist names (or name variations) used
      only for the dedicated-release check.
    - ``artist_keys``: candidate ``artist_key`` values. They never select a
      release on their own; they match only together with ``title_keys``.
    - ``title_keys``: ``title_key`` values of tracks. A track matches when its
      title key is listed and one of its performer credits, or the release's
      primary artist, has a key in ``artist_keys``.

    Collaborators are never expanded: only the rules above select tracks.
    Unscoped release-level extra credits do not attach to any track.
    """

    artist_ids: set[int] = field(default_factory=set)
    artist_keys: set[str] = field(default_factory=set)
    title_keys: set[str] = field(default_factory=set)
    selected_names: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class _Selection:
    """Which tracks of one release a selective load keeps.

    :param all_tracks: True when every track is kept.
    :param track_indexes: Indexes into the release's leaf tracks; used only when
        ``all_tracks`` is False.
    """

    all_tracks: bool
    track_indexes: frozenset[int]


def load_catalogue(
    db: sqlite3.Connection,
    sources: dict[str, Path],
    check_space: Callable[[], None],
    scope: CatalogueScope | None = None,
    progress: Callable[[int], None] | None = None,
) -> dict[str, int]:
    """Build the Discogs catalogue tables from gzipped XML dumps.

    The releases dump is required; ``masters`` and ``artists`` are optional.
    Dumps load in the order releases, masters, artists. The schema must not
    already exist in ``db``. The connection is committed on success and rolled
    back on failure, but it is never closed; the caller owns it.

    With ``scope`` the load is selective. Every release record is still read to
    the end of the dump, but only matching releases and tracks are written.
    Masters are written only when a kept release links to them, and artists
    only when they are in ``scope.artist_ids`` or are credited on a written row.
    Without ``scope`` the dumps load in full.

    :param db: Open SQLite connection to a scratch database. Tables are created
        on this connection.
    :param sources: Maps ``"releases"``, ``"masters"`` and/or ``"artists"`` to
        paths of ``.xml.gz`` dumps. ``"releases"`` is required; no other keys
        are accepted.
    :param check_space: Callable invoked periodically while streaming (every
        ``CHECK_INTERVAL`` records per dump), before each dump starts and before
        index creation. It should raise if free disk space is too low.
    :param scope: Optional selection rules. None loads everything.
    :param progress: Optional callable receiving the total number of records
        read so far across all dumps. Called every ``CHECK_INTERVAL`` records
        and at the end of each dump.
    :return: Row counts written, keyed by ``releases``, ``tracks``, ``credits``,
        ``masters``, ``artists`` and ``artist_aliases``. Selective loads also
        include ``releases_scanned``, the number of release records read.
    :raises ValueError: If ``releases`` is missing, an unknown source is given,
        the schema already exists, a dump has the wrong root element, a dump is
        malformed or truncated, or a record ID is duplicated or missing.
    """
    _validate_sources(sources)
    writer = _CatalogueWriter(db, check_space, scope, progress)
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

    Holds the connection, the callbacks, the optional scope and running row
    counts. It does not commit or close the connection; ``load_catalogue`` does
    that.
    """

    def __init__(
        self,
        db: sqlite3.Connection,
        check_space: Callable[[], None],
        scope: CatalogueScope | None = None,
        progress: Callable[[int], None] | None = None,
    ) -> None:
        """Store the connection, callbacks and optional scope.

        :param db: Open SQLite connection to write into.
        :param check_space: Disk-space callback, called periodically.
        :param scope: Selection rules for a selective load, or None.
        :param progress: Callback receiving total records read, or None.
        """
        self._db = db
        self._check_space = check_space
        self._scope = scope
        self._progress = progress
        self._records_read = 0
        self._relevant_master_ids: set[int] = set()
        self._supporting_artist_ids: set[int] = set()
        self.counts: dict[str, int] = dict.fromkeys(_COUNT_KEYS, 0)
        if scope is not None:
            self.counts["releases_scanned"] = 0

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
                    self._records_read += 1
                    if seen % CHECK_INTERVAL == 0:
                        self._check_space()
                        self._report_progress()
                self._report_progress()
        except (ET.ParseError, EOFError, gzip.BadGzipFile) as error:
            raise ValueError(
                f"Malformed or truncated {kind} dump {path}: {error}"
            ) from error

    def _report_progress(self) -> None:
        """Send the total records read so far to the progress callback, if any.

        :return: None.
        """
        if self._progress is not None:
            self._progress(self._records_read)

    def _write_release(self, element: ET.Element) -> None:
        """Write one release row with its tracks and credits.

        In a selective load, a release that matches no part of the scope is
        dropped before any row or JSON is built, and only the matching tracks
        are written.

        :param element: A parsed ``<release>`` element with all children.
        :return: None.
        :raises ValueError: If the release ID is missing or invalid.
        """
        release_id = _int(element.get("id"))
        if release_id is None:
            raise ValueError("A release record has no valid id attribute.")
        keep: set[int] | None = None
        if self._scope is not None:
            self.counts["releases_scanned"] += 1
            selection = _select_tracks(element, self._scope)
            if selection is None:
                return
            if not selection.all_tracks:
                keep = set(selection.track_indexes)
        released = _text(element, "released")
        master_id = _nonzero_int(_text(element, "master_id"))
        if self._scope is not None and master_id is not None:
            self._relevant_master_ids.add(master_id)
        self._db.execute(
            "INSERT INTO releases (id, master_id, title, year, country, formats, "
            "labels, genres, styles, released) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                release_id,
                master_id,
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
        positions = self._write_tracks(release_id, element, keep)
        self._write_credits(release_id, None, element, positions)

    def _write_tracks(
        self, release_id: int, element: ET.Element, keep: set[int] | None
    ) -> dict[str, list[int]]:
        """Write the tracks of one release, flattening nested sub-tracks.

        Heading tracks (those with ``sub_tracks``) are not stored; their
        children are. Track-level credits are written alongside each track.

        :param release_id: ID of the owning release.
        :param element: The parsed ``<release>`` element.
        :param keep: Indexes of the leaf tracks to write, or None to write all.
        :return: Maps a normalised position (for example ``"A1"``) to the track
            IDs carrying it, used to resolve explicit extra-artist scopes. Only
            written tracks appear.
        """
        positions: dict[str, list[int]] = {}
        tracklist = element.find("./tracklist")
        if tracklist is None:
            return positions
        for index, track in enumerate(_leaf_tracks(tracklist)):
            if keep is not None and index not in keep:
                continue
            title = _text(track, "title")
            position = _text(track, "position")
            cursor = self._db.execute(
                "INSERT INTO tracks (release_id, title, title_key, song_key, position, "
                "duration) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    release_id,
                    title,
                    title_key(title) if title else None,
                    song_key(title) if title else None,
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
        artist_id = _int(_text(artist, "id"))
        if self._scope is not None and artist_id is not None:
            self._supporting_artist_ids.add(artist_id)
        self._db.execute(
            "INSERT INTO credits (release_id, track_id, artist_id, name, name_key, "
            "variation, variation_key, role, kind, scope) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                release_id,
                track_id,
                artist_id,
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

        In a selective load only masters linked from a written release are kept.

        :param element: A parsed ``<master>`` element.
        :return: None.
        :raises ValueError: If the master ID is missing or invalid.
        """
        master_id = _int(element.get("id"))
        if master_id is None:
            raise ValueError("A master record has no valid id attribute.")
        if self._scope is not None and master_id not in self._relevant_master_ids:
            return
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
        if self._scope is not None and not (
            artist_id in self._scope.artist_ids
            or artist_id in self._supporting_artist_ids
        ):
            return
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


def _leaf_tracks(tracklist: ET.Element) -> list[ET.Element]:
    """Return the storable tracks of a tracklist, flattening sub-tracks.

    The order matches the order in which ``_CatalogueWriter`` writes tracks, so
    indexes returned by ``_select_tracks`` line up with written rows.

    :param tracklist: The ``<tracklist>`` element of a release.
    :return: Non-heading ``<track>`` elements in document order.
    """
    return [
        track for track in tracklist.iter("track") if track.find("./sub_tracks") is None
    ]


def _select_tracks(element: ET.Element, scope: CatalogueScope) -> _Selection | None:
    """Decide which parts of one release a selective load keeps.

    A release whose primary artist is in scope keeps every track unless it is a
    split or compilation. Otherwise only tracks that match the scope are kept,
    along with tracks reached by an explicit extra-artist track scope for a
    scoped performer or remix credit.

    :param element: A parsed ``<release>`` element with all children.
    :param scope: The selection rules.
    :return: The selection, or None when the release matches nothing.
    """
    tracklist = element.find("./tracklist")
    tracks = _leaf_tracks(tracklist) if tracklist is not None else []
    primary = element.findall("./artists/artist")
    if any(_matches_selected_artist(artist, scope) for artist in primary) and not (
        _is_split_or_compilation(element, primary)
    ):
        return _Selection(all_tracks=True, track_indexes=frozenset())

    positions: dict[str, list[int]] = {}
    for index, track in enumerate(tracks):
        position = _text(track, "position")
        if position:
            positions.setdefault(_position_key(position), []).append(index)
    indexes: set[int] = set()
    for artist in element.findall("./extraartists/artist"):
        artist_id = _artist_id(artist)
        scope_text = _text(artist, "tracks")
        if (
            scope_text
            and artist_id is not None
            and artist_id in scope.artist_ids
            and _is_performer_role(_text(artist, "role"))
        ):
            indexes.update(_scope_track_ids(scope_text, positions))
    for index, track in enumerate(tracks):
        if _track_matches(track, primary, scope):
            indexes.add(index)
    if not indexes:
        return None
    return _Selection(all_tracks=False, track_indexes=frozenset(indexes))


def _track_matches(
    track: ET.Element, primary: list[ET.Element], scope: CatalogueScope
) -> bool:
    """Check whether one track matches the scope by ID or by title and name.

    Only performer, featuring and remix credits count. A track matches when a
    credit has a scoped artist ID, or when its title key is in the scope and a
    performer credit or the release's primary artist has a key in
    ``scope.artist_keys``.

    :param track: A ``<track>`` element.
    :param primary: The release's primary ``<artist>`` elements.
    :param scope: The selection rules.
    :return: True when the track should be kept.
    """
    credits = track.findall("./artists/artist") + [
        artist
        for artist in track.findall("./extraartists/artist")
        if _is_performer_role(_text(artist, "role"))
    ]
    for artist in credits:
        artist_id = _artist_id(artist)
        if artist_id is not None and artist_id in scope.artist_ids:
            return True
    primary_keys = (
        _credit_keys(primary[0]) if len(primary) == 1 and not credits else set()
    )
    if not scope.artist_keys and not primary_keys:
        return False
    title = _text(track, "title")
    if not title or not ({title_key(title), song_key(title)} & scope.title_keys):
        return False
    return bool(primary_keys & scope.artist_keys) or any(
        _credit_keys(artist) & scope.artist_keys for artist in credits
    )


def _matches_selected_artist(artist: ET.Element, scope: CatalogueScope) -> bool:
    """Check whether a primary artist is a scoped ID or a selected name.

    :param artist: An ``<artist>`` element from the release's primary credits.
    :param scope: The selection rules.
    :return: True when the artist ID is scoped or its name or variation is
        listed in ``scope.selected_names``.
    """
    artist_id = _artist_id(artist)
    if artist_id is not None:
        return artist_id in scope.artist_ids
    names = {_text(artist, "name"), _text(artist, "anv")}
    return any(artist_key(name) in scope.selected_names for name in names if name)


def _is_split_or_compilation(element: ET.Element, primary: list[ET.Element]) -> bool:
    """Check whether a release is a split, a compilation or a Various release.

    :param element: A parsed ``<release>`` element.
    :param primary: The release's primary ``<artist>`` elements.
    :return: True for several primary artists, a Various artist, or a format
        described as a compilation.
    """
    if len(primary) > 1:
        return True
    if any(
        artist_key(_text(artist, "name") or "") in _VARIOUS_KEYS for artist in primary
    ):
        return True
    descriptions = _texts(element, "./formats/format/descriptions/description")
    return any(text.lower() == "compilation" for text in descriptions)


def _credit_keys(artist: ET.Element) -> set[str]:
    """Return the normalised name and variation keys of one credit.

    :param artist: An ``<artist>`` element.
    :return: Non-empty ``artist_key`` values for the name and variation.
    """
    keys = {
        artist_key(_text(artist, "name") or ""),
        artist_key(_text(artist, "anv") or ""),
    }
    keys.discard("")
    return keys


def _artist_id(artist: ET.Element) -> int | None:
    """Return the Discogs artist ID of one credit.

    :param artist: An ``<artist>`` element.
    :return: The integer ID, or None when missing or invalid.
    """
    return _int(_text(artist, "id"))


def _is_performer_role(role: str | None) -> bool:
    """Check whether an extra-artist role is a performer, featuring or remix role.

    :param role: Role text as supplied, or None.
    :return: True when the role contains one of the performer role words.
    """
    if not role:
        return False
    lowered = role.lower()
    return any(word in lowered for word in _PERFORMER_ROLE_WORDS)
