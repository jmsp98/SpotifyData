"""Exercise the Discogs catalogue importer with synthetic gzipped dumps only."""

import gzip
import json
import sqlite3
from pathlib import Path

import pytest

import src.pipeline.discogs_catalogue as catalogue
from src.pipeline.discogs_catalogue import CatalogueScope, load_catalogue
from src.pipeline.discogs_catalogue_search import artist_key, title_key

RELEASES = """<?xml version="1.0" encoding="UTF-8"?>
<releases>
  <release id="101" status="Accepted">
    <artists>
      <artist><id>1</id><name>Artist One (2)</name><anv>Artist Uno</anv><join>,</join></artist>
    </artists>
    <title>Night Lines</title>
    <labels><label name="Label A" catno="LA-1" id="50"/></labels>
    <extraartists>
      <artist><id>2</id><name>Remixer X</name><role>Remix</role><tracks>A1, A2</tracks></artist>
      <artist><id>3</id><name>Producer Y</name><role>Producer</role></artist>
    </extraartists>
    <formats>
      <format name="Vinyl" qty="1" text="Limited">
        <descriptions><description>12"</description><description>Single</description></descriptions>
      </format>
    </formats>
    <genres><genre>Electronic</genre></genres>
    <styles><style>House</style></styles>
    <country>UK</country>
    <released>2001-03-04</released>
    <master_id is_main_release="true">900</master_id>
    <tracklist>
      <track>
        <position>A1</position>
        <title>Night Lines (Remix)</title>
        <duration>3:45</duration>
        <extraartists>
          <artist><id>4</id><name>Guest Z</name><role>Vocals</role></artist>
        </extraartists>
      </track>
      <track>
        <position>A2</position>
        <title>Night Lines (Instrumental)</title>
        <duration>4:00</duration>
      </track>
      <track>
        <position>B1</position>
        <title>Heading Group</title>
        <sub_tracks>
          <track><position>B1a</position><title>Nested Cut</title><duration>2:10</duration></track>
        </sub_tracks>
      </track>
    </tracklist>
  </release>
  <release id="102" status="Accepted">
    <title>Plain</title>
    <labels><label name="Label B" catno="B-2"/></labels>
    <country>US</country>
    <released>1999</released>
    <master_id>0</master_id>
  </release>
</releases>
"""

MASTERS = """<?xml version="1.0" encoding="UTF-8"?>
<masters>
  <master id="900">
    <main_release>101</main_release>
    <title>Night Lines</title>
    <year>2001</year>
    <genres><genre>Electronic</genre></genres>
    <styles><style>House</style></styles>
  </master>
</masters>
"""

ARTISTS = """<?xml version="1.0" encoding="UTF-8"?>
<artists>
  <artist>
    <id>1</id>
    <name>Artist One</name>
    <namevariations><name>Artist 1</name></namevariations>
    <aliases><name id="7">Artist Uno</name></aliases>
  </artist>
</artists>
"""


def _write_gzip(path: Path, text: str) -> Path:
    """Write synthetic XML text as a gzipped dump.

    :param path: Destination file.
    :param text: XML document text.
    :return: The path written.
    """
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        stream.write(text)
    return path


def _sources(tmp_path: Path) -> dict[str, Path]:
    """Create a full set of synthetic dumps.

    :param tmp_path: Pytest temporary directory.
    :return: Source mapping for all three dumps.
    """
    return {
        "releases": _write_gzip(tmp_path / "releases.xml.gz", RELEASES),
        "masters": _write_gzip(tmp_path / "masters.xml.gz", MASTERS),
        "artists": _write_gzip(tmp_path / "artists.xml.gz", ARTISTS),
    }


def _no_space_check() -> None:
    """Disk-space callback that never fails."""


@pytest.fixture
def db() -> sqlite3.Connection:
    """Provide an in-memory SQLite connection that the test owns."""
    connection = sqlite3.connect(":memory:")
    yield connection
    connection.close()


