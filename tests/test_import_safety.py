"""Synthetic characterisation of import risks, not a desired safety contract."""

import json
from pathlib import Path

import pytest

from src.dashboard import cache
from src.pipeline.loader import Loader
from src.pipeline.runner import RunPipeline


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
    cache.save_cache(original, inputs, cache_dir)
    assert cache.is_cache_valid(inputs, cache_dir)

    # The same filename with different bytes replaces, rather than appends to, input.
    first.write_text(json.dumps([event, {**event, "ts": "2024-01-01T12:00:00Z"}]))
    assert not cache.is_cache_valid(inputs, cache_dir)
    replaced = process(inputs)
    assert replaced["play_summary"].iloc[0]["total_plays"] == 3
    cache.save_cache(replaced, inputs, cache_dir)
    assert cache.is_cache_valid(inputs, cache_dir)

    second.rename(inputs / "Streaming_History_Audio_c.json")
    assert not cache.is_cache_valid(inputs, cache_dir)  # Names are hashed too.
    assert process(inputs)["play_summary"].iloc[0]["total_plays"] == 3


def test_characterises_source_change_during_processing_as_valid_stale_cache(
    inputs: Path, tmp_path: Path, event: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Save hashes newer bytes than those actually processed and trusts old results."""
    source = write_history(inputs, "a", [event])
    original_read = Loader._read_json_files

    def read_then_replace(loader: Loader) -> list[dict]:
        records = original_read(loader)
        source.write_text(json.dumps([event, {**event, "ts": "2024-01-01T11:00:00Z"}]))
        return records

    monkeypatch.setattr(Loader, "_read_json_files", read_then_replace)
    result = process(inputs)
    cache_dir = tmp_path / "cache"
    cache.save_cache(result, inputs, cache_dir)
    assert result["play_summary"].iloc[0]["total_plays"] == 1
    assert len(json.loads(source.read_text())) == 2
    assert cache.is_cache_valid(inputs, cache_dir)  # Unsafe false positive.
    assert cache.load_cache(cache_dir)["play_summary"].iloc[0]["total_plays"] == 1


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
    cache.save_cache(result, inputs, cache_dir)
    assert not cache.is_cache_valid(inputs, cache_dir)


def test_characterises_interrupted_save_destroying_previous_cache(
    inputs: Path, tmp_path: Path, event: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_history(inputs, "a", [event])
    cache_dir = tmp_path / "cache"
    cache.save_cache({"result": "last usable"}, inputs, cache_dir)
    assert cache.is_cache_valid(inputs, cache_dir)

    def interrupted_dump(data: dict, file: object, **kwargs: object) -> None:
        file.write(b"partial pickle")
        raise OSError("synthetic interruption")

    monkeypatch.setattr(cache.pickle, "dump", interrupted_dump)
    with pytest.raises(OSError, match="synthetic interruption"):
        cache.save_cache({"result": "replacement"}, inputs, cache_dir)
    assert not cache.is_cache_valid(inputs, cache_dir)
    assert cache.load_cache(cache_dir) is None
    assert (cache_dir / cache.CACHE_FILE.name).read_bytes() == b"partial pickle"
    assert not (cache_dir / cache.HASH_FILE.name).exists()


def test_characterises_failure_before_metadata_commit_losing_previous_cache(
    inputs: Path, tmp_path: Path, event: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_history(inputs, "a", [event])
    cache_dir = tmp_path / "cache"
    cache.save_cache({"result": "last usable"}, inputs, cache_dir)
    original_write = Path.write_text

    def interrupt_metadata(path: Path, *args: object, **kwargs: object) -> int:
        if path == cache_dir / cache.HASH_FILE.name:
            raise OSError("synthetic metadata failure")
        return original_write(path, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", interrupt_metadata)
    with pytest.raises(OSError, match="synthetic metadata failure"):
        cache.save_cache({"result": "replacement"}, inputs, cache_dir)
    assert not cache.is_cache_valid(inputs, cache_dir)
    assert cache.load_cache(cache_dir) is None
    assert not (cache_dir / cache.HASH_FILE.name).exists()


def test_failed_rebuild_does_not_fall_back_to_old_cache(
    inputs: Path, tmp_path: Path, event: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The launcher propagates failure although the previous cache remains on disk."""
    from scripts import run_dashboard

    source = write_history(inputs, "a", [event])
    original_source = source.read_bytes()
    cache_dir = tmp_path / "cache"
    cache.save_cache({"result": "last usable"}, inputs, cache_dir)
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
        run_dashboard, "load_cache", lambda: cache.load_cache(cache_dir)
    )
    monkeypatch.setattr(
        run_dashboard, "_run_pipeline", lambda enrichment: process(inputs)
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
