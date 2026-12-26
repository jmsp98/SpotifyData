"""Build and read a local album classification lookup from Discogs masters."""

import gzip
import json
import os
import re
import stat
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd


def _normalise(value: str, *, artist: bool = False) -> str:
    """Normalise Unicode, case and whitespace; remove Discogs artist disambiguators."""
    value = " ".join(unicodedata.normalize("NFC", value).casefold().split())
    return re.sub(r"\s+\([0-9]+\)$", "", value) if artist else value


def _parse_year(text: str) -> int | None:
    """Return a master year only if it is a plain 4-digit positive year.

    :param text: Raw text of a master's year element.
    :return: The year as an integer from 1000 to 9999, or None if invalid.
    """
    text = text.strip()
    return int(text) if re.fullmatch(r"[1-9][0-9]{3}", text) else None


def _master_year(element: ET.Element) -> int | None:
    """Return the single valid year of one master, if it has exactly one.

    :param element: A parsed Discogs master element.
    :return: The year, or None when the year is missing, repeated or invalid.
    """
    years = element.findall("./year")
    if len(years) != 1:
        return None
    return _parse_year(years[0].text or "")


def build_discogs_lookup(dump: Path, history: pd.DataFrame, destination: Path) -> None:
    """Replace the lookup after successfully scanning a gzipped masters dump.

    :param dump: Path to the local gzipped masters XML.
    :param history: History before artist-role expansion, with albumName and artistName.
    :param destination: Lookup file to replace atomically.
    :return: None. Input and filesystem errors propagate without replacing the lookup.
    """
    if not stat.S_ISDIR(destination.parent.stat().st_mode):
        raise NotADirectoryError(
            f"Lookup parent is not a directory: {destination.parent}"
        )
    if not os.access(destination.parent, os.W_OK | os.X_OK):
        raise PermissionError(f"Lookup parent is not writable: {destination.parent}")
    if dump.resolve() == destination.resolve() or (
        dump.exists() and destination.exists() and os.path.samefile(dump, destination)
    ):
        raise ValueError("Lookup destination must differ from the masters dump")
    albums = history[["albumName", "artistName"]].dropna().drop_duplicates()
    results = {
        (album, artist): {
            "matched": False,
            "ambiguous": False,
            "genres": [],
            "styles": [],
            "year": None,
        }
        for album, artist in albums.itertuples(index=False, name=None)
        if isinstance(album, str)
        and _normalise(album)
        and isinstance(artist, str)
        and _normalise(artist, artist=True)
    }
    keys: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for album, artist in results:
        key = (_normalise(album), _normalise(artist, artist=True))
        keys.setdefault(key, []).append((album, artist))
    # Years seen on matching masters; any master without a valid year makes the
    # album's year unknown, so a year is only surfaced when all candidates agree.
    years: dict[tuple[str, str], set[int]] = {key: set() for key in results}
    unknown_years: set[tuple[str, str]] = set()
    with gzip.open(dump, "rb") as stream:
        events = ET.iterparse(stream, events=("start", "end"))
        _, root = next(events)
        if root.tag != "masters":
            raise ValueError("Expected a Discogs masters XML document")
        depth = 1
        for event, element in events:
            if event == "start":
                depth += 1
                if depth == 2 and element.tag != "master":
                    raise ValueError("Unexpected element in Discogs masters XML")
                continue
            depth -= 1
            if depth != 1 or element.tag != "master":
                continue
            title = _normalise(element.findtext("title") or "")
            artists = {
                _normalise(artist.text, artist=True)
                for artist in element.findall("./artists/artist/name")
                if artist.text
            }
            artists.discard("")
            if not title or not artists:
                root.remove(element)
                element.clear()
                continue
            master_year = _master_year(element)
            for artist in artists:
                for key in keys.get((title, artist), []):
                    result = results[key]
                    result["ambiguous"] = result["matched"]
                    result["matched"] = True
                    if master_year is None:
                        unknown_years.add(key)
                    else:
                        years[key].add(master_year)
                    result["genres"] = sorted(
                        set(result["genres"])
                        | {
                            e.text.strip()
                            for e in element.findall("./genres/genre")
                            if e.text and e.text.strip()
                        }
                    )
                    result["styles"] = sorted(
                        set(result["styles"])
                        | {
                            e.text.strip()
                            for e in element.findall("./styles/style")
                            if e.text and e.text.strip()
                        }
                    )
            root.remove(element)
            element.clear()

    for key, result in results.items():
        found = years[key]
        if result["matched"] and key not in unknown_years and len(found) == 1:
            result["year"] = next(iter(found))
    records = [
        {"albumName": album, "artistName": artist, **result}
        for (album, artist), result in results.items()
    ]
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=destination.parent,
            prefix=".discogs-lookup-private-",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            json.dump(records, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def read_discogs_lookup(path: Path) -> dict[tuple[str, str], dict]:
    """Read an existing lookup indexed by its original album and artist pair.

    Lookups written before the ``year`` field existed lack it and raise
    ``KeyError``, so callers treat them as absent and rebuild them.

    :param path: Path to a successfully built lookup.
    :return: Album pair to match, ambiguity, genre, style and year information.
    :raises ValueError: If a record carries an invalid year.
    """
    with path.open(encoding="utf-8") as stream:
        return decode_discogs_lookup(json.load(stream))


def decode_discogs_lookup(records: object) -> dict[tuple[str, str], dict]:
    """Index album metadata read from either a lookup or a genre snapshot."""
    if not isinstance(records, list):
        raise ValueError("Invalid Discogs album lookup")
    lookup = {}
    for record in records:
        year = record["year"]
        if year is not None and (
            not isinstance(year, int)
            or isinstance(year, bool)
            or not 1000 <= year <= 9999
        ):
            raise ValueError(f"Invalid year in Discogs lookup: {year!r}")
        lookup[(record["albumName"], record["artistName"])] = {
            key: record[key]
            for key in ("matched", "ambiguous", "genres", "styles", "year")
        }
    return lookup
