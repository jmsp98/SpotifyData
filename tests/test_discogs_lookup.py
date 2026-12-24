"""Exercise the local lookup with synthetic history and masters only."""

import gzip
import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd
import pytest

from src.pipeline.discogs_lookup import build_discogs_lookup, read_discogs_lookup


def test_build_matches_album_and_artist_pair(tmp_path: Path) -> None:
    dump = tmp_path / "masters.xml.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write(
            "<masters><master id='1'><artists><artist><name>Artist A</name>"
            "</artist></artists><title>Shared</title><genres><genre>Rock</genre>"
            "</genres><styles><style>Indie Rock</style></styles></master></masters>"
        )
    history = pd.DataFrame(
        {"albumName": ["Shared", "Shared"], "artistName": ["Artist A", "Artist B"]}
    )
    lookup = tmp_path / "lookup.json"

    build_discogs_lookup(dump, history, lookup)

    assert read_discogs_lookup(lookup) == {
        ("Shared", "Artist A"): {
            "matched": True,
            "ambiguous": False,
            "genres": ["Rock"],
            "styles": ["Indie Rock"],
            "year": None,
        },
        ("Shared", "Artist B"): {
            "matched": False,
            "ambiguous": False,
            "genres": [],
            "styles": [],
            "year": None,
        },
    }


def test_normalised_ambiguous_masters_union_labels_once_per_master(
    tmp_path: Path,
) -> None:
    dump = tmp_path / "masters.xml.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write(
            "<masters>"
            "<master id='1'><artists><artist><name>Caf\u00e9 (2)</name></artist>"
            "<artist><name>CAF\u00c9</name></artist></artists><title>  First   ALBUM </title>"
            "<genres><genre>Rock</genre></genres><styles><style>Indie</style></styles></master>"
            "<master id='2'><artists><artist><name>Caf\u00e9</name></artist></artists>"
            "<title>First Album</title><genres><genre>Pop</genre><genre>Rock</genre>"
            "</genres><styles><style>Alternative</style></styles></master>"
            "<master id='3'><artists><artist><name>Solo</name></artist>"
            "<artist><name>Solo (2)</name></artist></artists><title>Only</title></master>"
            "</masters>"
        )
    history = pd.DataFrame(
        {"albumName": ["First Album", "Only"], "artistName": ["Cafe\u0301", "Solo"]}
    )
    lookup = tmp_path / "lookup.json"

    build_discogs_lookup(dump, history, lookup)

    assert read_discogs_lookup(lookup) == {
        ("First Album", "Cafe\u0301"): {
            "matched": True,
            "ambiguous": True,
            "genres": ["Pop", "Rock"],
            "styles": ["Alternative", "Indie"],
            "year": None,
        },
        ("Only", "Solo"): {
            "matched": True,
            "ambiguous": False,
            "genres": [],
            "styles": [],
            "year": None,
        },
    }


def test_refresh_replaces_lookup_for_changed_history(tmp_path: Path) -> None:
    dump = tmp_path / "masters.xml.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write(
            "<masters><master><artists><artist><name>Artist</name></artist></artists>"
            "<title>New</title><genres><genre>Electronic</genre></genres></master></masters>"
        )
    lookup = tmp_path / "lookup.json"
    build_discogs_lookup(
        dump, pd.DataFrame({"albumName": ["Old"], "artistName": ["Artist"]}), lookup
    )

    build_discogs_lookup(
        dump,
        pd.DataFrame({"albumName": ["New", "New"], "artistName": ["Artist", "Artist"]}),
        lookup,
    )

    assert read_discogs_lookup(lookup) == {
        ("New", "Artist"): {
            "matched": True,
            "ambiguous": False,
            "genres": ["Electronic"],
            "styles": [],
            "year": None,
        }
    }


