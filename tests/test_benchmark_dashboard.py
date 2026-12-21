"""Synthetic-only tests for the dashboard baseline benchmark."""

import argparse
import json
from pathlib import Path

import pytest

from scripts import benchmark_dashboard as benchmark


def test_generated_history_is_deterministic_and_synthetic(tmp_path: Path) -> None:
    """The same seed gives identical bytes, with only the documented fields."""
    first = benchmark.generate_history(tmp_path / "a", 300)
    second = benchmark.generate_history(tmp_path / "b", 300)

    assert first == second
    files = sorted((tmp_path / "a" / benchmark.RAW_DIR).glob("*.json"))
    assert [path.name for path in files] == [
        f"Streaming_History_Audio_{year}.json" for year in first["years"]
    ]
    for path in files:
        assert (
            path.read_bytes()
            == (tmp_path / "b" / benchmark.RAW_DIR / path.name).read_bytes()
        )
    records = [
        record
        for path in files
        for record in json.loads(path.read_text(encoding="utf-8"))
    ]
    assert len(records) == 300
    assert set(records[0]) == {
        "ts",
        "ms_played",
        "conn_country",
        "master_metadata_track_name",
        "master_metadata_album_artist_name",
        "master_metadata_album_album_name",
    }
    assert all(record["conn_country"] == "GB" for record in records)


def test_record_counts_are_validated() -> None:
    """Sizes must be positive integers within the affordable cap."""
    assert benchmark._positive_sizes("10,20") == (10, 20)
    for value in ("0", "x", "", f"{benchmark.MAX_RECORDS + 1}"):
        with pytest.raises(argparse.ArgumentTypeError):
            benchmark._positive_sizes(value)


def test_repeats_must_be_positive() -> None:
    """Zero repeats would produce no measurements, so the parser rejects it."""
    with pytest.raises(SystemExit):
        benchmark.parse_args(["--repeats", "0"])


def test_summary_statistics_handle_missing_samples() -> None:
    """Medians and ranges are reported only when samples exist."""
    assert benchmark._stats([3.0, 1.0, 2.0]) == {
        "n": 3,
        "median": 2.0,
        "min": 1.0,
        "max": 3.0,
    }
    assert benchmark._stats([]) == {"n": 0}


def test_output_targets_split_single_and_multiple_outputs() -> None:
    """Single and multi-output Dash strings map to id and property pairs."""
    assert benchmark._output_targets("genres-results.children") == [
        {"id": "genres-results", "property": "children"}
    ]
    assert benchmark._output_targets(
        "..tab-panel-a.style...tab-panel-b.children.."
    ) == [
        {"id": "tab-panel-a", "property": "style"},
        {"id": "tab-panel-b", "property": "children"},
    ]


def test_existing_json_output_is_never_overwritten(tmp_path: Path) -> None:
    """The orchestrator refuses to replace an existing results file."""
    target = tmp_path / "results.json"
    target.write_text("{}", encoding="utf-8")

    status = benchmark.main(["--sizes", "10", "--json-out", str(target)])

    assert status == 2
    assert target.read_text(encoding="utf-8") == "{}"


def test_tiny_end_to_end_run_uses_only_temporary_synthetic_data(
    tmp_path: Path,
) -> None:
    """Cold, warm and interaction workers run on a synthetic temporary export."""
    results = benchmark.run_benchmark(
        sizes=(300,), repeats=1, timeout=300, work_dir=tmp_path
    )

    entry = results["sizes"]["300"]
    assert entry["cold"][0]["cache_hit"] is False
    assert entry["warm"][0]["cache_hit"] is True
    sample = entry["cold"][0]["sample"]
    # Overlong plays are kept out of analytical records, so the two reconcile.
    assert sample["records_all"] + sample["overlong_records"] == 300
    assert entry["interactions"][0]["errors"] == {}
    interactions = entry["interactions"][0]["interactions"]
    assert interactions["tab:overview:first"]["response_bytes"] > 499
    # The 693-byte baseline includes the Sessions navigation panel; retain
    # the existing 56-byte headroom for the visibility response.
    assert interactions["tab:overview:revisit"]["response_bytes"] <= 749
    assert "lookup:artist:custom:first" in interactions


def test_worker_rejects_direct_invocation_without_orchestrator(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A worker cannot accidentally process the caller's current directory."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DASHBOARD_BENCHMARK_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="orchestrator"):
        benchmark.main(["--worker", "cold"])
