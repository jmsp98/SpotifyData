"""End-to-end checks for the Discogs catalogue CLI using synthetic dumps only.

Every dump, database and lock lives under pytest's temporary directory. The
launcher is checked for shell syntax only and is never executed.
"""

import gzip
import hashlib
import io
import json
import os
import sqlite3
import subprocess
from contextlib import redirect_stdout
from pathlib import Path

import pytest

from scripts.import_discogs import main

_LAUNCHER = Path(__file__).resolve().parents[1] / "refresh-genres.command"

_RELEASES = """<?xml version="1.0" encoding="UTF-8"?>
<releases>
  <release id="101" status="Accepted">
    <artists>
      <artist><id>1</id><name>Artist One (2)</name><join></join></artist>
    </artists>
    <title>Night Lines</title>
    <labels><label name="Label A" catno="LA-1" id="50"/></labels>
    <country>UK</country>
    <released>2001-03-04</released>
    <master_id>0</master_id>
    <tracklist>
      <track>
        <position>A1</position>
        <title>Night Lines (Remix)</title>
        <duration>3:45</duration>
      </track>
    </tracklist>
  </release>
</releases>
"""

_UPDATED_RELEASES = """<?xml version="1.0" encoding="UTF-8"?>
<releases>
  <release id="101" status="Accepted">
    <artists>
      <artist><id>1</id><name>Artist One (2)</name><join></join></artist>
    </artists>
    <title>Night Lines</title>
    <country>UK</country>
    <released>2001-03-04</released>
    <tracklist>
      <track>
        <position>A1</position>
        <title>Night Lines (Remix)</title>
        <duration>3:45</duration>
      </track>
    </tracklist>
  </release>
  <release id="102" status="Accepted">
    <artists>
      <artist><id>2</id><name>Artist Two</name><join></join></artist>
    </artists>
    <title>Second Light</title>
    <country>US</country>
    <released>2010</released>
    <tracklist>
      <track>
        <position>A1</position>
        <title>Second Light</title>
        <duration>4:10</duration>
      </track>
    </tracklist>
  </release>
</releases>
"""

_FIRST_DUMP = "discogs_20260101_releases.xml.gz"
_NEWER_DUMP = "discogs_20260201_releases.xml.gz"


def test_selective_refresh_keeps_documented_alias_and_skips_repeat_play(
    tmp_path, capsys
):
    dump_dir = tmp_path / "dumps"
    dump_dir.mkdir()
    _write_gzip(dump_dir / _FIRST_DUMP, _UPDATED_RELEASES)
    _write_gzip(
        dump_dir / "discogs_20260101_artists.xml.gz",
        "<artists><artist><id>1</id><name>Artist One (2)</name><aliases>"
        '<name id="2">Artist Two</name></aliases></artist>'
        "<artist><id>2</id><name>Artist Two</name></artist></artists>",
    )
    history = tmp_path / "history"
    history.mkdir()
    audio = history / "Streaming_History_Audio_0.json"
    event = {
        "ts": "2026-01-01T10:00:00Z",
        "ms_played": 120000,
        "master_metadata_album_artist_name": "Artist One (2)",
        "master_metadata_track_name": "Night Lines (Remix)",
    }
    audio.write_text(json.dumps([event]), encoding="utf-8")
    output = dump_dir / "discogs-listening.sqlite"
    assert _import(dump_dir, output, "--history", str(history)) == 0
    with sqlite3.connect(output) as db:
        assert db.execute("SELECT id FROM releases ORDER BY id").fetchall() == [
            (101,),
            (102,),
        ]
    old_digest = _digest(output)
    audio.write_text(
        json.dumps([event, dict(event, ts="2026-01-02T10:00:00Z")]), encoding="utf-8"
    )
    assert _import(dump_dir, output, "--history", str(history)) == 0
    assert "No import needed" in capsys.readouterr().out
    assert _digest(output) == old_digest


def _write_gzip(path: Path, text: str) -> Path:
    """Write synthetic XML text as a gzipped dump.

    :param path: Destination file.
    :param text: XML document text.
    :return: The path written.
    """
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        stream.write(text)
    return path


def _digest(path: Path) -> str:
    """Hash a file so byte-for-byte preservation can be asserted.

    :param path: File to hash.
    :return: Hex SHA-256 digest.
    """
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _dump_dir(tmp_path: Path) -> Path:
    """Create a dump folder holding one synthetic releases dump.

    :param tmp_path: Pytest temporary directory.
    :return: The dump folder.
    """
    dump_dir = tmp_path / "discogs"
    dump_dir.mkdir()
    _write_gzip(dump_dir / _FIRST_DUMP, _RELEASES)
    return dump_dir


def _import(dump_dir: Path, output: Path, *extra: str) -> int:
    """Run the importer with no free-space floor unless overridden.

    :param dump_dir: Folder containing the synthetic dumps.
    :param output: Database path.
    :param extra: Additional CLI arguments.
    :return: Exit status.
    """
    return main(
        [
            "--dump-dir",
            str(dump_dir),
            "--output",
            str(output),
            "--minimum-free-gib",
            "0",
            *extra,
        ]
    )


def _search(output: Path, title: str, artist: str) -> list[dict]:
    """Run the CLI search and parse its JSON output.

    :param output: Database path.
    :param title: Track title query.
    :param artist: Artist query.
    :return: Candidate list printed by the CLI.
    """
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        status = main(["--output", str(output), "--track", title, "--artist", artist])
    assert status == 0
    return json.loads(buffer.getvalue())