def test_equivalent_history_pairs_and_missing_values(tmp_path: Path) -> None:
    dump = tmp_path / "masters.xml.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write(
            "<masters><master><artists><artist><name>Artist</name></artist></artists>"
            "<title>Album</title><year>1999</year><styles><style>House</style>"
            "</styles></master></masters>"
        )
    lookup = tmp_path / "lookup.json"
    history = pd.DataFrame(
        {
            "albumName": ["Album", " ALBUM ", None, "   "],
            "artistName": ["Artist", "artist", "Artist", "Artist"],
            "year": [2020, 2021, 2022, 2023],
        }
    )

    build_discogs_lookup(dump, history, lookup)

    result = {
        "matched": True,
        "ambiguous": False,
        "genres": [],
        "styles": ["House"],
        "year": 1999,
    }
    assert read_discogs_lookup(lookup) == {
        ("Album", "Artist"): result,
        (" ALBUM ", "artist"): result,
    }


def test_incomplete_masters_are_skipped_around_valid_matches(tmp_path: Path) -> None:
    dump = tmp_path / "masters.xml.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write(
            "<masters><master/><master><title>Album</title></master>"
            "<master><artists><artist><name>Artist</name></artist></artists></master>"
            "<master><title>  </title><artists><artist><name>Artist</name></artist>"
            "</artists></master><master><title>Album</title><artists><artist>"
            "<name>  </name></artist></artists></master>"
            "<master><title>Album</title><artists><artist><name>Artist</name></artist>"
            "</artists><genres><genre>Rock</genre></genres></master>"
            "<master><artists/></master></masters>"
        )
    history = pd.DataFrame({"albumName": ["Album"], "artistName": ["Artist"]})
    lookup = tmp_path / "lookup.json"

    build_discogs_lookup(dump, history, lookup)

    assert read_discogs_lookup(lookup) == {
        ("Album", "Artist"): {
            "matched": True,
            "ambiguous": False,
            "genres": ["Rock"],
            "styles": [],
            "year": None,
        }
    }


def test_empty_labels_are_not_classifications(tmp_path: Path) -> None:
    dump = tmp_path / "masters.xml.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write(
            "<masters><master><title>Album</title><artists><artist><name>Artist</name>"
            "</artist></artists><genres><genre/><genre>   </genre></genres>"
            "<styles><style/> <style> \n </style></styles></master></masters>"
        )
    lookup = tmp_path / "lookup.json"
    build_discogs_lookup(
        dump, pd.DataFrame({"albumName": ["Album"], "artistName": ["Artist"]}), lookup
    )

    assert read_discogs_lookup(lookup)[("Album", "Artist")] == {
        "matched": True,
        "ambiguous": False,
        "genres": [],
        "styles": [],
        "year": None,
    }


@pytest.mark.parametrize("alias", ["same", "symlink", "hardlink"])
def test_destination_cannot_replace_the_source_dump(tmp_path: Path, alias: str) -> None:
    dump = tmp_path / "masters.xml.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write("<masters/>")
    history = pd.DataFrame({"albumName": ["Album"], "artistName": ["Artist"]})
    destination = tmp_path / "alias"
    if alias == "symlink":
        destination.symlink_to(dump)
    elif alias == "hardlink":
        destination.hardlink_to(dump)
    else:
        destination = dump

    with pytest.raises(ValueError, match="destination"):
        build_discogs_lookup(dump, history, destination)

    with gzip.open(dump, "rt", encoding="utf-8") as stream:
        assert stream.read() == "<masters/>"


def test_empty_history_yields_empty_lookup(tmp_path: Path) -> None:
    dump = tmp_path / "masters.xml.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write("<masters><master/></masters>")
    lookup = tmp_path / "lookup.json"

    build_discogs_lookup(
        dump, pd.DataFrame(columns=["albumName", "artistName"]), lookup
    )

    assert read_discogs_lookup(lookup) == {}


def test_only_empty_masters_yield_unmatched_album(tmp_path: Path) -> None:
    dump = tmp_path / "masters.xml.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write(
            "<masters><master/><master><title>Album</title></master></masters>"
        )
    lookup = tmp_path / "lookup.json"

    build_discogs_lookup(
        dump, pd.DataFrame({"albumName": ["Album"], "artistName": ["Artist"]}), lookup
    )

    assert read_discogs_lookup(lookup)[("Album", "Artist")] == {
        "matched": False,
        "ambiguous": False,
        "genres": [],
        "styles": [],
        "year": None,
    }


