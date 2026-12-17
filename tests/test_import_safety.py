"""Synthetic characterisation of import risks, not a desired safety contract."""

import json
import hashlib
from pathlib import Path

import pytest

from src.dashboard import cache
from src.pipeline.loader import Loader
from src.pipeline.runner import RunPipeline
from src.pipeline.sources import SourceChangedError


@pytest.fixture
def inputs(tmp_path: Path) -> Path:
    """Keep every source and cache used by these tests outside the project."""
    directory = tmp_path / "history"
    directory.mkdir()
    return directory


@pytest.fixture
def event() -> dict:
    return {
        "ts": "2024-01-01T10:00:00Z",
        "ms_played": 60000,
        "conn_country": "GB",
        "master_metadata_track_name": "Synthetic song",
        "master_metadata_album_artist_name": "Synthetic artist",
        "master_metadata_album_album_name": "Synthetic album",
    }


def write_history(directory: Path, name: str, records: list[dict]) -> Path:
    path = directory / f"Streaming_History_Audio_{name}.json"
    path.write_text(json.dumps(records), encoding="utf-8")
    return path


def process(directory: Path) -> dict:
    pipeline = RunPipeline(data_dir=directory)
    pipeline.run()
    return pipeline.get_all_data()


def save(data: dict, directory: Path, cache_dir: Path) -> None:
    cache.save_cache(
        data, directory, cache_dir, source_hash=cache.compute_raw_data_hash(directory)
    )


def test_characterises_partial_overlap_inflating_counts(
    inputs: Path, event: dict
) -> None:
    """Known shared event is counted twice; that is a risk, not a policy."""
    earlier = {**event, "ts": "2024-01-01T09:00:00Z"}
    later = {**event, "ts": "2024-01-01T11:00:00Z"}
    write_history(inputs, "a", [earlier, event])
    write_history(inputs, "b", [event, later])

    assert Loader(inputs).load().raw_records == [earlier, event, event, later]
    result = process(inputs)
    assert result["play_summary"].iloc[0]["total_plays"] == 4  # Three source events.
    assert result["records"]["msPlayed"].sum() == 240000  # Not 180000.
    assert result["plays_per_song"].iloc[0]["play_count"] == 4
    assert not {"source_file", "source_row"} & set(result["records"].columns)


def test_identical_and_similar_events_cannot_safely_be_deduplicated(
    inputs: Path, event: dict
) -> None:
    """Fixture declares two identical rows to be genuine separate occurrences."""
    similar = {**event, "platform": "different synthetic device"}
    write_history(inputs, "a", [event, event, similar])
    assert Loader(inputs).load().raw_records == [event, event, similar]
    result = process(inputs)
    assert result["play_summary"].iloc[0]["total_plays"] == 3
    assert len(result["records"]) == 3
    assert result["records"]["msPlayed"].sum() == 180000


def test_distinct_inputs_and_replacement_are_reprocessed(
    inputs: Path, tmp_path: Path, event: dict
) -> None:
    first = write_history(inputs, "a", [event])
    second_event = {**event, "ts": "2024-01-01T11:00:00Z"}
    second = write_history(inputs, "b", [second_event])
    cache_dir = tmp_path / "cache"
    original = process(inputs)
    assert original["play_summary"].iloc[0]["total_plays"] == 2
    save(original, inputs, cache_dir)
    assert cache.is_cache_valid(inputs, cache_dir)

    # The same filename with different bytes replaces, rather than appends to, input.
    first.write_text(json.dumps([event, {**event, "ts": "2024-01-01T12:00:00Z"}]))
    assert not cache.is_cache_valid(inputs, cache_dir)
    replaced = process(inputs)
    assert replaced["play_summary"].iloc[0]["total_plays"] == 3
    save(replaced, inputs, cache_dir)
    assert cache.is_cache_valid(inputs, cache_dir)

    second.rename(inputs / "Streaming_History_Audio_c.json")
    assert not cache.is_cache_valid(inputs, cache_dir)  # Names are hashed too.
    assert process(inputs)["play_summary"].iloc[0]["total_plays"] == 3


