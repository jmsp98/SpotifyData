"""Characterise cache behaviour using only temporary files."""

import json
import io
import pickle
from pathlib import Path

import pandas as pd
import pytest

from src.dashboard import cache
from src.dashboard.cache import (
    compute_raw_data_hash,
    is_cache_valid,
    load_cache,
    save_cache as _save_cache,
)
from src.pipeline.runner import RunPipeline


def save_cache(
    data, data_dir, cache_dir=Path("data/cache"), enrichment_fingerprint=None
):
    _save_cache(
        data,
        data_dir,
        cache_dir,
        enrichment_fingerprint,
        source_hash=compute_raw_data_hash(data_dir),
    )


def test_cache_isolation_and_enrichment_invalidation(
    history_dir: Path, tmp_path: Path
) -> None:
    """Independent cache directories track the optional enrichment input."""
    first = tmp_path / "first-cache"
    second = tmp_path / "second-cache"
    save_cache({"result": "enriched"}, history_dir, first, "revision-a")
    assert is_cache_valid(history_dir, first, "revision-a")
    assert load_cache(first) == {"result": "enriched"}
    assert not is_cache_valid(history_dir, first, "revision-b")
    assert not is_cache_valid(history_dir, first)
    assert not is_cache_valid(history_dir, second, "revision-a")
    assert load_cache(second) is None
    save_cache({"result": "plain"}, history_dir, second)
    assert is_cache_valid(history_dir, second)
    assert not is_cache_valid(history_dir, second, "revision-a")
    assert is_cache_valid(history_dir, first, "revision-a")
    assert load_cache(second) == {"result": "plain"}


def test_cache_round_trip_and_raw_history_invalidation(history_dir: Path) -> None:
    """Only a changed, added or removed audio export invalidates saved output."""
    assert not is_cache_valid(history_dir)
    assert load_cache() is None
    save_cache({"result": "synthetic"}, history_dir)
    assert is_cache_valid(history_dir)
    assert load_cache() == {"result": "synthetic"}

    (history_dir / "unrelated.json").write_text("{}", encoding="utf-8")
    assert is_cache_valid(history_dir)

    audio = history_dir / "Streaming_History_Audio_2025.json"
    audio.write_text("[]", encoding="utf-8")
    assert not is_cache_valid(history_dir)
    save_cache({"result": "synthetic"}, history_dir)
    audio.write_text('[{"synthetic": true}]', encoding="utf-8")
    assert not is_cache_valid(history_dir)
    save_cache({"result": "synthetic"}, history_dir)
    audio.unlink()
    assert not is_cache_valid(history_dir)


def test_corrupt_cache_is_not_loaded(history_dir: Path) -> None:
    """A corrupt pickle is ignored instead of breaking startup."""
    save_cache({"result": "synthetic"}, history_dir)
    Path("data/cache/pipeline_cache.pkl").write_bytes(b"not a pickle")
    assert load_cache() is None


def test_legacy_cache_is_invalidated(history_dir: Path) -> None:
    """An unchanged export must not reuse a cache made under old counting rules."""
    save_cache({"result": "old"}, history_dir)
    Path("data/cache/pipeline_cache.pkl").write_text(compute_raw_data_hash(history_dir))
    assert not is_cache_valid(history_dir)
    for version in ("listening-rules-v2", "listening-rules-v3", "listening-rules-v4"):
        Path("data/cache/pipeline_cache.pkl").write_text(
            f"{version}:{compute_raw_data_hash(history_dir)}"
        )
        assert not is_cache_valid(history_dir)
        assert load_cache() is None

    Path("data/cache/pipeline_cache.pkl").write_text(
        json.dumps(
            {"schema_version": 2, "data_hash": compute_raw_data_hash(history_dir)}
        )
    )
    assert not is_cache_valid(history_dir)
    assert load_cache() is None


def test_previous_duration_rules_cache_is_invalidated(history_dir: Path) -> None:
    """Schema 3 cannot be reused even when the source files have not changed."""
    save_cache({"result": "old"}, history_dir)
    metadata_file = Path("data/cache/pipeline_cache.pkl")
    header, body = metadata_file.read_bytes().split(b"\n", 1)
    metadata = json.loads(header)
    metadata["schema_version"] = 3
    metadata_file.write_bytes(json.dumps(metadata).encode() + b"\n" + body)
    assert not is_cache_valid(history_dir)
    assert load_cache() is None


def test_previous_content_rules_cache_is_invalidated(history_dir: Path) -> None:
    """Caches made before non-music filtering are rebuilt even with unchanged files."""
    save_cache({"result": "old"}, history_dir)
    metadata_file = Path("data/cache/pipeline_cache.pkl")
    header, body = metadata_file.read_bytes().split(b"\n", 1)
    metadata = json.loads(header)
    metadata["schema_version"] = 4
    metadata_file.write_bytes(json.dumps(metadata).encode() + b"\n" + body)
    assert not is_cache_valid(history_dir)
    assert load_cache() is None


