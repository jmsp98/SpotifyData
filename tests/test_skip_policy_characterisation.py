"""Characterise existing duration classifications using synthetic history only."""

import json
from pathlib import Path

import pandas as pd

from src.dashboard.cache import compute_raw_data_hash, load_cache, save_cache
from src.pipeline.period import select_period
from src.pipeline.runner import RunPipeline


def test_duration_skips_are_independent_of_reported_flag(history_dir: Path) -> None:
    """A short completed track remains a skip; flags do not change the boundary."""
    template = {
        "ts": "2024-01-01T12:00:00Z",
        "conn_country": "ZZ",
        "master_metadata_album_artist_name": "Artist",
        "master_metadata_album_album_name": "Album",
    }
    records = [
        {
            **template,
            "master_metadata_track_name": "Zero",
            "ms_played": 0,
            "skipped": False,
        },
        {
            **template,
            "master_metadata_track_name": "Short completed track",
            "ms_played": 29999,
            "reason_end": "trackdone",
            "skipped": False,
        },
        {
            **template,
            "master_metadata_track_name": "Boundary",
            "ms_played": 30000,
            "skipped": True,
        },
        {**template, "master_metadata_track_name": "Missing flag", "ms_played": 30001},
        {
            **template,
            "master_metadata_track_name": "Null flag",
            "ms_played": 15000,
            "skipped": None,
        },
        {
            **template,
            "master_metadata_track_name": "Unknown duration",
            "ms_played": None,
            "skipped": True,
        },
        {
            **template,
            "master_metadata_track_name": "Overlong",
            "ms_played": 3600001,
            "skipped": True,
        },
    ]
    path = history_dir / "Streaming_History_Audio_2024.json"
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    data = pipeline.get_all_data()

    assert set(data["skips"]["trackName"]) == {
        "Zero",
        "Short completed track",
        "Null flag",
    }
    assert set(data["valid_plays"]["trackName"]) == {"Boundary", "Missing flag"}
    assert len(data["records"]) == 5
    assert data["play_summary"].iloc[0]["unknown_durations"] == 1
    assert data["overlong_records"]["trackName"].tolist() == ["Overlong"]
    assert "skipped" not in data["records"]
    assert "skipped" not in data["skips"]
    flags = data["valid_plays"].set_index("trackName")["skipped"]
    assert flags["Boundary"] is True
    assert pd.isna(flags["Missing flag"])

    cache_dir = history_dir.parent / "test-cache"
    save_cache(
        data, history_dir, cache_dir, source_hash=compute_raw_data_hash(history_dir)
    )
    cached = load_cache(cache_dir)
    assert cached is not None
    selected = select_period(cached, "year", year=2024)
    assert set(selected["skips"]["trackName"]) == {
        "Zero",
        "Short completed track",
        "Null flag",
    }
    assert set(selected["valid_plays"]["trackName"]) == {"Boundary", "Missing flag"}
    assert "skipped" not in selected["records"]
