"""Protect local dashboard access and cached listening history.

Uses synthetic history and temporary files only. The dashboard server is
never started; the binding is observed by replacing the Dash ``run`` call.
"""

import importlib.util
import json
import os
import pickle
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import dash
import pandas as pd
import pytest

from src.dashboard.app import DashboardApp
from src.dashboard.cache import (
    CACHE_FILE,
    CACHE_SCHEMA_VERSION,
    HASH_FILE,
    compute_raw_data_hash,
    is_cache_valid,
    load_cache,
    save_cache as _save_cache,
)
from src.pipeline.runner import RunPipeline
from src.pipeline.discogs_enrichment import DiscogsEnrichment

IP_FIELD = "ipAddress"


def save_cache(data: dict, data_dir: Path) -> None:
    _save_cache(data, data_dir, source_hash=compute_raw_data_hash(data_dir))


def _write_history_with_ip(history_dir: Path) -> None:
    """Replace the synthetic export with one that carries IP addresses."""
    records = [
        {
            "ts": "2024-03-01T12:00:00Z",
            "ms_played": 45000,
            "conn_country": "GB",
            "ip_addr": "203.0.113.7",
            "master_metadata_track_name": "Synthetic Track",
            "master_metadata_album_artist_name": "Synthetic Artist",
            "master_metadata_album_album_name": "Synthetic Album",
        }
    ]
    (history_dir / "Streaming_History_Audio_2024.json").write_text(
        json.dumps(records), encoding="utf-8"
    )


def _frames_with_ip_field(data: dict) -> list[str]:
    """Return the names of entries whose DataFrame exposes an IP column."""
    return [
        name
        for name, value in data.items()
        if isinstance(value, pd.DataFrame) and IP_FIELD in value.columns
    ]


def test_new_pipeline_output_has_no_ip_fields(history_dir: Path) -> None:
    """Processed results drop IP addresses even when the export contains them."""
    _write_history_with_ip(history_dir)
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()

    assert _frames_with_ip_field(data) == []
    assert "203.0.113.7" not in str(data["valid_plays"].to_dict())


def test_saved_cache_strips_ip_fields_and_round_trips(history_dir: Path) -> None:
    """Even if an IP column is handed to the cache, it is not written to disk."""
    _write_history_with_ip(history_dir)
    frame = pd.DataFrame({"trackName": ["Synthetic Track"], IP_FIELD: ["x"]})
    save_cache({"valid_plays": frame, "label": "kept"}, history_dir)

    assert is_cache_valid(history_dir)
    loaded = load_cache()
    assert loaded is not None
    assert IP_FIELD not in loaded["valid_plays"].columns
    assert loaded["label"] == "kept"
    assert b"ipAddress" not in Path(CACHE_FILE).read_bytes()


def test_legacy_cache_with_ip_fields_is_invalidated(history_dir: Path) -> None:
    """A cache written by the previous version is never trusted or loaded."""
    legacy = pd.DataFrame({"trackName": ["Old"], IP_FIELD: ["198.51.100.4"]})
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(CACHE_FILE, "wb") as handle:
        pickle.dump({"valid_plays": legacy}, handle)
    # Previous versions stored only the bare raw-data hash.
    HASH_FILE.write_text(compute_raw_data_hash(history_dir), encoding="utf-8")

    assert not is_cache_valid(history_dir)
    save_cache({"result": "rebuilt"}, history_dir)
    assert is_cache_valid(history_dir)
    assert load_cache() == {"result": "rebuilt"}


def test_cache_with_unexpected_ip_fields_is_rejected(history_dir: Path) -> None:
    """Metadata alone is not enough; stored frames containing IP data are refused."""
    save_cache({"result": "synthetic"}, history_dir)
    legacy = pd.DataFrame({IP_FIELD: ["192.0.2.9"]})
    header = CACHE_FILE.read_bytes().split(b"\n", 1)[0]
    with open(CACHE_FILE, "wb") as handle:
        handle.write(header + b"\n")
        pickle.dump({"valid_plays": legacy}, handle)

    assert load_cache() is None


def test_load_cache_refuses_legacy_pickle_without_metadata(history_dir: Path) -> None:
    """Calling load_cache directly never unpickles a legacy file with IP data."""
    legacy = pd.DataFrame({"trackName": ["Old"], IP_FIELD: ["198.51.100.4"]})
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(CACHE_FILE, "wb") as handle:
        pickle.dump({"valid_plays": legacy}, handle)

    assert load_cache() is None


