"""Synthetic end-to-end coverage of import overlap reporting."""

import json
import hashlib
import pickle
from pathlib import Path

import pandas as pd
import pytest

from src.dashboard import cache
from src.pipeline.import_overlap import summarise_import_overlap
from src.pipeline.loader import Loader
from src.pipeline.preprocessor import DataPreprocessor
from src.pipeline.runner import RunPipeline
from src.pipeline.sources import SourceChangedError


def test_pipeline_reports_overlap_without_removing_repeated_listens(
    tmp_path: Path,
) -> None:
    event = {
        "ts": "2024-01-01T10:00:00Z",
        "ms_played": 60000,
        "conn_country": "GB",
        "master_metadata_track_name": "Synthetic song",
        "master_metadata_album_artist_name": "Synthetic artist",
        "master_metadata_album_album_name": "Synthetic album",
    }
    first = tmp_path / "Streaming_History_Audio_a.json"
    second = tmp_path / "Streaming_History_Audio_b.json"
    first.write_text(json.dumps([event, event, event]))
    second.write_text(json.dumps([event, event]))

    pipeline = RunPipeline(tmp_path)
    pipeline.run()
    data = pipeline.get_all_data()

    assert data["import_overlap"]["overlapping_pairs"] == [
        {
            "files": [1, 2],
            "start_utc": "2024-01-01T10:00:00+00:00",
            "end_utc": "2024-01-01T10:00:00+00:00",
            "candidate_rows": 2,
        }
    ]
    assert data["play_summary"].iloc[0]["total_plays"] == 5
    assert data["records"]["msPlayed"].sum() == 300000
    assert first.exists() and second.exists()


@pytest.fixture
def event() -> dict:
    return {
        "ts": "2024-01-01T10:00:00Z",
        "ms_played": 60000,
        "conn_country": "GB",
        "master_metadata_track_name": "private synthetic track",
        "master_metadata_album_artist_name": "private synthetic artist",
        "master_metadata_album_album_name": "synthetic album",
        "ip_addr": "192.0.2.123",
    }


def _write(directory: Path, name: str, content: bytes) -> Path:
    path = directory / f"Streaming_History_Audio_{name}.json"
    path.write_bytes(content)
    return path


def test_nonmusic_diagnostics_follow_pipeline_classification() -> None:
    from src.dashboard.import_warning import import_warning

    fields = (
        "episode_name",
        "episode_show_name",
        "spotify_episode_uri",
        "audiobook_title",
        "audiobook_uri",
        "audiobook_chapter_uri",
        "audiobook_chapter_title",
    )
    base = {
        "ts": "invalid",
        "master_metadata_album_artist_name": "Artist",
        "master_metadata_track_name": None,
        "ms_played": None,
    }
    excluded = [{**base, field: " content "} for field in fields]
    excluded += [
        {**base, "episode_name": False},
        {**base, "episode_name": 0, "master_metadata_track_name": "  "},
        {**base, "episode_name": []},
    ]
    retained = [
        {**base, "episode_name": "   ", "master_metadata_track_name": "Song"},
        {**base, "episode_name": None, "master_metadata_track_name": "Song"},
        {**base, "episode_name": "podcast", "master_metadata_track_name": "Song"},
        {**base, "episode_name": "podcast", "master_metadata_track_name": 0},
        {**base, "episode_name": " ", "master_metadata_track_name": ""},
        {**base, "master_metadata_track_name": ""},
    ]
    rows = [*excluded, *retained]
    frame = pd.DataFrame([{**row, "fixture_id": i} for i, row in enumerate(rows)])
    normalised = DataPreprocessor()._normalise_columns(frame)
    assert normalised["fixture_id"].tolist() == list(range(len(excluded), len(rows)))

    content = json.dumps(rows).encode()
    result = summarise_import_overlap([content, b" " + content])
    assert result["files"] == [
        {"file": number, "unassessed_rows": 6, "unparseable_timestamps": 6}
        for number in (1, 2)
    ]

    only_nonmusic = json.dumps(excluded).encode()
    quiet = summarise_import_overlap([only_nonmusic, b" " + only_nonmusic])
    assert quiet["files"] == [
        {"file": number, "unassessed_rows": 0, "unparseable_timestamps": 0}
        for number in (1, 2)
    ]
    assert import_warning(quiet) is None


