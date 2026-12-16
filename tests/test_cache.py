"""Characterise cache behaviour using only temporary files."""

import json
from pathlib import Path

from src.dashboard.cache import (
    compute_raw_data_hash,
    is_cache_valid,
    load_cache,
    save_cache,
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
    Path("data/cache/data_hash.txt").write_text(compute_raw_data_hash(history_dir))
    assert not is_cache_valid(history_dir)
    for version in ("listening-rules-v2", "listening-rules-v3", "listening-rules-v4"):
        Path("data/cache/data_hash.txt").write_text(
            f"{version}:{compute_raw_data_hash(history_dir)}"
        )
        assert not is_cache_valid(history_dir)
        assert load_cache() is None

    Path("data/cache/data_hash.txt").write_text(
        json.dumps(
            {"schema_version": 2, "data_hash": compute_raw_data_hash(history_dir)}
        )
    )
    assert not is_cache_valid(history_dir)
    assert load_cache() is None