def test_load_cache_refuses_metadata_from_older_schema(history_dir: Path) -> None:
    """A clean-looking cache with an outdated schema version is not returned."""
    save_cache({"result": "synthetic"}, history_dir)
    header, body = CACHE_FILE.read_bytes().split(b"\n", 1)
    metadata = json.loads(header)
    metadata["schema_version"] = CACHE_SCHEMA_VERSION - 1
    CACHE_FILE.write_bytes(json.dumps(metadata).encode() + b"\n" + body)

    assert load_cache() is None


def _load_run_dashboard() -> ModuleType:
    """Import scripts/run_dashboard.py by path, since scripts is not a package."""
    path = Path(__file__).resolve().parent.parent / "scripts" / "run_dashboard.py"
    spec = importlib.util.spec_from_file_location("run_dashboard", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_launcher_rebuilds_over_legacy_cache_with_ip(history_dir: Path) -> None:
    """The launcher path ignores an old IP-bearing cache and persists a clean one."""
    _write_history_with_ip(history_dir)
    export = history_dir / "Streaming_History_Audio_2024.json"
    raw_before = export.read_bytes()
    legacy = pd.DataFrame({"trackName": ["Old"], IP_FIELD: ["198.51.100.4"]})
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(CACHE_FILE, "wb") as handle:
        pickle.dump({"valid_plays": legacy}, handle)
    HASH_FILE.write_text(compute_raw_data_hash(history_dir), encoding="utf-8")

    run_dashboard = _load_run_dashboard()
    data = run_dashboard._load_or_run_pipeline(reprocess=False)

    assert _frames_with_ip_field(data) == []
    assert data["valid_plays"]["trackName"].tolist() == ["Synthetic Track"]
    assert is_cache_valid(
        history_dir,
        enrichment_fingerprint=DiscogsEnrichment(
            compute_raw_data_hash(history_dir)
        ).fingerprint,
    )
    persisted = load_cache()
    assert persisted is not None
    assert _frames_with_ip_field(persisted) == []
    assert b"ipAddress" not in CACHE_FILE.read_bytes()
    assert b"203.0.113.7" not in CACHE_FILE.read_bytes()
    assert export.read_bytes() == raw_before


def test_launcher_main_binds_loopback_and_skips_browser(
    history_dir: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """main() runs end to end offline, binding loopback and opening no browser."""
    _write_history_with_ip(history_dir)
    run_dashboard = _load_run_dashboard()
    from flask import Flask

    monkeypatch.setattr(
        run_dashboard, "ArtworkService", lambda: pytest.fail("Classic must be lazy")
    )
    calls: list[dict] = []
    opened: list[int] = []

    def observe_default(app, **kwargs):
        calls.append(kwargs)
        response = app.test_client().get("/", base_url="http://127.0.0.1:8052")
        assert b"Classic dashboard" in response.data
        assert b"/ui/history.js" in response.data
        client = app.test_client()
        assert (
            client.get(
                "/classic/", base_url="http://untrusted.invalid:8052"
            ).status_code
            == 403
        )
        assert (
            client.get(
                "/classic/_dash-layout",
                base_url="http://127.0.0.1:8052",
                headers={"Sec-Fetch-Site": "cross-site"},
            ).status_code
            == 403
        )

    monkeypatch.setattr(Flask, "run", observe_default)
    monkeypatch.setattr(run_dashboard, "_open_browser", opened.append)
    monkeypatch.setattr(
        run_dashboard.webbrowser, "open", lambda *a, **k: opened.append(-1)
    )
    monkeypatch.setattr(
        sys, "argv", ["run_dashboard.py", "--port", "8052", "--no-browser"]
    )

    run_dashboard.main()

    assert calls == [{"host": "127.0.0.1", "port": 8052, "debug": False}]
    assert opened == []
    assert is_cache_valid(
        history_dir,
        enrichment_fingerprint=DiscogsEnrichment(
            compute_raw_data_hash(history_dir)
        ).fingerprint,
    )


def test_launcher_closes_artwork_when_dashboard_initialisation_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from src.artwork import ArtworkService

    run_dashboard = _load_run_dashboard()
    directory = tmp_path / "artwork"
    monkeypatch.setattr(
        run_dashboard, "ArtworkService", lambda: ArtworkService(directory)
    )
    monkeypatch.setattr(run_dashboard, "_load_or_run_pipeline", lambda **kwargs: {})
    monkeypatch.setattr(
        sys, "argv", ["run_dashboard.py", "--classic", "--port", "8050", "--no-browser"]
    )

    def fail(*args, **kwargs):
        raise RuntimeError("dashboard construction failed")

    monkeypatch.setattr(run_dashboard, "DashboardApp", fail)
    with pytest.raises(RuntimeError, match="dashboard construction failed"):
        run_dashboard.main()
    assert not (directory / "consent-session").exists()
    reopened = ArtworkService(directory)
    assert not reopened.consent_recovery_required
    reopened.close()


def test_launch_command_is_executable_and_syntactically_valid() -> None:
    """The double-click launcher keeps its executable bit and parses as bash."""
    root = Path(__file__).resolve().parent.parent
    for name in ("launch.command", "setup.command"):
        script = root / name
        assert os.access(script, os.X_OK), name
        result = subprocess.run(
            ["bash", "-n", str(script)], capture_output=True, text=True, check=False
        )
        assert result.returncode == 0, result.stderr


def test_raw_export_is_not_modified_by_cache_handling(history_dir: Path) -> None:
    """Invalidation and rebuilding read the export but never rewrite it."""
    _write_history_with_ip(history_dir)
    export = history_dir / "Streaming_History_Audio_2024.json"
    before = export.read_bytes()

    save_cache({"result": "synthetic"}, history_dir)
    is_cache_valid(history_dir)
    RunPipeline().run()

    assert export.read_bytes() == before


def test_dashboard_binds_to_loopback_by_default(
    pipeline_data: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without an explicit host the server listens only on the local machine."""
    calls: list[dict] = []
    dashboard = DashboardApp(pipeline_data)
    monkeypatch.setattr(dashboard._app, "run", lambda **kwargs: calls.append(kwargs))

    dashboard.run(port=8051)

    assert calls == [{"host": "127.0.0.1", "port": 8051, "debug": False}]


def test_dashboard_host_can_be_overridden_explicitly(
    pipeline_data: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Callers can still choose a wider interface deliberately."""
    calls: list[dict] = []
    dashboard = DashboardApp(pipeline_data)
    monkeypatch.setattr(dashboard._app, "run", lambda **kwargs: calls.append(kwargs))

    dashboard.run(port=8051, host="192.0.2.4")

    assert calls[0]["host"] == "192.0.2.4"


def test_debug_mode_does_not_start_a_second_artwork_process(
    pipeline_data: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []
    dashboard = DashboardApp(pipeline_data)
    monkeypatch.setattr(dashboard._app, "run", lambda **kwargs: calls.append(kwargs))
    dashboard.run(debug=True)
    assert calls[0]["use_reloader"] is False


@pytest.mark.parametrize("port", ["0", "-1", "65536", "abc", "1.5"])
def test_launcher_rejects_invalid_explicit_port_before_work(
    monkeypatch: pytest.MonkeyPatch, port: str
) -> None:
    """Invalid --port values fail in argparse before the pipeline or timer run."""
    run_dashboard = _load_run_dashboard()

    def must_not_run(**kwargs):
        pytest.fail("pipeline must not run for an invalid port")

    monkeypatch.setattr(run_dashboard, "_load_or_run_pipeline", must_not_run)
    monkeypatch.setattr(run_dashboard, "_find_open_port", must_not_run)
    monkeypatch.setattr(run_dashboard, "Timer", must_not_run)
    monkeypatch.setattr(sys, "argv", ["run_dashboard.py", "--port", port])

    with pytest.raises(SystemExit) as excinfo:
        run_dashboard.main()
    assert excinfo.value.code == 2


@pytest.mark.parametrize("port", [1, 8050, 65535])
def test_launcher_accepts_boundary_explicit_ports(port: int) -> None:
    run_dashboard = _load_run_dashboard()
    args = run_dashboard._port_number(str(port))
    assert args == port


def test_launcher_omitted_port_still_auto_detects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_dashboard = _load_run_dashboard()
    monkeypatch.setattr(sys, "argv", ["run_dashboard.py", "--classic", "--no-browser"])
    assert run_dashboard.parse_args().port is None
    monkeypatch.setattr(run_dashboard, "_find_open_port", lambda: 8077)
    monkeypatch.setattr(run_dashboard, "_load_or_run_pipeline", lambda **kwargs: {})
    monkeypatch.setattr(run_dashboard, "ArtworkService", lambda: None)
    monkeypatch.setattr(run_dashboard, "DashboardApp", lambda *a, **k: _StubApp())
    run_dashboard.main()
    assert _StubApp.calls == [{"port": 8077, "debug": False}]


class _StubApp:
    calls: list[dict] = []

    def __init__(self) -> None:
        pass

    def run(self, **kwargs) -> None:
        _StubApp.calls.append(kwargs)
