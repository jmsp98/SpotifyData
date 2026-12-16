"""Synthetic listening history shared by the characterisation tests."""

import json
import socket
from pathlib import Path

import pytest

from src.pipeline.runner import RunPipeline


@pytest.fixture(autouse=True)
def block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent tests from connecting to external services."""

    def reject_connection(*args: object, **kwargs: object) -> None:
        raise RuntimeError("Network access is disabled during tests")

    monkeypatch.setattr(socket.socket, "connect", reject_connection)
    monkeypatch.setattr(socket.socket, "connect_ex", reject_connection)
    monkeypatch.setattr(socket, "create_connection", reject_connection)
    monkeypatch.setattr(socket, "getaddrinfo", reject_connection)


@pytest.fixture
def history_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Run relative data paths inside a temporary directory, never the real export."""
    monkeypatch.chdir(tmp_path)
    data_dir = tmp_path / "data" / "raw" / "SpotifyExtendedStreamingHistory"
    data_dir.mkdir(parents=True)
    records = [
        {
            "ts": "2023-12-31T23:30:00Z",
            "ms_played": 29999,
            "conn_country": "GB",
            "master_metadata_track_name": "Brief",
            "master_metadata_album_artist_name": "Artist A",
            "master_metadata_album_album_name": "Shared",
        },
        {
            "ts": "2024-01-01T00:15:00+01:00",
            "ms_played": 30000,
            "conn_country": "GB",
            "master_metadata_track_name": "Duet (feat. Guest)",
            "master_metadata_album_artist_name": "Artist A",
            "master_metadata_album_album_name": "Shared",
        },
        {
            "ts": "2024-01-01T01:00:00Z",
            "ms_played": 60000,
            "conn_country": "ZZ",
            "master_metadata_track_name": "Dance - Mixer Remix",
            "master_metadata_album_artist_name": "Artist B",
            "master_metadata_album_album_name": "Shared",
        },
        {
            "ts": "2024-07-01T23:30:00Z",
            "ms_played": 120000,
            "conn_country": "GB",
            "master_metadata_track_name": "Solo",
            "master_metadata_album_artist_name": "Mixer",
            "master_metadata_album_album_name": "Other",
        },
    ]
    (data_dir / "Streaming_History_Audio_2024.json").write_text(
        json.dumps(records), encoding="utf-8"
    )
    return data_dir


@pytest.fixture
def pipeline_data(history_dir: Path) -> dict:
    """Process only the synthetic export through the real pipeline."""
    pipeline = RunPipeline()
    pipeline.run()
    return pipeline.get_all_data()
