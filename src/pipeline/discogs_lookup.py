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
            for artist in artists:
                for key in keys.get((title, artist), []):
                    result = results[key]
                    result["ambiguous"] = result["matched"]
                    result["matched"] = True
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

    :param path: Path to a successfully built lookup.
    :return: Album pair to match, ambiguity, genre and style information.
    """
    with path.open(encoding="utf-8") as stream:
        records = json.load(stream)
    return {
        (record["albumName"], record["artistName"]): {
            key: record[key] for key in ("matched", "ambiguous", "genres", "styles")
        }
        for record in records
    }