def test_load_writes_releases_masters_and_artists(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    counts = load_catalogue(db, _sources(tmp_path), _no_space_check)

    assert counts == {
        "releases": 2,
        "tracks": 3,
        "credits": 5,
        "masters": 1,
        "artists": 1,
        "artist_aliases": 1,
    }
    row = db.execute(
        "SELECT master_id, title, year, country, formats, labels, genres, styles, "
        "released FROM releases WHERE id = 101"
    ).fetchone()
    assert row[:4] == (900, "Night Lines", 2001, "UK")
    assert json.loads(row[4]) == [
        {
            "name": "Vinyl",
            "qty": "1",
            "text": "Limited",
            "descriptions": ['12"', "Single"],
        }
    ]
    assert json.loads(row[5]) == [{"id": 50, "name": "Label A", "catno": "LA-1"}]
    assert json.loads(row[6]) == ["Electronic"]
    assert json.loads(row[7]) == ["House"]
    assert row[8] == "2001-03-04"


def test_zero_master_id_is_stored_as_null(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    load_catalogue(db, _sources(tmp_path), _no_space_check)

    row = db.execute("SELECT master_id, year FROM releases WHERE id = 102").fetchone()
    assert row == (None, 1999)


def test_master_links_main_release(tmp_path: Path, db: sqlite3.Connection) -> None:
    load_catalogue(db, _sources(tmp_path), _no_space_check)

    assert db.execute(
        "SELECT main_release_id, title, year FROM masters WHERE id = 900"
    ).fetchone() == (101, "Night Lines", 2001)


def test_tracks_flatten_sub_tracks_and_skip_headings(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    load_catalogue(db, _sources(tmp_path), _no_space_check)

    tracks = db.execute(
        "SELECT release_id, title, title_key, position, duration FROM tracks "
        "ORDER BY id"
    ).fetchall()
    assert [track[3] for track in tracks] == ["A1", "A2", "B1a"]
    assert tracks[0][:2] == (101, "Night Lines (Remix)")
    assert tracks[0][2] is not None
    assert tracks[2][4] == "2:10"
    assert db.execute(
        "SELECT COUNT(*) FROM tracks WHERE title = 'Heading Group'"
    ).fetchone() == (0,)


def test_track_scope_links_extra_credit_to_matching_tracks(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    load_catalogue(db, _sources(tmp_path), _no_space_check)

    scoped = db.execute(
        "SELECT t.position, c.name, c.role, c.kind, c.scope FROM credits c "
        "JOIN tracks t ON t.id = c.track_id WHERE c.name = 'Remixer X' ORDER BY t.id"
    ).fetchall()
    assert scoped == [
        ("A1", "Remixer X", "Remix", "extra", "A1, A2"),
        ("A2", "Remixer X", "Remix", "extra", "A1, A2"),
    ]


def test_release_level_credits_stay_release_wide(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    load_catalogue(db, _sources(tmp_path), _no_space_check)

    rows = db.execute(
        "SELECT name, variation, variation_key, role, kind, track_id FROM credits "
        "WHERE release_id = 101 AND track_id IS NULL ORDER BY id"
    ).fetchall()
    assert rows[0] == (
        "Artist One (2)",
        "Artist Uno",
        artist_key("Artist Uno"),
        None,
        "primary",
        None,
    )
    assert rows[1][3:] == ("Producer", "extra", None)


def test_track_credits_keep_role_and_kind(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    load_catalogue(db, _sources(tmp_path), _no_space_check)

    row = db.execute(
        "SELECT artist_id, role, kind, track_id FROM credits WHERE name = 'Guest Z'"
    ).fetchone()
    track_id = db.execute("SELECT id FROM tracks WHERE position = 'A1'").fetchone()[0]
    assert row == (4, "Vocals", "extra", track_id)


def test_aliases_are_links_not_merged_profiles(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    load_catalogue(db, _sources(tmp_path), _no_space_check)

    assert db.execute(
        "SELECT artist_id, alias_id, name FROM artist_aliases"
    ).fetchall() == [(1, 7, "Artist Uno")]
    assert db.execute(
        "SELECT name, name_variations FROM artists WHERE id = 1"
    ).fetchone() == (
        "Artist One",
        '["Artist 1"]',
    )


def test_indexes_are_created(tmp_path: Path, db: sqlite3.Connection) -> None:
    load_catalogue(db, _sources(tmp_path), _no_space_check)

    names = {
        row[0]
        for row in db.execute("SELECT name FROM sqlite_master WHERE type='index'")
    }
    assert {
        "idx_tracks_title_key",
        "idx_credits_track_id",
        "idx_credits_release_id",
    } <= names


def test_releases_only_is_accepted(tmp_path: Path, db: sqlite3.Connection) -> None:
    sources = {"releases": _write_gzip(tmp_path / "r.xml.gz", RELEASES)}

    counts = load_catalogue(db, sources, _no_space_check)

    assert counts["releases"] == 2
    assert counts["masters"] == 0
    assert counts["artists"] == 0


def test_caller_connection_stays_open(tmp_path: Path, db: sqlite3.Connection) -> None:
    load_catalogue(db, _sources(tmp_path), _no_space_check)

    assert db.execute("SELECT COUNT(*) FROM releases").fetchone()[0] == 2


def test_check_space_is_called_during_load_and_indexing(
    tmp_path: Path, db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(catalogue, "CHECK_INTERVAL", 1)
    calls: list[str] = []

    load_catalogue(
        db,
        {"releases": _write_gzip(tmp_path / "r.xml.gz", RELEASES)},
        lambda: calls.append("check"),
    )

    # One call before the dump, one per record boundary, one per index.
    assert len(calls) >= 1 + 2 + len(catalogue._INDEXES)


def test_check_space_failure_rolls_back_and_propagates(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    def fail() -> None:
        raise OSError("not enough space")

    with pytest.raises(OSError, match="not enough space"):
        load_catalogue(db, _sources(tmp_path), fail)

    assert (
        db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == []
    )


def test_missing_releases_source_is_rejected(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    with pytest.raises(ValueError, match="releases dump is required"):
        load_catalogue(
            db,
            {"masters": _write_gzip(tmp_path / "m.xml.gz", MASTERS)},
            _no_space_check,
        )


def test_unknown_source_is_rejected(tmp_path: Path, db: sqlite3.Connection) -> None:
    sources = {
        "releases": _write_gzip(tmp_path / "r.xml.gz", RELEASES),
        "labels": _write_gzip(tmp_path / "l.xml.gz", "<labels/>"),
    }

    with pytest.raises(ValueError, match="Unknown catalogue source"):
        load_catalogue(db, sources, _no_space_check)


def test_wrong_root_is_rejected(tmp_path: Path, db: sqlite3.Connection) -> None:
    path = _write_gzip(tmp_path / "wrong.xml.gz", "<masters><master id='1'/></masters>")

    with pytest.raises(ValueError, match="expected <releases>"):
        load_catalogue(db, {"releases": path}, _no_space_check)


def test_truncated_gzip_is_rejected(tmp_path: Path, db: sqlite3.Connection) -> None:
    path = _write_gzip(tmp_path / "full.xml.gz", RELEASES)
    truncated = tmp_path / "truncated.xml.gz"
    truncated.write_bytes(path.read_bytes()[: len(path.read_bytes()) // 2])

    with pytest.raises(ValueError, match="truncated"):
        load_catalogue(db, {"releases": truncated}, _no_space_check)


def test_truncated_xml_is_rejected(tmp_path: Path, db: sqlite3.Connection) -> None:
    path = _write_gzip(tmp_path / "cut.xml.gz", RELEASES[: len(RELEASES) // 2])

    with pytest.raises(ValueError, match="Malformed or truncated"):
        load_catalogue(db, {"releases": path}, _no_space_check)


def test_malformed_xml_is_rejected(tmp_path: Path, db: sqlite3.Connection) -> None:
    path = _write_gzip(tmp_path / "bad.xml.gz", "<releases><release id='1'></oops>")

    with pytest.raises(ValueError, match="Malformed or truncated"):
        load_catalogue(db, {"releases": path}, _no_space_check)


def test_duplicate_release_ids_are_rejected(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    text = "<releases><release id='5'><title>A</title></release><release id='5'><title>B</title></release></releases>"
    path = _write_gzip(tmp_path / "dup.xml.gz", text)

    with pytest.raises(ValueError, match="Duplicate or invalid release"):
        load_catalogue(db, {"releases": path}, _no_space_check)
    assert (
        db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == []
    )


def test_release_without_id_is_rejected(tmp_path: Path, db: sqlite3.Connection) -> None:
    path = _write_gzip(
        tmp_path / "noid.xml.gz",
        "<releases><release><title>A</title></release></releases>",
    )

    with pytest.raises(ValueError, match="no valid id"):
        load_catalogue(db, {"releases": path}, _no_space_check)


def test_existing_catalogue_tables_are_rejected(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    db.execute("CREATE TABLE releases (id INTEGER PRIMARY KEY)")

    with pytest.raises(ValueError, match="already exist"):
        load_catalogue(db, _sources(tmp_path), _no_space_check)


# Selective-load fixtures. Each release id is documented next to its rule.
# Scope under test: artist_ids={10}, selected_names={"Artist Ten"},
# artist_keys={artist_key("Artist Ten Alias")}, title_keys={title_key("Mu")}.
SCOPED_RELEASES = """<?xml version="1.0" encoding="UTF-8"?>
<releases>
  <release id="901">
    <artists><artist><id>10</id><name>Artist Ten</name></artist></artists>
    <title>Dedicated</title>
    <master_id>9001</master_id>
    <tracklist>
      <track><position>1</position><title>Alpha</title></track>
      <track><position>2</position><title>Beta</title></track>
    </tracklist>
  </release>
  <release id="902">
    <artists>
      <artist><id>10</id><name>Artist Ten</name></artist>
      <artist><id>20</id><name>Other Twenty</name></artist>
    </artists>
    <title>Split</title>
    <tracklist>
      <track>
        <position>A1</position>
        <title>Gamma</title>
        <extraartists><artist><id>10</id><name>Artist Ten</name><role>Vocals</role></artist></extraartists>
      </track>
      <track><position>A2</position><title>Delta</title></track>
    </tracklist>
  </release>
  <release id="903">
    <artists><artist><id>30</id><name>Various</name></artist></artists>
    <title>Compiled</title>
    <formats><format name="CD"><descriptions><description>Compilation</description></descriptions></format></formats>
    <tracklist>
      <track>
        <position>1</position>
        <title>Epsilon</title>
        <artists><artist><id>10</id><name>Artist Ten</name></artist></artists>
      </track>
      <track><position>2</position><title>Zeta</title></track>
    </tracklist>
  </release>
  <release id="904">
    <artists><artist><id>30</id><name>Producer Thirty</name></artist></artists>
    <title>Remixed</title>
    <extraartists>
      <artist><id>10</id><name>Artist Ten</name><role>Remix</role><tracks>C1</tracks></artist>
    </extraartists>
    <tracklist>
      <track><position>C1</position><title>Eta</title></track>
      <track><position>C2</position><title>Theta</title></track>
    </tracklist>
  </release>
  <release id="905">
    <artists><artist><id>31</id><name>Other Thirty One</name></artist></artists>
    <title>Unscoped Remix</title>
    <extraartists>
      <artist><id>10</id><name>Artist Ten</name><role>Remix</role></artist>
    </extraartists>
    <tracklist>
      <track><position>D1</position><title>Iota</title></track>
    </tracklist>
  </release>
  <release id="906">
    <artists><artist><id>30</id><name>Producer Thirty</name></artist></artists>
    <title>Collaborator Only</title>
    <master_id>9002</master_id>
    <tracklist>
      <track>
        <position>E1</position>
        <title>Kappa</title>
        <artists><artist><id>40</id><name>Collab Forty</name></artist></artists>
      </track>
    </tracklist>
  </release>
  <release id="907">
    <artists><artist><id>30</id><name>Producer Thirty</name></artist></artists>
    <title>Reverse Target</title>
    <tracklist>
      <track>
        <position>F1</position>
        <title>Lambda</title>
        <extraartists><artist><id>10</id><name>Artist Ten</name><role>Vocals</role></artist></extraartists>
      </track>
      <track><position>F2</position><title>Sigma</title></track>
    </tracklist>
  </release>
  <release id="908">
    <artists><artist><id>50</id><name>Other Name</name></artist></artists>
    <title>Title And Name</title>
    <tracklist>
      <track>
        <position>G1</position>
        <title>Mu</title>
        <extraartists><artist><name>Artist Ten Alias</name><role>Vocals</role></artist></extraartists>
      </track>
      <track><position>G2</position><title>Nu</title></track>
    </tracklist>
  </release>
  <release id="909">
    <artists><artist><id>10</id><name>Artist Ten</name></artist></artists>
    <title>Final Dedicated</title>
    <tracklist>
      <track><position>1</position><title>Omega</title></track>
    </tracklist>
  </release>
</releases>
"""

SCOPED_MASTERS = """<?xml version="1.0" encoding="UTF-8"?>
<masters>
  <master id="9001"><main_release>901</main_release><title>Dedicated</title></master>
  <master id="9002"><main_release>906</main_release><title>Collaborator Only</title></master>
</masters>
"""

SCOPED_ARTISTS = """<?xml version="1.0" encoding="UTF-8"?>
<artists>
  <artist><id>10</id><name>Artist Ten</name></artist>
  <artist><id>20</id><name>Other Twenty</name></artist>
  <artist><id>30</id><name>Producer Thirty</name></artist>
  <artist><id>40</id><name>Collab Forty</name></artist>
  <artist><id>50</id><name>Other Name</name></artist>
  <artist><id>99</id><name>Unrelated</name></artist>
</artists>
"""


def _scope() -> CatalogueScope:
    """Return the synthetic selection used by the selective-load tests.

    :return: A scope selecting artist ID 10, its name, alias key and one title.
    """
    return CatalogueScope(
        artist_ids={10},
        artist_keys={artist_key("Artist Ten Alias")},
        title_keys={title_key("Mu")},
        selected_names={"Artist Ten"},
    )


def _track_titles(db: sqlite3.Connection, release_id: int) -> list[str]:
    """Return the stored track titles of one release in ID order.

    :param db: Connection holding a loaded catalogue.
    :param release_id: Release to inspect.
    :return: Track titles.
    """
    rows = db.execute(
        "SELECT title FROM tracks WHERE release_id = ? ORDER BY id", (release_id,)
    ).fetchall()
    return [row[0] for row in rows]


def test_selective_load_keeps_only_matching_releases(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    sources = {
        "releases": _write_gzip(tmp_path / "r.xml.gz", SCOPED_RELEASES),
        "masters": _write_gzip(tmp_path / "m.xml.gz", SCOPED_MASTERS),
        "artists": _write_gzip(tmp_path / "a.xml.gz", SCOPED_ARTISTS),
    }

    counts = load_catalogue(db, sources, _no_space_check, scope=_scope())

    assert counts["releases_scanned"] == 9
    assert counts["releases"] == 7
    assert counts["tracks"] == 8
    assert counts["masters"] == 1
    assert counts["artists"] == 4
    release_ids = [
        row[0] for row in db.execute("SELECT id FROM releases ORDER BY id").fetchall()
    ]
    assert release_ids == [901, 902, 903, 904, 907, 908, 909]
    assert db.execute("SELECT id FROM masters").fetchall() == [(9001,)]
    assert [
        row[0] for row in db.execute("SELECT id FROM artists ORDER BY id").fetchall()
    ] == [10, 20, 30, 50]


def test_selective_reverse_target_by_artist_id(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    sources = {"releases": _write_gzip(tmp_path / "r.xml.gz", SCOPED_RELEASES)}

    load_catalogue(db, sources, _no_space_check, scope=_scope())

    # Primary artist is someone else; only the scoped track credit reaches it.
    assert _track_titles(db, 907) == ["Lambda"]


def test_selective_split_keeps_only_matching_track(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    sources = {"releases": _write_gzip(tmp_path / "r.xml.gz", SCOPED_RELEASES)}

    load_catalogue(db, sources, _no_space_check, scope=_scope())

    assert _track_titles(db, 902) == ["Gamma"]


def test_selective_compilation_keeps_only_matching_track(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    sources = {"releases": _write_gzip(tmp_path / "r.xml.gz", SCOPED_RELEASES)}

    load_catalogue(db, sources, _no_space_check, scope=_scope())

    assert _track_titles(db, 903) == ["Epsilon"]


def test_selective_remix_role_follows_explicit_track_scope_only(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    sources = {"releases": _write_gzip(tmp_path / "r.xml.gz", SCOPED_RELEASES)}

    load_catalogue(db, sources, _no_space_check, scope=_scope())

    assert _track_titles(db, 904) == ["Eta"]
    # An unscoped remixer credit fans out to no tracks and keeps no release.
    assert db.execute("SELECT COUNT(*) FROM releases WHERE id = 905").fetchone() == (0,)
    assert db.execute(
        "SELECT COUNT(*) FROM credits c JOIN tracks t ON t.id = c.track_id "
        "WHERE t.title = 'Iota'"
    ).fetchone() == (0,)


def test_selective_does_not_expand_collaborators(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    sources = {"releases": _write_gzip(tmp_path / "r.xml.gz", SCOPED_RELEASES)}

    load_catalogue(db, sources, _no_space_check, scope=_scope())

    assert db.execute("SELECT COUNT(*) FROM releases WHERE id = 906").fetchone() == (0,)
    assert db.execute(
        "SELECT COUNT(*) FROM credits WHERE name = 'Collab Forty'"
    ).fetchone() == (0,)


def test_selective_title_and_unresolved_name_match(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    sources = {"releases": _write_gzip(tmp_path / "r.xml.gz", SCOPED_RELEASES)}

    load_catalogue(db, sources, _no_space_check, scope=_scope())

    assert _track_titles(db, 908) == ["Mu"]


def test_selective_dedicated_release_keeps_all_tracks(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    sources = {"releases": _write_gzip(tmp_path / "r.xml.gz", SCOPED_RELEASES)}

    load_catalogue(db, sources, _no_space_check, scope=_scope())

    assert _track_titles(db, 901) == ["Alpha", "Beta"]
    assert _track_titles(db, 909) == ["Omega"]


def test_progress_reports_records_read(
    tmp_path: Path, db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(catalogue, "CHECK_INTERVAL", 1)
    reported: list[int] = []

    load_catalogue(
        db,
        {"releases": _write_gzip(tmp_path / "r.xml.gz", RELEASES)},
        _no_space_check,
        progress=reported.append,
    )

    assert reported == sorted(reported)
    assert reported[-1] == 2


def test_full_load_has_no_releases_scanned_count(
    tmp_path: Path, db: sqlite3.Connection
) -> None:
    counts = load_catalogue(db, _sources(tmp_path), _no_space_check)

    assert "releases_scanned" not in counts