def test_output_parent_must_exist_before_opening_dump(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dump = tmp_path / "masters.xml.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write("<masters/>")
    destination = tmp_path / "missing" / "lookup.json"

    def reject_dump_open(*args: object, **kwargs: object) -> None:
        pytest.fail("The dump must not be opened for an invalid output parent")

    monkeypatch.setattr("src.pipeline.discogs_lookup.gzip.open", reject_dump_open)
    with pytest.raises(FileNotFoundError):
        build_discogs_lookup(
            dump, pd.DataFrame(columns=["albumName", "artistName"]), destination
        )

    assert not destination.exists()


@pytest.mark.parametrize("problem", ["not_directory", "not_writable"])
def test_invalid_output_parent_fails_before_opening_dump(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, problem: str
) -> None:
    parent = tmp_path / "output"
    if problem == "not_directory":
        parent.write_text("not a directory", encoding="utf-8")
    else:
        parent.mkdir()
        monkeypatch.setattr(
            "src.pipeline.discogs_lookup.os.access", lambda *args: False
        )

    def reject_dump_open(*args: object, **kwargs: object) -> None:
        pytest.fail("The dump must not be opened for an invalid output parent")

    monkeypatch.setattr("src.pipeline.discogs_lookup.gzip.open", reject_dump_open)
    error = NotADirectoryError if problem == "not_directory" else PermissionError
    with pytest.raises(error):
        build_discogs_lookup(
            tmp_path / "masters.xml.gz",
            pd.DataFrame(columns=["albumName", "artistName"]),
            parent / "lookup.json",
        )


@pytest.mark.parametrize(
    "bad_input",
    [
        "missing",
        "gzip",
        "xml",
        "wrong_root",
        "wrong_children",
        "empty",
    ],
)
def test_failed_build_preserves_previous_lookup(tmp_path: Path, bad_input: str) -> None:
    dump = tmp_path / "masters.xml.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write("<masters/>")
    history = pd.DataFrame({"albumName": ["Album"], "artistName": ["Artist"]})
    lookup = tmp_path / "lookup.json"
    build_discogs_lookup(dump, history, lookup)
    previous = read_discogs_lookup(lookup)

    if bad_input == "missing":
        dump.unlink()
    elif bad_input == "gzip":
        dump.write_bytes(b"not a gzip file")
    else:
        with gzip.open(dump, "wt", encoding="utf-8") as stream:
            stream.write(
                {
                    "xml": "<masters><master><title>Album</title><artists><artist><name>Artist</name></artist></artists></master><master>",
                    "wrong_root": "<releases/>",
                    "wrong_children": "<masters><release/></masters>",
                    "empty": "",
                }[bad_input]
            )

    with pytest.raises((OSError, EOFError, ValueError, ET.ParseError)):
        build_discogs_lookup(dump, history, lookup)

    assert read_discogs_lookup(lookup) == previous


def test_replace_failure_preserves_previous_lookup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dump = tmp_path / "masters.xml.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write("<masters/>")
    lookup = tmp_path / "lookup.json"
    history = pd.DataFrame({"albumName": ["Album"], "artistName": ["Artist"]})
    build_discogs_lookup(dump, history, lookup)
    previous = read_discogs_lookup(lookup)

    def fail_replace(*args: object) -> None:
        raise OSError("synthetic replacement failure")

    monkeypatch.setattr("src.pipeline.discogs_lookup.os.replace", fail_replace)
    with pytest.raises(OSError, match="synthetic replacement failure"):
        build_discogs_lookup(dump, history.iloc[0:0], lookup)

    assert read_discogs_lookup(lookup) == previous
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "lookup.json",
        "masters.xml.gz",
    ]