def test_nonmusic_spans_identity_and_repeated_music_are_preserved(
    tmp_path: Path, event: dict
) -> None:
    podcast = {"ts": "2023-12-01T00:00:00Z", "episode_name": "Podcast"}
    audiobook = {"ts": "2024-02-01T00:00:00Z", "audiobook_uri": "Book"}
    first = json.dumps([podcast, event, event, audiobook]).encode()
    second = json.dumps([event, podcast]).encode()
    for name, content in (("a", first), ("b", second), ("c", first)):
        _write(tmp_path, name, content)

    loader = Loader(tmp_path).load()
    assert loader.raw_records == json.loads(first) + json.loads(second) + json.loads(
        first
    )
    summary = loader.import_overlap
    assert summary["identical_groups"] == [[1, 3]]
    assert summary["overlapping_pairs"] == [
        {
            "files": pair,
            "start_utc": "2023-12-01T00:00:00+00:00",
            "end_utc": "2024-01-01T10:00:00+00:00",
            "candidate_rows": 1,
        }
        for pair in ([1, 2], [2, 3])
    ]
    assert all(item["unassessed_rows"] == 0 for item in summary["files"])

    pipeline = RunPipeline(tmp_path)
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["import_overlap"] == summary
    assert data["play_summary"].iloc[0]["total_plays"] == 5
    assert data["records"]["msPlayed"].sum() == 300000


def test_nonmusic_only_identical_bytes_and_mixed_candidates(event: dict) -> None:
    nonmusic = {"ts": "invalid", "episode_name": "Podcast"}
    content = json.dumps([nonmusic]).encode()
    identical = summarise_import_overlap([content, content, b" " + content])
    assert identical["identical_groups"] == [[1, 2]]
    assert identical["overlapping_pairs"] == []
    assert all(item["unassessed_rows"] == 0 for item in identical["files"])

    mixed = {**event, "episode_name": "Podcast"}
    unknown = {**event, "master_metadata_track_name": None, "episode_name": " "}
    first = json.dumps([nonmusic, mixed, mixed, unknown]).encode()
    second = json.dumps([mixed, unknown]).encode()
    result = summarise_import_overlap([first, second])
    assert result["identical_groups"] == []
    assert result["overlapping_pairs"][0]["candidate_rows"] == 1
    assert [item["unassessed_rows"] for item in result["files"]] == [1, 1]
    assert [item["unparseable_timestamps"] for item in result["files"]] == [0, 0]


