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
    monkeypatch.setattr(benchmark, "_check_space", lambda _: None)
    source = _source(benchmark.SYNTHETIC_XML)
    with sqlite3.connect(":memory:") as db:
        db.executescript(benchmark.SCHEMA)
        scanned, indexed, compressed_bytes = benchmark._load(db, source, 1, 1)
        assert (scanned, indexed) == (2, 1)
        assert compressed_bytes == source.tell()
        assert db.execute("SELECT id FROM releases").fetchall() == [(2,)]
        assert db.execute("SELECT count(*) FROM tracks").fetchone() == (0,)


def test_window_reports_short_input(monkeypatch):
    monkeypatch.setattr(benchmark, "_check_space", lambda _: None)
    with sqlite3.connect(":memory:") as db:
        db.executescript(benchmark.SCHEMA)
        scanned, indexed, _ = benchmark._load(
            db, _source(benchmark.SYNTHETIC_XML), 2, 4
        )
        assert (scanned, indexed) == (3, 0)


def test_original_synthetic_fixture(monkeypatch):
    monkeypatch.setattr(benchmark, "_check_space", lambda _: None)
    monkeypatch.setattr(benchmark, "OUTPUT_DIR", benchmark.WORKTREE)
    with sqlite3.connect(":memory:") as db:
        db.executescript(benchmark.SCHEMA)
        scanned, indexed, _ = benchmark._load(db, _source(benchmark.SYNTHETIC_XML), 2)
        assert (scanned, indexed) == (2, 2)
        benchmark._verify_synthetic(db)
        benchmark._make_indexes(db, benchmark.OUTPUT_DIR)
        assert len(benchmark._measure_queries(db)) == 4


def test_checks_disk_during_skipped_releases(monkeypatch):
    def reject(_: Path) -> None:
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


def test_cli_missing_output_parent_is_clear_argparse_error(
    tmp_path, monkeypatch, capsys
):
    output_dir = tmp_path / "missing-parent" / "run"
    monkeypatch.setattr(benchmark, "WORKTREE", tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        ["benchmark", "--synthetic", "--output-dir", str(output_dir)],
    )
    with pytest.raises(SystemExit) as error:
        benchmark.main()
    assert error.value.code == 2
    assert "--output-dir parent must already exist" in capsys.readouterr().err
    assert not output_dir.parent.exists()


def test_cli_accepts_maximum_scan_bound(tmp_path, monkeypatch, capsys):
    dump = tmp_path / "synthetic.xml.gz"
    dump.write_bytes(gzip.compress(benchmark.SYNTHETIC_XML))
    monkeypatch.setattr(benchmark, "WORKTREE", tmp_path)
    monkeypatch.setattr(benchmark, "OUTPUT_DIR", tmp_path / "output")
    monkeypatch.setattr(benchmark, "_check_space", lambda _: None)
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
    monkeypatch.setattr(benchmark, "_check_space", lambda _: None)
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
    monkeypatch.setattr(benchmark, "_check_space", lambda _: None)
    monkeypatch.setattr(sys, "argv", ["benchmark", "--dump", str(dump)])
    with pytest.raises(gzip.BadGzipFile):
        benchmark.main()
    assert len(list(output_dir.glob("release-benchmark-*.sqlite3"))) == 1
    assert existing.read_bytes() == b"keep"