def test_temporary_lookup_has_private_prefix_and_destination_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dump = tmp_path / "masters.xml.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write("<masters/>")
    lookup = tmp_path / "lookup.json"
    history = pd.DataFrame({"albumName": ["Album"], "artistName": ["Artist"]})
    original_replace = os.replace
    temporary_paths = []

    def observe_replace(source: Path, destination: Path) -> None:
        temporary_paths.append(Path(source))
        original_replace(source, destination)

    monkeypatch.setattr("src.pipeline.discogs_lookup.os.replace", observe_replace)
    build_discogs_lookup(dump, history, lookup)

    assert len(temporary_paths) == 1
    assert temporary_paths[0].parent == lookup.parent
    assert temporary_paths[0].name.startswith(".discogs-lookup-private-")
    assert read_discogs_lookup(lookup)[("Album", "Artist")]["matched"] is False


def test_fsync_failure_preserves_previous_lookup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dump = tmp_path / "masters.xml.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write("<masters/>")
    lookup = tmp_path / "lookup.json"
    history = pd.DataFrame({"albumName": ["Album"], "artistName": ["Artist"]})
    build_discogs_lookup(dump, history, lookup)
    previous = read_discogs_lookup(lookup)

    def fail_fsync(fd: int) -> None:
        raise OSError("synthetic fsync failure")

    monkeypatch.setattr("src.pipeline.discogs_lookup.os.fsync", fail_fsync)
    with pytest.raises(OSError, match="synthetic fsync failure"):
        build_discogs_lookup(dump, history.iloc[0:0], lookup)

    assert read_discogs_lookup(lookup) == previous


def test_fsync_receives_flushed_data_before_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dump = tmp_path / "masters.xml.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write("<masters/>")
    lookup = tmp_path / "lookup.json"
    history = pd.DataFrame({"albumName": ["Album"], "artistName": ["Artist"]})
    original_fsync = os.fsync
    synced_sizes = []

    def check_fsync(fd: int) -> None:
        assert not lookup.exists()
        synced_sizes.append(os.fstat(fd).st_size)
        original_fsync(fd)

    monkeypatch.setattr("src.pipeline.discogs_lookup.os.fsync", check_fsync)
    build_discogs_lookup(dump, history, lookup)

    assert synced_sizes and synced_sizes[0] > 0
    result = read_discogs_lookup(lookup)[("Album", "Artist")]
    assert result["matched"] is False
    assert result["year"] is None


def _build_masters(tmp_path: Path, masters: str, album: str = "Album") -> dict:
    """Build a lookup from synthetic masters for one album and artist.

    :param tmp_path: Temporary directory for the dump and lookup
    :param masters: Inner XML of the synthetic masters document
    :param album: Album title in the synthetic history
    :return: The lookup records keyed by original album and artist
    """
    dump = tmp_path / "masters.xml.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write(f"<masters>{masters}</masters>")
    lookup = tmp_path / "lookup.json"
    history = pd.DataFrame({"albumName": [album], "artistName": ["Artist"]})
    build_discogs_lookup(dump, history, lookup)
    return read_discogs_lookup(lookup)


def _master(year: str | None, title: str = "Album", artist: str = "Artist") -> str:
    """Return one synthetic master, with an optional raw year element.

    :param year: Raw year text to embed, or None to omit the element
    :param title: Master title
    :param artist: Single master artist name
    :return: XML for one master
    """
    year_xml = "" if year is None else f"<year>{year}</year>"
    return (
        f"<master><title>{title}</title><artists><artist><name>{artist}</name>"
        f"</artist></artists>{year_xml}</master>"
    )


def test_unanimous_master_year_is_surfaced_for_matched_album(tmp_path: Path) -> None:
    lookup = _build_masters(
        tmp_path,
        _master("1997") + _master("1997", artist="Artist (2)"),
    )

    record = lookup[("Album", "Artist")]
    assert record["matched"] is True
    assert record["ambiguous"] is True
    assert record["year"] == 1997