def test_import_then_indexed_search_finds_track(tmp_path: Path, capsys) -> None:
    dump_dir = _dump_dir(tmp_path)
    output = dump_dir / "discogs.sqlite"

    assert _import(dump_dir, output) == 0
    assert "Catalogue ready: 1 releases and 1 tracks." in capsys.readouterr().out

    with sqlite3.connect(output) as db:
        plan = " ".join(
            row[3]
            for row in db.execute(
                "EXPLAIN QUERY PLAN SELECT id FROM tracks WHERE title_key = ?",
                ("x",),
            )
        )
    assert "idx_tracks_title_key" in plan

    candidates = _search(output, "Night Lines (Remix)", "Artist One")
    assert [candidate["release_id"] for candidate in candidates] == [101]
    assert candidates[0]["position"] == "A1"


def test_search_missing_catalogue_fails_without_creating_it(
    tmp_path: Path, capsys
) -> None:
    output = tmp_path / "absent.sqlite"

    assert main(["--output", str(output), "--track", "x", "--artist", "y"]) == 1
    assert not output.exists()
    assert "Discogs catalogue:" in capsys.readouterr().err


def test_rerun_on_unchanged_sources_is_a_no_op(tmp_path: Path, capsys) -> None:
    dump_dir = _dump_dir(tmp_path)
    output = dump_dir / "discogs.sqlite"
    assert _import(dump_dir, output) == 0
    before = _digest(output)
    capsys.readouterr()

    assert _import(dump_dir, output) == 0

    assert "No import needed" in capsys.readouterr().out
    assert _digest(output) == before


def test_updated_dump_rebuilds_catalogue(tmp_path: Path, capsys) -> None:
    dump_dir = _dump_dir(tmp_path)
    output = dump_dir / "discogs.sqlite"
    assert _import(dump_dir, output) == 0
    assert _search(output, "Second Light", "Artist Two") == []
    capsys.readouterr()

    _write_gzip(dump_dir / _NEWER_DUMP, _UPDATED_RELEASES)
    assert _import(dump_dir, output) == 0

    assert "Catalogue ready: 2 releases and 2 tracks." in capsys.readouterr().out
    candidates = _search(output, "Second Light", "Artist Two")
    assert [candidate["release_id"] for candidate in candidates] == [102]


def test_malformed_newer_dump_preserves_prior_bytes(tmp_path: Path, capsys) -> None:
    dump_dir = _dump_dir(tmp_path)
    output = dump_dir / "discogs.sqlite"
    assert _import(dump_dir, output) == 0
    before = _digest(output)
    capsys.readouterr()

    truncated = gzip.compress(_UPDATED_RELEASES.encode("utf-8"))[:-20]
    (dump_dir / _NEWER_DUMP).write_bytes(truncated)

    assert _import(dump_dir, output) == 1

    assert "Discogs catalogue:" in capsys.readouterr().err
    assert _digest(output) == before
    assert not list(dump_dir.glob("*.import-lock"))
    assert not list(dump_dir.glob("*.import-lock/*"))
    assert _search(output, "Night Lines (Remix)", "Artist One")[0]["release_id"] == 101


def test_insufficient_free_space_refuses_and_writes_nothing(
    tmp_path: Path, capsys
) -> None:
    dump_dir = _dump_dir(tmp_path)
    output = dump_dir / "discogs.sqlite"

    status = _import(dump_dir, output, "--minimum-free-gib", "1000000000")

    assert status == 1
    assert "Free space is below" in capsys.readouterr().err
    assert not output.exists()
    assert not (dump_dir / "discogs.sqlite.import-lock").exists()


def test_held_lock_refuses_and_leaves_lock_in_place(tmp_path: Path, capsys) -> None:
    dump_dir = _dump_dir(tmp_path)
    output = dump_dir / "discogs.sqlite"
    lock = dump_dir / "discogs.sqlite.import-lock"
    lock.mkdir()

    assert _import(dump_dir, output) == 1

    assert "already running" in capsys.readouterr().err
    assert lock.is_dir()
    assert not output.exists()


@pytest.mark.parametrize(
    "payload",
    [b"plain text, not a database\n", None],
    ids=["text-file", "foreign-sqlite"],
)
def test_unrelated_output_is_refused_untouched(
    tmp_path: Path, capsys, payload: bytes | None
) -> None:
    dump_dir = _dump_dir(tmp_path)
    output = dump_dir / "other.sqlite"
    if payload is None:
        with sqlite3.connect(output) as db:
            db.execute("CREATE TABLE unrelated(value TEXT)")
    else:
        output.write_bytes(payload)
    before = _digest(output)

    assert _import(dump_dir, output) == 1

    assert "Discogs catalogue:" in capsys.readouterr().err
    assert _digest(output) == before
    assert not (dump_dir / "other.sqlite.import-lock").exists()


def test_forced_rebuild_replaces_unchanged_sources(tmp_path: Path, capsys) -> None:
    dump_dir = _dump_dir(tmp_path)
    output = dump_dir / "discogs.sqlite"
    assert _import(dump_dir, output) == 0
    capsys.readouterr()

    assert _import(dump_dir, output, "--force") == 0

    assert "Catalogue ready: 1 releases and 1 tracks." in capsys.readouterr().out


def test_launcher_has_valid_shell_syntax_and_is_executable() -> None:
    assert os.access(_LAUNCHER, os.X_OK)
    result = subprocess.run(
        ["bash", "-n", str(_LAUNCHER)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
