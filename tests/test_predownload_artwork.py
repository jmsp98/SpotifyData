"""Synthetic, offline tests for the optional artwork launcher."""

import io
import os
import shutil
import subprocess
import urllib.error
import urllib.parse
from concurrent.futures import Future
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from scripts import predownload_artwork as command
from src.artwork import ArtworkService


def _data():
    today = datetime.now(timezone.utc)
    rows = []
    for index in range(11):
        rows.extend(
            [
                {
                    "artistName": f"Artist {index:02}",
                    "year": 2020,
                    "timestamp": "2020-06-01T00:00:00Z",
                    "msPlayed": 30000,
                }
            ]
            * (12 - index)
        )
    rows.append(
        {
            "artistName": "Recent Artist",
            "year": today.year,
            "timestamp": today.isoformat(),
            "msPlayed": 30000,
        }
    )
    rows.append(
        {
            "artistName": "Yearly Artist",
            "year": 2018,
            "timestamp": "2018-06-01T00:00:00Z",
            "msPlayed": 30000,
        }
    )
    return {"expanded_valid_plays": pd.DataFrame(rows)}


def _pipeline(monkeypatch, data):
    class Pipeline:
        source_hash = "synthetic"

        def __init__(self, data_dir):
            pass

        def run(self):
            pass

        def get_all_data(self):
            return data

    monkeypatch.setattr(command, "RunPipeline", Pipeline)
    monkeypatch.setattr(command, "compute_source_hash", lambda path: "synthetic")


@pytest.mark.parametrize("answer", ["", "no", "YES PLEASE"])
def test_decline_does_not_open_history_or_service(monkeypatch, capsys, answer):
    monkeypatch.setattr("builtins.input", lambda _: answer)
    monkeypatch.setattr(
        command, "ArtworkService", lambda: pytest.fail("service was opened")
    )
    monkeypatch.setattr(
        command, "RunPipeline", lambda **kw: pytest.fail("history read")
    )
    assert command.main() == 0
    output = capsys.readouterr().out
    assert "TheAudioDB" in output
    assert "IP address" in output
    assert "remembered" in output
    assert "no new requests are scheduled" in output
    assert "in-flight request cannot be recalled" in output
    assert "browser may remain visible until a later update" in output
    assert "all-time top 10" in output
    assert "yearly" not in output
    assert "last 12 months" not in output
    assert "Cancelled" in output


def test_rankings_include_only_all_time_top_ten():
    names = command.preset_artists(_data())
    assert set(names) == {f"Artist {i:02}" for i in range(10)}


def test_confirmation_reuses_cache_and_remembers_consent(tmp_path, monkeypatch, capsys):
    calls = []

    class Response:
        headers = {"Content-Type": "application/json"}

        def __init__(self):
            self.body = io.BytesIO(b'{"artists": null}')

        def read(self, size):
            return self.body.read(size)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    def open_url(self, request, timeout):
        calls.append(request.full_url)
        return Response()

    monkeypatch.setattr("builtins.input", lambda _: "yes")
    monkeypatch.setattr(command, "ArtworkService", lambda: ArtworkService(tmp_path))
    monkeypatch.setattr("urllib.request.OpenerDirector.open", open_url)
    monkeypatch.setattr("src.artwork.REQUEST_INTERVAL", 0)
    monkeypatch.setattr("src.artwork._RESTART_DELAY", 0)
    _pipeline(monkeypatch, _data())
    assert command.main() == 0
    assert len(calls) == 10
    decoded_calls = [urllib.parse.unquote_plus(url) for url in calls]
    for index in range(10):
        assert any(f"Artist {index:02}" in url for url in decoded_calls)
    assert all("Recent Artist" not in url for url in decoded_calls)
    assert all("Yearly Artist" not in url for url in decoded_calls)
    output = capsys.readouterr().out
    assert "10 of 10" in output
    assert "Artist 00" not in output
    assert command.main() == 0
    assert len(calls) == 10
    service = ArtworkService(tmp_path)
    try:
        assert service.consent
    finally:
        service.close()


def test_disable_revokes_without_reading_history(tmp_path, monkeypatch):
    service = ArtworkService(tmp_path)
    service.set_consent(True)
    service.close()
    monkeypatch.setattr("builtins.input", lambda _: "disable")
    monkeypatch.setattr(command, "ArtworkService", lambda: ArtworkService(tmp_path))
    monkeypatch.setattr(
        command, "RunPipeline", lambda **kw: pytest.fail("history read")
    )
    assert command.main() == 0
    service = ArtworkService(tmp_path)
    try:
        assert not service.consent
    finally:
        service.close()