def test_conflicting_master_years_stay_unknown(tmp_path: Path) -> None:
    lookup = _build_masters(tmp_path, _master("1997") + _master("2004"))

    record = lookup[("Album", "Artist")]
    assert record["matched"] is True
    assert record["ambiguous"] is True
    assert record["year"] is None


@pytest.mark.parametrize(
    "bad_year",
    [None, "", "   ", "0", "0000", "0999", "1990s", "199", "19970", "1997.0", "abcd"],
)
def test_missing_or_invalid_master_year_makes_album_unknown(
    tmp_path: Path, bad_year: str | None
) -> None:
    lookup = _build_masters(tmp_path, _master("1997") + _master(bad_year))

    record = lookup[("Album", "Artist")]
    assert record["matched"] is True
    assert record["year"] is None


def test_single_master_with_invalid_year_is_unknown(tmp_path: Path) -> None:
    lookup = _build_masters(tmp_path, _master("0"))

    assert lookup[("Album", "Artist")]["year"] is None


def test_repeated_year_elements_are_unknown(tmp_path: Path) -> None:
    lookup = _build_masters(
        tmp_path,
        "<master><title>Album</title><artists><artist><name>Artist</name>"
        "</artist></artists><year>1997</year><year>1997</year></master>",
    )

    assert lookup[("Album", "Artist")]["year"] is None


def test_year_is_unknown_when_no_master_matches(tmp_path: Path) -> None:
    lookup = _build_masters(tmp_path, _master("1997", title="Other"))

    assert lookup[("Album", "Artist")] == {
        "matched": False,
        "ambiguous": False,
        "genres": [],
        "styles": [],
        "year": None,
    }


def test_year_does_not_change_genre_and_style_union(tmp_path: Path) -> None:
    lookup = _build_masters(
        tmp_path,
        "<master><title>Album</title><artists><artist><name>Artist</name>"
        "</artist></artists><year>1997</year><genres><genre>Rock</genre>"
        "</genres></master>"
        "<master><title>Album</title><artists><artist><name>Artist</name>"
        "</artist></artists><year>1997</year><styles><style>Indie</style>"
        "</styles></master>",
    )

    assert lookup[("Album", "Artist")] == {
        "matched": True,
        "ambiguous": True,
        "genres": ["Rock"],
        "styles": ["Indie"],
        "year": 1997,
    }


def test_year_applies_per_original_pair_not_per_normalised_match(
    tmp_path: Path,
) -> None:
    dump = tmp_path / "masters.xml.gz"
    with gzip.open(dump, "wt", encoding="utf-8") as stream:
        stream.write("<masters>" + _master("1997", title="Album") + "</masters>")
    lookup = tmp_path / "lookup.json"
    history = pd.DataFrame(
        {"albumName": ["Album", " ALBUM "], "artistName": ["Artist", "artist"]}
    )

    build_discogs_lookup(dump, history, lookup)

    records = read_discogs_lookup(lookup)
    assert records[("Album", "Artist")]["year"] == 1997
    assert records[(" ALBUM ", "artist")]["year"] == 1997


def test_lookup_without_year_field_is_rejected(tmp_path: Path) -> None:
    lookup = tmp_path / "old.json"
    lookup.write_text(
        '[{"albumName": "Album", "artistName": "Artist", "matched": true,'
        ' "ambiguous": false, "genres": [], "styles": []}]',
        encoding="utf-8",
    )

    with pytest.raises(KeyError, match="year"):
        read_discogs_lookup(lookup)


@pytest.mark.parametrize("year", ["1997", 999, 10000, True, 1997.0])
def test_lookup_with_invalid_year_value_is_rejected(
    tmp_path: Path, year: object
) -> None:
    lookup = tmp_path / "bad.json"
    lookup.write_text(
        json.dumps(
            [
                {
                    "albumName": "Album",
                    "artistName": "Artist",
                    "matched": True,
                    "ambiguous": False,
                    "genres": [],
                    "styles": [],
                    "year": year,
                }
            ]
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Invalid year"):
        read_discogs_lookup(lookup)