def test_cli_synthetic_fixture(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(benchmark, "WORKTREE", tmp_path)
    monkeypatch.setattr(benchmark, "OUTPUT_DIR", tmp_path / "output")
    monkeypatch.setattr(benchmark, "_check_space", lambda _: None)
    monkeypatch.setattr(benchmark, "MIN_FREE", 0)
    monkeypatch.setattr(sys, "argv", ["benchmark", "--synthetic"])
    benchmark.main()
    result = json.loads(capsys.readouterr().out.split("\n", 1)[1])
    assert result["synthetic_verified"] is True
    assert result["releases_scanned"] == result["releases_indexed"] == 2


def test_cli_creates_explicit_fresh_output_directory(tmp_path, monkeypatch, capsys):
    output_dir = tmp_path / "run-1"
    monkeypatch.setattr(benchmark, "WORKTREE", tmp_path)
    monkeypatch.setattr(benchmark, "_check_space", lambda _: None)
    monkeypatch.setattr(
        sys, "argv", ["benchmark", "--synthetic", "--output-dir", str(output_dir)]
    )
    benchmark.main()
    output_line, result_text = capsys.readouterr().out.split("\n", 1)
    output = Path(output_line.removeprefix("Output database: "))
    assert output.parent == output_dir
    assert list(output_dir.iterdir()) == [output]
    assert json.loads(result_text)["synthetic_verified"] is True
    with sqlite3.connect(output) as db:
        assert db.execute("SELECT count(*) FROM releases").fetchone() == (2,)


@pytest.mark.parametrize("kind", ["directory", "file", "symlink"])
def test_cli_refuses_existing_explicit_output_without_changing_it(
    kind, tmp_path, monkeypatch
):
    source = tmp_path / "source.gz"
    contents = gzip.compress(benchmark.SYNTHETIC_XML)
    source.write_bytes(contents)
    output_dir = tmp_path / "run"
    if kind == "directory":
        output_dir.mkdir()
        (output_dir / "keep").write_bytes(b"keep")
    elif kind == "file":
        output_dir.write_bytes(b"keep")
    else:
        output_dir.symlink_to(source)
    monkeypatch.setattr(benchmark, "WORKTREE", tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        ["benchmark", "--dump", str(source), "--output-dir", str(output_dir)],
    )
    with pytest.raises(FileExistsError):
        benchmark.main()
    assert source.read_bytes() == contents
    if kind == "directory":
        assert (output_dir / "keep").read_bytes() == b"keep"
        assert len(list(output_dir.iterdir())) == 1
    elif kind == "file":
        assert output_dir.read_bytes() == b"keep"
    else:
        assert output_dir.is_symlink()


def test_cli_rejects_output_parent_symlink_outside_worktree(tmp_path, monkeypatch):
    worktree = tmp_path / "worktree"
    worktree.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (worktree / "link").symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(benchmark, "WORKTREE", worktree)
    monkeypatch.setattr(
        sys,
        "argv",
        ["benchmark", "--synthetic", "--output-dir", str(worktree / "link" / "run")],
    )
    with pytest.raises(RuntimeError, match="inside the worktree"):
        benchmark.main()
    assert not (outside / "run").exists()


def test_cli_explicit_directory_retains_partial_on_invalid_input(tmp_path, monkeypatch):
    source = tmp_path / "invalid.gz"
    source.write_bytes(b"not gzip")
    output_dir = tmp_path / "run"
    monkeypatch.setattr(benchmark, "WORKTREE", tmp_path)
    monkeypatch.setattr(benchmark, "_check_space", lambda _: None)
    monkeypatch.setattr(
        sys,
        "argv",
        ["benchmark", "--dump", str(source), "--output-dir", str(output_dir)],
    )
    with pytest.raises(gzip.BadGzipFile):
        benchmark.main()
    assert len(list(output_dir.glob("release-benchmark-*.sqlite3"))) == 1
    assert source.read_bytes() == b"not gzip"


def test_cli_missing_source_does_not_create_explicit_directory(tmp_path, monkeypatch):
    output_dir = tmp_path / "run"
    monkeypatch.setattr(benchmark, "WORKTREE", tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "benchmark",
            "--dump",
            str(tmp_path / "missing"),
            "--output-dir",
            str(output_dir),
        ],
    )
    with pytest.raises(FileNotFoundError):
        benchmark.main()
    assert not output_dir.exists()


def test_cli_explicit_directory_is_used_for_free_space_checks(tmp_path, monkeypatch):
    output_dir = tmp_path / "run"
    calls = []
    real_disk_usage = benchmark.shutil.disk_usage

    def disk_usage(path):
        calls.append(path)
        return real_disk_usage(path)

    monkeypatch.setattr(benchmark, "WORKTREE", tmp_path)
    monkeypatch.setattr(benchmark, "MIN_FREE", 0)
    monkeypatch.setattr(benchmark.shutil, "disk_usage", disk_usage)
    monkeypatch.setattr(
        sys, "argv", ["benchmark", "--synthetic", "--output-dir", str(output_dir)]
    )
    benchmark.main()
    assert calls and all(path == output_dir for path in calls)


def test_cli_keeps_new_directory_if_initial_space_check_fails(tmp_path, monkeypatch):
    output_dir = tmp_path / "run"

    def reject(_: Path) -> None:
        raise RuntimeError("disk floor")

    monkeypatch.setattr(benchmark, "WORKTREE", tmp_path)
    monkeypatch.setattr(benchmark, "_check_space", reject)
    monkeypatch.setattr(
        sys, "argv", ["benchmark", "--synthetic", "--output-dir", str(output_dir)]
    )
    with pytest.raises(RuntimeError, match="disk floor"):
        benchmark.main()
    assert output_dir.is_dir()
    assert list(output_dir.iterdir()) == []


def test_cli_database_name_collision_does_not_overwrite_source(tmp_path, monkeypatch):
    class FixedUuid:
        hex = "fixed"

    source = tmp_path / "release-benchmark-fixed.sqlite3"
    contents = gzip.compress(benchmark.SYNTHETIC_XML)
    source.write_bytes(contents)
    monkeypatch.setattr(benchmark, "WORKTREE", tmp_path)
    monkeypatch.setattr(benchmark, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(benchmark, "_check_space", lambda _: None)
    monkeypatch.setattr(benchmark.uuid, "uuid4", FixedUuid)
    monkeypatch.setattr(sys, "argv", ["benchmark", "--dump", str(source)])
    with pytest.raises(FileExistsError):
        benchmark.main()
    assert source.read_bytes() == contents


def test_cli_checks_selected_directory_while_skipping(tmp_path, monkeypatch):
    source = tmp_path / "source.gz"
    source.write_bytes(
        gzip.compress(b"<releases>" + b'<release id="1"/>' * 101 + b"</releases>")
    )
    output_dir = tmp_path / "run"
    checks = []

    def check(path):
        checks.append(path)
        if len(checks) == 2:
            raise RuntimeError("sampled disk stop")

    monkeypatch.setattr(benchmark, "WORKTREE", tmp_path)
    monkeypatch.setattr(benchmark, "_check_space", check)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "benchmark",
            "--dump",
            str(source),
            "--skip",
            "100",
            "--limit",
            "1",
            "--output-dir",
            str(output_dir),
        ],
    )
    with pytest.raises(RuntimeError, match="sampled disk stop"):
        benchmark.main()
    assert checks == [output_dir, output_dir]
    assert len(list(output_dir.glob("release-benchmark-*.sqlite3"))) == 1