def test_overly_broad_content_filter_cache_is_invalidated(history_dir: Path) -> None:
    """Rebuild cached results which may have lost identifiable music."""
    save_cache({"result": "old"}, history_dir)
    metadata_file = Path("data/cache/pipeline_cache.pkl")
    header, body = metadata_file.read_bytes().split(b"\n", 1)
    metadata = json.loads(header)
    metadata["schema_version"] = 5
    metadata_file.write_bytes(json.dumps(metadata).encode() + b"\n" + body)
    assert not is_cache_valid(history_dir)
    assert load_cache() is None


def test_cache_retains_reviewable_overlong_records(history_dir: Path) -> None:
    """Excluded records survive a cache round trip without private IP fields."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records[0].update(ms_played=3600001, ip_addr="192.0.2.1")
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    save_cache(data, history_dir)
    assert is_cache_valid(history_dir)
    cached = load_cache()
    pd.testing.assert_frame_equal(cached["overlong_records"], data["overlong_records"])
    assert "ip_addr" not in cached["overlong_records"].columns


@pytest.mark.parametrize("fingerprint", [None, "revision-a"])
def test_load_rejects_fingerprint_without_source_identity(
    history_dir: Path, fingerprint: str | None
) -> None:
    save_cache({"result": "enriched"}, history_dir, enrichment_fingerprint="revision-a")
    with pytest.raises(ValueError, match="source"):
        load_cache(enrichment_fingerprint=fingerprint)


def test_load_checks_enrichment_on_replaced_generation(history_dir: Path) -> None:
    identity = compute_raw_data_hash(history_dir)
    save_cache({"result": "old"}, history_dir, enrichment_fingerprint="revision-a")
    assert is_cache_valid(history_dir, enrichment_fingerprint="revision-a")
    save_cache({"result": "new"}, history_dir, enrichment_fingerprint="revision-b")
    assert load_cache(source_hash=identity, enrichment_fingerprint="revision-a") is None
    assert load_cache(source_hash=identity, enrichment_fingerprint="revision-b") == {
        "result": "new"
    }


def test_valid_old_schema_header_is_rejected_before_unpickling(
    history_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_cache({"result": "old"}, history_dir)
    cache_file = Path("data/cache/pipeline_cache.pkl")
    header = {
        "schema_version": cache.CACHE_SCHEMA_VERSION - 1,
        "data_hash": compute_raw_data_hash(history_dir),
        "enrichment_fingerprint": None,
    }
    cache_file.write_bytes(
        json.dumps(header).encode() + b"\n" + pickle.dumps({"result": "old"})
    )

    def reject_unpickle(*args: object) -> None:
        pytest.fail("Outdated cache must not be unpickled")

    monkeypatch.setattr(cache.pickle, "load", reject_unpickle)
    assert not is_cache_valid(history_dir)
    assert load_cache(source_hash=header["data_hash"]) is None


def test_legacy_pickle_header_read_is_bounded(
    history_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_file = Path("data/cache/pipeline_cache.pkl")
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_bytes(b"\x80\x05" + b"x" * (1024 * 1024))
    read_sizes = []
    original_open = Path.open

    class ObservedFile:
        def __init__(self, handle: io.BufferedReader) -> None:
            self.handle = handle

        def __enter__(self) -> "ObservedFile":
            return self

        def __exit__(self, *args: object) -> None:
            self.handle.close()

        def readline(self, size: int = -1) -> bytes:
            read_sizes.append(size)
            return self.handle.readline(size)

    def observed_open(path: Path, *args: object, **kwargs: object) -> ObservedFile:
        return ObservedFile(original_open(path, *args, **kwargs))

    monkeypatch.setattr(Path, "open", observed_open)
    monkeypatch.setattr(
        cache,
        "open",
        lambda path, *args: observed_open(Path(path), *args),
        raising=False,
    )
    assert not is_cache_valid(history_dir)
    assert load_cache() is None
    assert len(read_sizes) == 2
    assert all(0 < size <= 8192 for size in read_sizes)


def test_oversized_metadata_does_not_replace_previous_cache(history_dir: Path) -> None:
    save_cache({"result": "previous"}, history_dir)
    with pytest.raises(ValueError, match="metadata is too large"):
        save_cache({"result": "new"}, history_dir, enrichment_fingerprint="x" * 8192)
    assert is_cache_valid(history_dir)
    assert load_cache() == {"result": "previous"}


def test_unterminated_header_is_rejected(history_dir: Path) -> None:
    cache_file = Path("data/cache/pipeline_cache.pkl")
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_bytes(
        json.dumps({"schema_version": cache.CACHE_SCHEMA_VERSION}).encode()
    )
    assert not is_cache_valid(history_dir)
    assert load_cache() is None
