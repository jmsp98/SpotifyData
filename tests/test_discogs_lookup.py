"""Exercise the local lookup with synthetic history and masters only."""

import gzip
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
        },
        ("Shared", "Artist B"): {
            "matched": False,
            "ambiguous": False,
            "genres": [],
            "styles": [],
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
        },
        ("Only", "Solo"): {
            "matched": True,
            "ambiguous": False,
            "genres": [],
            "styles": [],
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

    result = {"matched": True, "ambiguous": False, "genres": [], "styles": ["House"]}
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
    assert not read_discogs_lookup(lookup)[("Album", "Artist")]["matched"]