def test_busy_cache_does_not_load_history(tmp_path, monkeypatch, capsys):
    service = ArtworkService(tmp_path)
    monkeypatch.setattr("builtins.input", lambda _: "yes")
    monkeypatch.setattr(command, "ArtworkService", lambda: ArtworkService(tmp_path))
    monkeypatch.setattr(
        command, "RunPipeline", lambda **kw: pytest.fail("history read")
    )
    try:
        assert command.main() == 1
        assert not service.consent
        assert "may still be enabled" in capsys.readouterr().out
    finally:
        service.close()


def test_interrupted_session_requires_explicit_recovery(tmp_path, monkeypatch, capsys):
    service = ArtworkService(tmp_path)
    service.close()
    (tmp_path / "consent-session").touch()
    monkeypatch.setattr("builtins.input", lambda _: "yes")
    monkeypatch.setattr(command, "ArtworkService", lambda: ArtworkService(tmp_path))
    monkeypatch.setattr(
        command, "RunPipeline", lambda **kw: pytest.fail("history read")
    )
    assert command.main() == 1
    assert "type disable" in capsys.readouterr().out


def test_changed_history_does_not_enable_consent_or_fetch(tmp_path, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: "yes")
    monkeypatch.setattr(command, "ArtworkService", lambda: ArtworkService(tmp_path))
    _pipeline(monkeypatch, _data())
    monkeypatch.setattr(command, "compute_source_hash", lambda path: "changed")
    monkeypatch.setattr(
        "urllib.request.OpenerDirector.open", lambda *a, **kw: pytest.fail("network")
    )
    assert command.main() == 1
    service = ArtworkService(tmp_path)
    try:
        assert not service.consent
    finally:
        service.close()


def test_offline_results_leave_launcher_usable(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda _: "yes")
    monkeypatch.setattr(command, "ArtworkService", lambda: ArtworkService(tmp_path))
    monkeypatch.setattr("src.artwork.REQUEST_INTERVAL", 0)

    def offline(*args, **kwargs):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", offline)
    _pipeline(monkeypatch, _data())
    assert command.main() == 0
    assert "unavailable for 10" in capsys.readouterr().out


def test_failed_consent_does_not_start_requests(monkeypatch, capsys):
    class Service:
        consent_recovery_required = False

        def set_consent(self, value):
            raise OSError("storage failed")

        def fetch_artist(self, artist):
            pytest.fail("request submitted")

        def close(self):
            pass

    monkeypatch.setattr("builtins.input", lambda _: "yes")
    monkeypatch.setattr(command, "ArtworkService", Service)
    _pipeline(monkeypatch, _data())
    assert command.main() == 1
    assert "may not have been saved" in capsys.readouterr().out


def test_failed_revocation_is_not_reported_as_success(monkeypatch, capsys):
    class Service:
        def set_consent(self, value):
            assert value is False
            raise OSError("storage failed")

        def close(self):
            pass

    monkeypatch.setattr("builtins.input", lambda _: "disable")
    monkeypatch.setattr(command, "ArtworkService", Service)
    assert command.main() == 1
    output = capsys.readouterr().out
    assert "may not have been saved" in output
    assert "permission is off and cached" not in output


def test_close_failure_is_reported(monkeypatch, capsys):
    class Service:
        def set_consent(self, value):
            pass

        def close(self):
            raise OSError("storage failed")

    monkeypatch.setattr("builtins.input", lambda _: "disable")
    monkeypatch.setattr(command, "ArtworkService", Service)
    assert command.main() == 1
    assert "Could not close artwork storage safely" in capsys.readouterr().out


def test_cache_failure_stops_remaining_items(monkeypatch):
    class Service:
        consent_recovery_required = False
        cache_failed = False

        def set_consent(self, value):
            pass

        def fetch_artist(self, artist):
            assert not self.cache_failed
            self.cache_failed = True
            result = Future()
            result.set_result(None)
            return result

        def close(self):
            pass

    monkeypatch.setattr("builtins.input", lambda _: "yes")
    monkeypatch.setattr(command, "ArtworkService", Service)
    _pipeline(monkeypatch, _data())
    assert command.main() == 1


def test_launcher_is_executable_and_preserves_status(tmp_path):
    root = Path(__file__).resolve().parents[1]
    original = root / "predownload-artwork.command"
    assert os.access(original, os.X_OK)
    launcher = tmp_path / original.name
    shutil.copy2(original, launcher)
    python = tmp_path / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("#!/bin/bash\nexit 3\n")
    python.chmod(0o755)
    result = subprocess.run(
        ["bash", str(launcher)], input="x", text=True, capture_output=True, timeout=10
    )
    assert result.returncode == 3