def test_source_change_during_processing_rejects_stale_cache(
    inputs: Path, tmp_path: Path, event: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The saved identity is the parsed identity, never a later source read."""
    source = write_history(inputs, "a", [event])
    original_read = Loader._read_json_files

    def read_then_replace(loader: Loader) -> list[dict]:
        records = original_read(loader)
        source.write_text(json.dumps([event, {**event, "ts": "2024-01-01T11:00:00Z"}]))
        return records

    monkeypatch.setattr(Loader, "_read_json_files", read_then_replace)
    pipeline = RunPipeline(data_dir=inputs)
    pipeline.run()
    result = pipeline.get_all_data()
    cache_dir = tmp_path / "cache"
    with pytest.raises(SourceChangedError):
        cache.save_cache(result, inputs, cache_dir, source_hash=pipeline.source_hash)
    assert result["play_summary"].iloc[0]["total_plays"] == 1
    assert len(json.loads(source.read_text())) == 2
    assert not cache.is_cache_valid(inputs, cache_dir)
    assert cache.load_cache(cache_dir) is None


def test_source_change_after_save_hash_invalidates_cache(
    inputs: Path, tmp_path: Path, event: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = write_history(inputs, "a", [event])
    result = process(inputs)
    cache_dir = tmp_path / "cache"
    original_dump = cache.pickle.dump

    def replace_then_dump(data: dict, file: object, **kwargs: object) -> None:
        source.write_text(json.dumps([event, event]))
        original_dump(data, file, **kwargs)

    monkeypatch.setattr(cache.pickle, "dump", replace_then_dump)
    source_hash = cache.compute_raw_data_hash(inputs)
    with pytest.raises(SourceChangedError):
        cache.save_cache(result, inputs, cache_dir, source_hash=source_hash)
    assert not cache.is_cache_valid(inputs, cache_dir)


def test_interrupted_save_preserves_previous_cache(
    inputs: Path, tmp_path: Path, event: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_history(inputs, "a", [event])
    cache_dir = tmp_path / "cache"
    save({"result": "last usable"}, inputs, cache_dir)
    assert cache.is_cache_valid(inputs, cache_dir)

    def interrupted_dump(data: dict, file: object, **kwargs: object) -> None:
        file.write(b"partial pickle")
        raise OSError("synthetic interruption")

    monkeypatch.setattr(cache.pickle, "dump", interrupted_dump)
    with pytest.raises(OSError, match="synthetic interruption"):
        save({"result": "replacement"}, inputs, cache_dir)
    assert cache.is_cache_valid(inputs, cache_dir)
    assert cache.load_cache(cache_dir) == {"result": "last usable"}
    assert len(list(cache_dir.iterdir())) == 1


def test_failure_at_replace_preserves_previous_cache(
    inputs: Path, tmp_path: Path, event: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_history(inputs, "a", [event])
    cache_dir = tmp_path / "cache"
    save({"result": "last usable"}, inputs, cache_dir)

    def interrupt_replace(*args: object) -> None:
        raise OSError("synthetic replace failure")

    monkeypatch.setattr(cache.os, "replace", interrupt_replace)
    with pytest.raises(OSError, match="synthetic replace failure"):
        save({"result": "replacement"}, inputs, cache_dir)
    assert cache.is_cache_valid(inputs, cache_dir)
    assert cache.load_cache(cache_dir) == {"result": "last usable"}
    assert len(list(cache_dir.iterdir())) == 1


def test_failed_rebuild_does_not_fall_back_to_old_cache(
    inputs: Path, tmp_path: Path, event: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The launcher propagates failure although the previous cache remains on disk."""
    from scripts import run_dashboard

    source = write_history(inputs, "a", [event])
    original_source = source.read_bytes()
    cache_dir = tmp_path / "cache"
    save({"result": "last usable"}, inputs, cache_dir)
    source.write_text("[broken JSON", encoding="utf-8")

    class SyntheticEnrichment:
        needs_refresh = False
        fingerprint = None
        warning = None

        def __init__(self, source_hash: str) -> None:
            pass

    monkeypatch.setattr(run_dashboard, "DiscogsEnrichment", SyntheticEnrichment)
    monkeypatch.setattr(
        run_dashboard,
        "compute_raw_data_hash",
        lambda: cache.compute_raw_data_hash(inputs),
    )
    monkeypatch.setattr(
        run_dashboard,
        "is_cache_valid",
        lambda enrichment_fingerprint: cache.is_cache_valid(
            inputs, cache_dir, enrichment_fingerprint
        ),
    )
    monkeypatch.setattr(
        run_dashboard,
        "load_cache",
        lambda **kwargs: cache.load_cache(cache_dir, **kwargs),
    )
    monkeypatch.setattr(
        run_dashboard, "_run_pipeline", lambda enrichment, source_hash: process(inputs)
    )
    with pytest.raises(json.JSONDecodeError):
        run_dashboard._load_or_run_pipeline(reprocess=False)
    assert not cache.is_cache_valid(inputs, cache_dir)
    assert cache.load_cache(cache_dir) == {"result": "last usable"}
    source.write_bytes(original_source)
    assert cache.is_cache_valid(inputs, cache_dir)
    assert run_dashboard._load_or_run_pipeline(reprocess=False) == {
        "result": "last usable"
    }


def test_loader_hashes_exact_bytes_and_preserves_order(
    inputs: Path, event: dict
) -> None:
    second = write_history(inputs, "b", [event, event])
    first = write_history(inputs, "a", [{**event, "platform": "first"}])
    loader = Loader(inputs).load()
    assert loader.raw_records == [{**event, "platform": "first"}, event, event]
    assert loader.source_hash == cache.compute_raw_data_hash(inputs)
    assert loader.source_digests == [
        (path.name, hashlib.sha256(path.read_bytes()).hexdigest())
        for path in (first, second)
    ]


@pytest.mark.parametrize("change", ["add", "remove", "rename"])
def test_loader_rejects_source_set_changes(
    inputs: Path, event: dict, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    first = write_history(inputs, "a", [event])
    second = write_history(inputs, "b", [event])
    read_bytes = Path.read_bytes

    def read_and_change(path: Path) -> bytes:
        contents = read_bytes(path)
        if path == first:
            if change == "add":
                write_history(inputs, "c", [event])
            elif change == "remove":
                second.unlink()
            else:
                second.rename(inputs / "Streaming_History_Audio_c.json")
        return contents

    monkeypatch.setattr(Path, "read_bytes", read_and_change)
    with pytest.raises(SourceChangedError, match="relaunch"):
        Loader(inputs).load()


@pytest.mark.parametrize(
    "contents,error",
    [
        (b"", json.JSONDecodeError),
        (b"\xff", UnicodeDecodeError),
        (b"\xef\xbb\xbf[]", json.JSONDecodeError),
    ],
)
def test_loader_preserves_invalid_file_errors(
    inputs: Path, contents: bytes, error: type[Exception]
) -> None:
    (inputs / "Streaming_History_Audio_a.json").write_bytes(contents)
    with pytest.raises(error):
        Loader(inputs).load()


def test_loader_replacement_before_read_uses_replacement_bytes(
    inputs: Path, event: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = write_history(inputs, "a", [event])
    second = write_history(inputs, "b", [event])
    replacement = json.dumps([event, event]).encode()
    read_bytes = Path.read_bytes

    def replace_before_next_read(path: Path) -> bytes:
        contents = read_bytes(path)
        if path == first:
            second.write_bytes(replacement)
        return contents

    monkeypatch.setattr(Path, "read_bytes", replace_before_next_read)
    loader = Loader(inputs).load()
    assert loader.raw_records == [event, event, event]
    assert loader.source_digests[1][1] == hashlib.sha256(replacement).hexdigest()
    assert loader.source_hash == cache.compute_raw_data_hash(inputs)


def test_pipeline_rejects_change_before_enrichment(inputs: Path, event: dict) -> None:
    source = write_history(inputs, "a", [event])
    identity = cache.compute_raw_data_hash(inputs)
    source.write_text(json.dumps([event, event]))
    called = []
    pipeline = RunPipeline(
        inputs,
        album_enricher=lambda albums: called.append(albums),
        expected_source_hash=identity,
    )
    with pytest.raises(SourceChangedError):
        pipeline.run()
    assert not called


def test_load_rejects_a_different_cache_generation(
    inputs: Path, tmp_path: Path, event: dict
) -> None:
    source = write_history(inputs, "a", [event])
    old_hash = cache.compute_raw_data_hash(inputs)
    cache_dir = tmp_path / "cache"
    save({"result": "old"}, inputs, cache_dir)
    assert cache.is_cache_valid(inputs, cache_dir)
    source.write_text(json.dumps([event, event]))
    save({"result": "new"}, inputs, cache_dir)
    assert cache.load_cache(cache_dir, source_hash=old_hash) is None
    assert cache.load_cache(
        cache_dir, source_hash=cache.compute_raw_data_hash(inputs)
    ) == {"result": "new"}


def test_no_sources_and_empty_array_preserve_loader_behaviour(inputs: Path) -> None:
    with pytest.raises(FileNotFoundError, match="No Spotify listening history"):
        Loader(inputs).load()
    write_history(inputs, "a", [])
    assert Loader(inputs).load().raw_records == []


def test_launcher_rejects_source_change_during_cache_hit(
    history_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts import run_dashboard

    class SyntheticEnrichment:
        needs_refresh = False
        fingerprint = None
        warning = None

        def __init__(self, source_hash: str) -> None:
            pass

    monkeypatch.setattr(run_dashboard, "DiscogsEnrichment", SyntheticEnrichment)
    save({"result": "cached"}, history_dir, Path("data/cache"))
    real_load = run_dashboard.load_cache

    def load_then_change(**kwargs: object) -> dict:
        data = real_load(**kwargs)
        write_history(history_dir, "added", [])
        return data

    monkeypatch.setattr(run_dashboard, "load_cache", load_then_change)
    with pytest.raises(SourceChangedError, match="relaunch"):
        run_dashboard._load_or_run_pipeline(False)


def test_launcher_rejects_source_change_after_cache_save(
    history_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts import run_dashboard

    real_save = run_dashboard.save_cache

    def save_then_change(*args: object, **kwargs: object) -> None:
        real_save(*args, **kwargs)
        write_history(history_dir, "added", [])

    monkeypatch.setattr(run_dashboard, "save_cache", save_then_change)
    with pytest.raises(SourceChangedError, match="relaunch"):
        run_dashboard._load_or_run_pipeline(True)
    assert not cache.is_cache_valid(history_dir)
