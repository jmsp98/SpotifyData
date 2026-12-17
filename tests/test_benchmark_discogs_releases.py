"""Synthetic tests for the bounded release benchmark."""

import gzip
import io
import json
import sqlite3
import sys
from pathlib import Path

import pytest

from scripts import benchmark_discogs_releases as benchmark


def _source(xml: bytes) -> io.BytesIO:
    return io.BytesIO(gzip.compress(xml))


def test_window_skips_and_stops_before_later_releases(monkeypatch):
    monkeypatch.setattr(benchmark, "_check_space", lambda: None)
    source = _source(benchmark.SYNTHETIC_XML)
    with sqlite3.connect(":memory:") as db:
        db.executescript(benchmark.SCHEMA)
        scanned, indexed, compressed_bytes = benchmark._load(db, source, 1, 1)
        assert (scanned, indexed) == (2, 1)
        assert compressed_bytes == source.tell()
        assert db.execute("SELECT id FROM releases").fetchall() == [(2,)]
        assert db.execute("SELECT count(*) FROM tracks").fetchone() == (0,)


def test_window_reports_short_input(monkeypatch):
    monkeypatch.setattr(benchmark, "_check_space", lambda: None)
    with sqlite3.connect(":memory:") as db:
        db.executescript(benchmark.SCHEMA)
        scanned, indexed, _ = benchmark._load(
            db, _source(benchmark.SYNTHETIC_XML), 2, 4
        )
        assert (scanned, indexed) == (3, 0)


def test_original_synthetic_fixture(monkeypatch):
    monkeypatch.setattr(benchmark, "_check_space", lambda: None)
    monkeypatch.setattr(benchmark, "OUTPUT_DIR", benchmark.WORKTREE)
    with sqlite3.connect(":memory:") as db:
        db.executescript(benchmark.SCHEMA)
        scanned, indexed, _ = benchmark._load(db, _source(benchmark.SYNTHETIC_XML), 2)
        assert (scanned, indexed) == (2, 2)
        benchmark._verify_synthetic(db)
        benchmark._make_indexes(db)
        assert len(benchmark._measure_queries(db)) == 4


def test_checks_disk_during_skipped_releases(monkeypatch):
    def reject() -> None:
        raise RuntimeError("disk floor")

    monkeypatch.setattr(benchmark, "_check_space", reject)
    source = _source(b"<releases>" + b'<release id="1"/>' * 101 + b"</releases>")
    with (
        sqlite3.connect(":memory:") as db,
        pytest.raises(RuntimeError, match="disk floor"),
    ):
        db.executescript(benchmark.SCHEMA)
        benchmark._load(db, source, 1, 100)


@pytest.mark.parametrize("xml", [b"<other/>", b"<releases><other/></releases>"])
def test_rejects_unexpected_structure(xml):
    with sqlite3.connect(":memory:") as db, pytest.raises(ValueError):
        db.executescript(benchmark.SCHEMA)
        benchmark._load(db, _source(xml), 1)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (
            ["--dump", "unused", "--skip", "800001", "--limit", "200000"],
            "--skip + --limit",
        ),
        (["--synthetic", "--skip", "1"], "--skip is not supported with --synthetic"),
        (["--dump", "unused", "--skip", "-1"], "--skip must be non-negative"),
        (["--dump", "unused", "--limit", "-1"], "--limit must be between"),
        (["--dump", "unused", "--limit", "0"], "--limit must be between"),
        (["--dump", "unused", "--limit", "200001"], "--limit must be between"),
    ],
)
def test_cli_rejects_invalid_bounds_before_creating_output(
    arguments, message, tmp_path, monkeypatch, capsys
):
    output_dir = tmp_path / "output"
    monkeypatch.setattr(benchmark, "WORKTREE", tmp_path)
    monkeypatch.setattr(benchmark, "OUTPUT_DIR", output_dir)
    monkeypatch.setattr(sys, "argv", ["benchmark", *arguments])
    with pytest.raises(SystemExit) as error:
        benchmark.main()
    assert error.value.code == 2
    assert message in capsys.readouterr().err
    assert not output_dir.exists()


def test_cli_accepts_maximum_scan_bound(tmp_path, monkeypatch, capsys):
    dump = tmp_path / "synthetic.xml.gz"
    dump.write_bytes(gzip.compress(benchmark.SYNTHETIC_XML))
    monkeypatch.setattr(benchmark, "WORKTREE", tmp_path)
    monkeypatch.setattr(benchmark, "OUTPUT_DIR", tmp_path / "output")
    monkeypatch.setattr(benchmark, "_check_space", lambda: None)
    monkeypatch.setattr(benchmark, "MIN_FREE", 0)
    monkeypatch.setattr(
        sys,
        "argv",
        ["benchmark", "--dump", str(dump), "--skip", "800000", "--limit", "200000"],
    )
    benchmark.main()
    result = json.loads(capsys.readouterr().out.split("\n", 1)[1])
    assert result["releases_scanned"] == 3
    assert result["releases_indexed"] == 0
    assert result["releases_skipped_requested"] == 800000


def test_cli_missing_dump_creates_no_database_and_preserves_existing_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    existing = output_dir / "existing.sqlite3"
    existing.write_bytes(b"keep")
    monkeypatch.setattr(benchmark, "WORKTREE", tmp_path)
    monkeypatch.setattr(benchmark, "OUTPUT_DIR", output_dir)
    monkeypatch.setattr(benchmark, "_check_space", lambda: None)
    monkeypatch.setattr(
        sys, "argv", ["benchmark", "--dump", str(tmp_path / "missing.gz")]
    )
    with pytest.raises(FileNotFoundError):
        benchmark.main()
    assert list(output_dir.iterdir()) == [existing]
    assert existing.read_bytes() == b"keep"


def test_cli_retains_partial_database_after_invalid_dump(tmp_path, monkeypatch):
    dump = tmp_path / "invalid.gz"
    dump.write_bytes(b"not gzip")
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    existing = output_dir / "existing.sqlite3"
    existing.write_bytes(b"keep")
    monkeypatch.setattr(benchmark, "WORKTREE", tmp_path)
    monkeypatch.setattr(benchmark, "OUTPUT_DIR", output_dir)
    monkeypatch.setattr(benchmark, "_check_space", lambda: None)
    monkeypatch.setattr(sys, "argv", ["benchmark", "--dump", str(dump)])
    with pytest.raises(gzip.BadGzipFile):
        benchmark.main()
    assert len(list(output_dir.glob("release-benchmark-*.sqlite3"))) == 1
    assert existing.read_bytes() == b"keep"


def test_cli_synthetic_fixture(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(benchmark, "WORKTREE", tmp_path)
    monkeypatch.setattr(benchmark, "OUTPUT_DIR", tmp_path / "output")
    monkeypatch.setattr(benchmark, "_check_space", lambda: None)
    monkeypatch.setattr(benchmark, "MIN_FREE", 0)
    monkeypatch.setattr(sys, "argv", ["benchmark", "--synthetic"])
    benchmark.main()
    result = json.loads(capsys.readouterr().out.split("\n", 1)[1])
    assert result["synthetic_verified"] is True
    assert result["releases_scanned"] == result["releases_indexed"] == 2