def test_loader_parses_each_input_once(
    tmp_path: Path, event: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = json.dumps([event]).encode()
    _write(tmp_path, "a", content)
    _write(tmp_path, "b", b" " + content)
    original_loads = json.loads
    parsed = []

    def count_loads(*args, **kwargs):
        parsed.append(1)
        return original_loads(*args, **kwargs)

    monkeypatch.setattr(json, "loads", count_loads)
    loader = Loader(tmp_path).load()
    assert len(parsed) == 2
    assert loader.import_overlap["overlapping_pairs"][0]["candidate_rows"] == 1
    assert loader.raw_records == [event, event]


def test_single_file_skips_overlap_analysis_but_validates_rows(
    tmp_path: Path, event: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.pipeline import import_overlap

    path = _write(tmp_path, "a", json.dumps([event]).encode())

    def reject_analysis(*args, **kwargs):
        pytest.fail("single-file overlap analysis should be skipped")

    monkeypatch.setattr(import_overlap.pd, "to_datetime", reject_analysis)
    loader = Loader(tmp_path).load()
    assert loader.raw_records == [event]
    assert loader.import_overlap == {
        "files": [],
        "identical_groups": [],
        "overlapping_pairs": [],
    }
    path.write_bytes(b"[1]")
    with pytest.raises(ValueError, match="array of objects"):
        Loader(tmp_path).load()


def test_single_file_with_unassessable_row_has_no_overlap_warning(
    tmp_path: Path, event: dict
) -> None:
    from src.dashboard.import_warning import import_warning

    event["ts"] = "not a timestamp"
    _write(tmp_path, "a", json.dumps([event]).encode())
    summary = Loader(tmp_path).load().import_overlap
    assert import_warning(summary) is None


def test_parsed_loader_matches_byte_api_for_mixed_inputs(
    tmp_path: Path, event: dict
) -> None:
    first = json.dumps([event, event, {**event, "ts": "invalid"}]).encode()
    second = b"\r\n" + json.dumps([event, {**event, "ms_played": None}]).encode()
    contents = [first, b"[]", first, second]
    for index, content in enumerate(contents):
        _write(tmp_path, str(index), content)

    loader = Loader(tmp_path).load()
    assert loader.import_overlap == summarise_import_overlap(iter(contents))
    assert loader.import_overlap["identical_groups"] == [[1, 3]]
    assert loader.import_overlap["overlapping_pairs"][0]["candidate_rows"] == 1
    assert loader.import_overlap["files"][0]["unparseable_timestamps"] == 1
    assert len(loader.raw_records) == 8


def test_cache_hit_preserves_summary_and_invalidates_on_change(
    tmp_path: Path, event: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts import run_dashboard

    monkeypatch.chdir(tmp_path)
    history = tmp_path / "data/raw/SpotifyExtendedStreamingHistory"
    history.mkdir(parents=True)
    nonmusic = {"ts": "invalid", "audiobook_title": "Synthetic book"}
    content = json.dumps([event, nonmusic]).encode()
    _write(history, "sensitive_name", content)
    second = _write(history, "second", content)

    class SyntheticEnrichment:
        needs_refresh = False
        fingerprint = None
        warning = None

        def __init__(self, source_hash: str) -> None:
            pass

        def enrich(self, albums):
            return albums

    monkeypatch.setattr(run_dashboard, "DiscogsEnrichment", SyntheticEnrichment)
    fresh = run_dashboard._load_or_run_pipeline(False)
    assert fresh["import_overlap"]["identical_groups"] == [[1, 2]]
    assert all(
        item["unassessed_rows"] == item["unparseable_timestamps"] == 0
        for item in fresh["import_overlap"]["files"]
    )

    def reject_pipeline(*args, **kwargs):
        pytest.fail("valid cache should not reprocess")

    with monkeypatch.context() as patch:
        patch.setattr(run_dashboard, "_run_pipeline", reject_pipeline)
        cached = run_dashboard._load_or_run_pipeline(False)
    assert cached["import_overlap"] == fresh["import_overlap"]
    assert cached["play_summary"].iloc[0]["total_plays"] == 2

    serialised_summary = pickle.dumps(cached["import_overlap"])
    for private in (
        b"sensitive_name",
        b"private synthetic track",
        b"private synthetic artist",
        b"192.0.2.123",
        hashlib.sha256(content).digest(),
        hashlib.sha256(content).hexdigest().encode(),
    ):
        assert private not in serialised_summary
    cache_bytes = (tmp_path / "data/cache/pipeline_cache.pkl").read_bytes()
    assert b"sensitive_name" not in cache_bytes
    assert b"192.0.2.123" not in cache_bytes
    assert hashlib.sha256(content).hexdigest().encode() not in cache_bytes

    second.write_bytes(b" " + content)
    assert not cache.is_cache_valid(history, tmp_path / "data/cache")
    changed = run_dashboard._load_or_run_pipeline(False)
    assert changed["import_overlap"]["identical_groups"] == []
    assert changed["import_overlap"]["overlapping_pairs"][0]["candidate_rows"] == 1
    assert changed["play_summary"].iloc[0]["total_plays"] == 2


def test_overlap_uses_bytes_parsed_even_when_source_changes_after_read(
    tmp_path: Path, event: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = json.dumps([event]).encode()
    first = _write(tmp_path, "a", content)
    second = _write(tmp_path, "b", content)
    replacement = json.dumps([{**event, "ts": "2024-01-02T10:00:00Z"}]).encode()
    original_read = Path.read_bytes
    reads = []

    def read_then_replace(path: Path) -> bytes:
        contents = original_read(path)
        if path in (first, second):
            reads.append(path)
        if path == second:
            path.write_bytes(replacement)
        return contents

    monkeypatch.setattr(Path, "read_bytes", read_then_replace)
    pipeline = RunPipeline(tmp_path)
    pipeline.run()
    data = pipeline.get_all_data()
    assert reads == [first, second]
    assert data["import_overlap"] == summarise_import_overlap([content, content])
    assert data["play_summary"].iloc[0]["total_plays"] == 2
    with pytest.raises(SourceChangedError):
        cache.save_cache(
            data, tmp_path, tmp_path / "cache", source_hash=pipeline.source_hash
        )
    assert first.read_bytes() == content
    assert second.read_bytes() == replacement


def test_replacement_before_read_is_used_for_summary_and_records(
    tmp_path: Path, event: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = json.dumps([event]).encode()
    first = _write(tmp_path, "a", content)
    second = _write(tmp_path, "b", content)
    replacement = json.dumps([event, event]).encode()
    original_read = Path.read_bytes

    def replace_before_next_read(path: Path) -> bytes:
        contents = original_read(path)
        if path == first:
            second.write_bytes(replacement)
        return contents

    monkeypatch.setattr(Path, "read_bytes", replace_before_next_read)
    pipeline = RunPipeline(tmp_path)
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["import_overlap"] == summarise_import_overlap([content, replacement])
    assert data["import_overlap"]["overlapping_pairs"][0]["candidate_rows"] == 1
    assert data["play_summary"].iloc[0]["total_plays"] == 3
    assert pipeline.source_hash == cache.compute_raw_data_hash(tmp_path)


@pytest.mark.parametrize("content", [b"", b"{", b"\xff", b"{}", b"null", b"[1]"])
def test_invalid_input_is_rejected_even_for_one_file(
    tmp_path: Path, content: bytes
) -> None:
    _write(tmp_path, "a", content)
    with pytest.raises((ValueError, UnicodeDecodeError)):
        RunPipeline(tmp_path).run()


@pytest.mark.parametrize("count", [1, 2])
@pytest.mark.parametrize(
    ("content", "error"),
    [
        (b"", json.JSONDecodeError),
        (b"{", json.JSONDecodeError),
        (b"\xff", UnicodeDecodeError),
        (b"\xef\xbb\xbf[]", json.JSONDecodeError),
        (b"{}", ValueError),
        (b"null", ValueError),
        (b"[1]", ValueError),
    ],
)
def test_loader_preserves_input_validation_errors(
    tmp_path: Path, count: int, content: bytes, error: type[Exception]
) -> None:
    _write(tmp_path, "a", content)
    if count == 2:
        _write(tmp_path, "b", b"[]")
    with pytest.raises(error):
        Loader(tmp_path).load()


def test_reloading_after_failure_clears_previous_summary(
    tmp_path: Path, event: dict
) -> None:
    path = _write(tmp_path, "a", json.dumps([event]).encode())
    loader = Loader(tmp_path).load()
    assert loader.import_overlap is not None
    path.write_bytes(b"[1]")
    with pytest.raises(ValueError):
        loader.load()
    assert loader.import_overlap is None
    assert loader.source_hash is None


def test_previous_cache_schema_is_rejected(tmp_path: Path, event: dict) -> None:
    _write(tmp_path, "a", json.dumps([event]).encode())
    pipeline = RunPipeline(tmp_path)
    pipeline.run()
    cache_dir = tmp_path / "cache"
    cache.save_cache(
        pipeline.get_all_data(), tmp_path, cache_dir, source_hash=pipeline.source_hash
    )
    cache_file = cache_dir / cache.CACHE_FILE.name
    header, payload = cache_file.read_bytes().split(b"\n", 1)
    metadata = json.loads(header)
    assert metadata["schema_version"] == 12
    metadata["schema_version"] = 11
    cache_file.write_bytes(json.dumps(metadata).encode() + b"\n" + payload)
    assert not cache.is_cache_valid(tmp_path, cache_dir)
    assert cache.load_cache(cache_dir) is None
