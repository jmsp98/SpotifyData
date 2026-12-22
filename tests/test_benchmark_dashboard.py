"""Synthetic-only tests for the dashboard baseline benchmark."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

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


def test_catalogue_profile_has_shared_titles_and_consistent_albums(
    tmp_path: Path,
) -> None:
    """The wider catalogue remains deterministic and preserves album identities."""
    first = benchmark.generate_history(tmp_path / "a", 1000, profile="catalogue")
    second = benchmark.generate_history(tmp_path / "b", 1000, profile="catalogue")
    assert first == second
    assert first["profile"] == "catalogue"
    files = sorted((tmp_path / "a" / benchmark.RAW_DIR).glob("*.json"))
    assert all(
        path.read_bytes()
        == (tmp_path / "b" / benchmark.RAW_DIR / path.name).read_bytes()
        for path in files
    )
    rows = [row for path in files for row in json.loads(path.read_text())]
    artists = {row["master_metadata_album_artist_name"] for row in rows}
    assert len(artists) > 20
    assert len({row["master_metadata_album_album_name"] for row in rows}) == 2
    albums_by_track = {}
    for row in rows:
        key = (
            row["master_metadata_album_artist_name"],
            row["master_metadata_track_name"],
        )
        albums_by_track.setdefault(key, set()).add(
            row["master_metadata_album_album_name"]
        )
    assert all(len(albums) == 1 for albums in albums_by_track.values())
    with pytest.raises(ValueError, match="Unknown dataset profile"):
        benchmark.generate_history(tmp_path / "invalid", 10, profile="invalid")


def test_browser_profile_qualifying_album_controls(tmp_path: Path) -> None:
    import pandas as pd
    from src.dashboard.components import rank_top_albums

    benchmark.generate_history(tmp_path / "a", 1000, profile="browser")
    benchmark.generate_history(tmp_path / "b", 1000, profile="browser")
    files = sorted((tmp_path / "a" / benchmark.RAW_DIR).glob("*.json"))
    assert all(
        path.read_bytes()
        == (tmp_path / "b" / benchmark.RAW_DIR / path.name).read_bytes()
        for path in files
    )
    rows = [row for path in files for row in json.loads(path.read_text())]
    assert len(rows) == 1000
    valid = pd.DataFrame(
        [
            {
                "albumName": row["master_metadata_album_album_name"],
                "artistName": row["master_metadata_album_artist_name"],
                "trackName": row["master_metadata_track_name"],
                "year": int(row["ts"][:4]),
            }
            for row in rows
            if 30000 <= row["ms_played"] <= 3600000
        ]
    )
    albums = (
        valid.groupby(["albumName", "artistName"])
        .agg(unique_tracks=("trackName", "nunique"), play_count=("trackName", "size"))
        .reset_index()
    )
    ranked = rank_top_albums(pd.DataFrame(), albums, valid, n=1000)
    assert set(zip(ranked["albumName"], ranked["artistName"])) == {
        ("Benchmark Shared Album", "Benchmark Artist One"),
        ("Benchmark Shared Album", "Benchmark Artist Two"),
    }
    with pytest.raises(ValueError, match="1000"):
        benchmark.generate_history(tmp_path / "small", 999, profile="browser")


def test_library_scenarios_cover_all_kinds_and_validate_page_states() -> None:
    """Each kind exercises search, orders, period and a forward/backward page."""

    class Client:
        def __init__(self) -> None:
            self.calls = []

        def post(self, *fragments, **kwargs):
            self.calls.append((fragments, kwargs))
            return 0.1, 100

    client = Client()
    results, errors = benchmark._interactions(
        client, [], "Artist 0", {"artists": 8, "songs": 8, "albums": 8}, 7
    )
    assert errors == {}
    for kind in ("artists", "songs", "albums"):
        for label in (
            "first",
            "repeat",
            "search",
            "empty-search",
            "order-time",
            "order-name",
            "custom-period",
            "next-page",
            "previous-page",
        ):
            assert f"library:{kind}:{label}" in results
        calls = [
            kwargs
            for fragments, kwargs in client.calls
            if fragments == ("library-results.children",)
            and kwargs["values"][("library-kind", "value")] == kind
        ]
        next_call = next(call for call in calls if call["changed_id"] == "library-next")
        previous = next(
            call for call in calls if call["changed_id"] == "library-previous"
        )
        assert next_call["expected_page"] == 1
        assert next_call["expected_status"] == "Showing 8-"
        assert next_call["values"][("library-previous", "n_clicks")] == 0
        assert next_call["values"][("library-page", "data")] == 0
        assert previous["values"][("library-page", "data")] == 1
        assert previous["values"][("library-next", "n_clicks")] == 1
        assert previous["values"][("library-previous", "n_clicks")] == 1
        assert previous["expected_page"] == 0
        assert calls.index(previous) == calls.index(next_call) + 1


def test_library_page_scenarios_are_skipped_when_no_second_page() -> None:
    """A clamped first page is not misreported as a successful next page."""

    class Client:
        def post(self, *args, **kwargs):
            return 0.1, 100

    results, errors = benchmark._interactions(
        Client(), [], "Artist 0", {"artists": 7, "songs": 8, "albums": 0}, 7
    )
    assert not errors
    assert "library:artists:next-page" not in results
    assert "library:albums:next-page" not in results
    assert "library:songs:next-page" in results


def test_failed_next_page_does_not_report_previous_page() -> None:
    """The previous request depends on a successfully validated next page."""

    class Client:
        def post(self, *args, **kwargs):
            if kwargs.get("changed_id") == "library-next":
                raise RuntimeError("next failed")
            return 0.1, 100

    results, errors = benchmark._interactions(
        Client(), [], "Artist 0", {"artists": 8, "songs": 8, "albums": 8}, 7
    )
    assert "library:songs:next-page" in errors
    assert "library:songs:previous-page" not in results


@pytest.mark.parametrize("status", [None, 42, ["Showing 1-20"], {"text": "Showing"}])
def test_callback_client_rejects_non_string_status(status) -> None:
    """Unexpected component values are failures, never substring matches."""

    class Response:
        status_code = 200
        data = b"response"

        def __init__(self, value):
            self.value = value

        def get_json(self):
            return self.value

    class ServerClient:
        def get(self, path):
            return Response(
                [{"output": "library-results.children", "inputs": [], "state": []}]
            )

        def post(self, path, json):
            return Response({"response": {"library-status": {"children": status}}})

    dashboard = SimpleNamespace(
        _app=SimpleNamespace(server=SimpleNamespace(test_client=ServerClient))
    )
    with pytest.raises(RuntimeError, match="unexpected status"):
        benchmark._CallbackClient(dashboard).post(
            "library-results.children", values={}, expected_status="Showing"
        )


def test_callback_client_rejects_wrong_library_page_or_status() -> None:
    """HTTP 200 alone does not establish that pagination did useful work."""

    class Response:
        status_code = 200
        data = b"response"

        def __init__(self, value):
            self.value = value

        def get_json(self):
            return self.value

    class ServerClient:
        def get(self, path):
            return Response(
                [{"output": "library-results.children", "inputs": [], "state": []}]
            )

        def post(self, path, json):
            return Response(
                {
                    "response": {
                        "library-page": {"data": 0},
                        "library-status": {"children": "Showing 1-20"},
                    }
                }
            )

    dashboard = SimpleNamespace(
        _app=SimpleNamespace(server=SimpleNamespace(test_client=ServerClient))
    )
    client = benchmark._CallbackClient(dashboard)
    assert client.post(
        "library-results.children",
        values={},
        expected_page=0,
        expected_status="Showing 1-",
    )[1] == len(b"response")
    with pytest.raises(RuntimeError, match="unexpected page"):
        client.post("library-results.children", values={}, expected_page=1)
    with pytest.raises(RuntimeError, match="unexpected status"):
        client.post(
            "library-results.children", values={}, expected_status="No matching"
        )


def test_library_requests_against_real_dash_callback() -> None:
    """Drive actual library callbacks in memory without starting workers."""
    import pandas as pd
    from dash import Dash, html

    from src.dashboard.tabs.library import PAGE_SIZE, LibraryTab

    records = pd.DataFrame(
        [
            {
                "artistName": f"Artist {i:02}",
                "trackName": f"Track {i:02}",
                "albumName": "Shared Album",
                "msPlayed": 60000,
                "timestamp": pd.Timestamp("2022-01-01", tz="UTC"),
            }
            for i in range(PAGE_SIZE + 5)
        ]
    )
    app = Dash(__name__)
    app.layout = html.Div()
    LibraryTab({"records": records, "expanded_records": records}).register_callbacks(
        app
    )
    client = benchmark._CallbackClient(SimpleNamespace(_app=app))
    values = {
        ("library-kind", "value"): "albums",
        ("library-search", "value"): "",
        ("library-order", "value"): "name",
        ("library-previous", "n_clicks"): 0,
        ("library-next", "n_clicks"): 1,
        ("library-page", "data"): 0,
        ("genres-period", "value"): "all",
        ("active-tab", "data"): "library",
    }
    client.post(
        "library-results.children",
        values=values,
        changed_id="library-next",
        expected_page=1,
        expected_status=f"Showing {PAGE_SIZE + 1:,}-",
    )
    client.post(
        "library-results.children",
        values={
            **values,
            ("library-page", "data"): 1,
            ("library-previous", "n_clicks"): 1,
        },
        changed_id="library-previous",
        expected_page=0,
        expected_status="Showing 1-",
    )
    client.post(
        "library-results.children",
        values={**values, ("library-search", "value"): "no-synthetic-match-xyz"},
        changed_id="library-search",
        expected_page=0,
        expected_status="No matching observed items",
    )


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
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Workers use a synthetic cwd and reject a deliberately corrupted cache."""
    fake_repo = tmp_path / "repository"
    fake_repo.mkdir()
    fake_raw = fake_repo / benchmark.RAW_DIR / "Streaming_History_Audio_canary.json"
    fake_raw.parent.mkdir(parents=True)
    fake_raw.write_text("not a synthetic benchmark export", encoding="utf-8")
    monkeypatch.chdir(fake_repo)

    # sitecustomize runs before worker imports, including in fresh subprocesses.
    audit_dir = tmp_path / "audit"
    audit_dir.mkdir()
    (audit_dir / "sitecustomize.py").write_text(
        "import os, socket, sys\n"
        "blocked = tuple(os.path.abspath(p) for p in os.environ['BENCHMARK_BLOCKED_PATHS'].split(os.pathsep))\n"
        "def audit(event, args):\n"
        "    if event not in ('open', 'os.listdir', 'os.scandir'): return\n"
        "    path = args[0]\n"
        "    if not isinstance(path, (str, bytes, os.PathLike)): return\n"
        "    path = os.path.abspath(os.fsdecode(path))\n"
        "    if any(os.path.commonpath((path, root)) == root for root in blocked):\n"
        "        with open(os.environ['BENCHMARK_AUDIT_LOG'], 'a') as log: log.write('blocked\\n')\n"
        "        raise PermissionError('benchmark data access blocked')\n"
        "sys.addaudithook(audit)\n"
        "def no_network(*args, **kwargs): raise RuntimeError('network disabled')\n"
        "socket.socket.connect = socket.socket.connect_ex = no_network\n"
        "socket.create_connection = socket.getaddrinfo = no_network\n"
        "if '--worker' in sys.argv:\n"
        "    with open(os.environ['BENCHMARK_CWD_LOG'], 'a') as log: log.write(os.getcwd() + '\\n')\n",
        encoding="utf-8",
    )
    (audit_dir / "guard_preflight.py").write_text(
        "import os, sys\n"
        "def check():\n"
        "    try:\n"
        "        with open(os.environ['BENCHMARK_SYNTHETIC_PROBE'], 'rb'):\n"
        "            pass\n"
        "    except PermissionError as error:\n"
        "        if str(error) != 'benchmark data access blocked': raise\n"
        "    else:\n"
        "        raise RuntimeError('synthetic audit preflight failed')\n"
        "    roots = sys.modules['sitecustomize'].blocked\n"
        "    expected = os.path.abspath(os.environ['BENCHMARK_EXPECTED_REPO_DATA'])\n"
        "    if expected not in roots:\n"
        "        raise RuntimeError('repository data root missing from audit configuration')\n",
        encoding="utf-8",
    )
    monkeypatch.setenv(
        "BENCHMARK_BLOCKED_PATHS",
        os.pathsep.join((str(fake_repo / "data"), str(benchmark.REPO_ROOT / "data"))),
    )
    monkeypatch.setenv(
        "BENCHMARK_EXPECTED_REPO_DATA", str(benchmark.REPO_ROOT / "data")
    )
    audit_log = tmp_path / "blocked-access.log"
    monkeypatch.setenv("BENCHMARK_AUDIT_LOG", str(audit_log))
    cwd_log = tmp_path / "worker-cwd.log"
    monkeypatch.setenv("BENCHMARK_CWD_LOG", str(cwd_log))
    monkeypatch.setenv("BENCHMARK_SYNTHETIC_PROBE", str(fake_raw))
    for variable in ("HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
        monkeypatch.setenv(variable, str(tmp_path))
    monkeypatch.setenv(
        "PYTHONPATH",
        os.pathsep.join((str(audit_dir), str(benchmark.REPO_ROOT))),
    )
    probe = subprocess.run(
        [sys.executable, "-c", "from guard_preflight import check; check()"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert probe.returncode == 0
    assert audit_log.read_text(encoding="utf-8") == "blocked\n"
    audit_log.unlink()
    missing_root = subprocess.run(
        [sys.executable, "-c", "from guard_preflight import check; check()"],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "BENCHMARK_BLOCKED_PATHS": str(fake_repo / "data")},
    )
    assert missing_root.returncode != 0
    assert (
        "repository data root missing from audit configuration" in missing_root.stderr
    )
    assert audit_log.read_text(encoding="utf-8") == "blocked\n"
    audit_log.unlink()
    shadow = tmp_path / "shadow"
    shadow.mkdir()
    (shadow / "sitecustomize.py").write_text("# no audit hook\n", encoding="utf-8")
    sentinel = tmp_path / "benchmark-started"
    command = (
        "from guard_preflight import check; check(); "
        "from pathlib import Path; import sys; Path(sys.argv[1]).touch()"
    )
    for options, env in (
        (["-S"], os.environ.copy()),
        (
            [],
            {
                **os.environ,
                "PYTHONPATH": os.pathsep.join(
                    (str(shadow), str(audit_dir), str(benchmark.REPO_ROOT))
                ),
            },
        ),
    ):
        disabled = subprocess.run(
            [sys.executable, *options, "-c", command, str(sentinel)],
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        assert disabled.returncode != 0
        assert "synthetic audit preflight failed" in disabled.stderr
        assert not sentinel.exists()
        assert not audit_log.exists()

    work_dir = tmp_path / "work"
    work_dir.mkdir()
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            "from guard_preflight import check\n"
            "check()\n"
            "import json, subprocess, sys\n"
            "from pathlib import Path\n"
            "from scripts import benchmark_dashboard as b\n"
            "work = Path(sys.argv[1])\n"
            "original_run = subprocess.run\n"
            "def guarded_run(command, *args, **kwargs):\n"
            "    if '--worker' in command:\n"
            "        entry = 'from guard_preflight import check; check(); import runpy, sys; sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name=\"__main__\")'\n"
            "        command = [sys.executable, '-c', entry, *command[1:]]\n"
            "    return original_run(command, *args, **kwargs)\n"
            "subprocess.run = guarded_run\n"
            "run_worker = b._run_worker\n"
            "def checked_worker(kind, root, timeout):\n"
            "    assert root == work / 'records-300'\n"
            "    cache = root / b.CACHE_DIR / b.CACHE_FILE\n"
            "    if kind == 'cold':\n"
            "        cache.parent.mkdir(parents=True)\n"
            "        cache.write_bytes(b'synthetic cache canary')\n"
            "    if kind == 'warm':\n"
            "        saved = cache.read_bytes()\n"
            "        cache.write_bytes(b'corrupted synthetic cache')\n"
            "        try:\n"
            "            run_worker(kind, root, timeout)\n"
            "        except RuntimeError as error:\n"
            "            assert 'Warm run found no valid cache' in str(error)\n"
            "        else:\n"
            "            raise AssertionError('warm worker accepted corrupted cache')\n"
            "        finally:\n"
            "            cache.write_bytes(saved)\n"
            "    result = run_worker(kind, root, timeout)\n"
            "    if kind == 'cold':\n"
            "        assert cache.read_bytes() != b'synthetic cache canary'\n"
            "    if kind == 'warm':\n"
            "        assert cache.read_bytes() == saved\n"
            "    return result\n"
            "b._run_worker = checked_worker\n"
            "print(json.dumps(b.run_benchmark((300,), 1, 300, work)))\n",
            str(work_dir),
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=300,
    )
    results = json.loads(completed.stdout)
    # The orchestrator and all four worker processes ran the synthetic preflight.
    assert audit_log.read_text(encoding="utf-8") == "blocked\n" * 5
    assert cwd_log.read_text(encoding="utf-8").splitlines() == [
        *[str((work_dir / "records-300").resolve())] * 4,
    ]

    entry = results["sizes"]["300"]
    assert entry["cold"][0]["cache_hit"] is False
    assert entry["warm"][0]["cache_hit"] is True
    sample = entry["cold"][0]["sample"]
    # Overlong plays are kept out of analytical records, so the two reconcile.
    assert sample["records_all"] + sample["overlong_records"] == 300
    assert entry["interactions"][0]["errors"] == {}
    interactions = entry["interactions"][0]["interactions"]
    assert interactions["tab:overview:first"]["response_bytes"] > 499
    # Library and Skips add 96 bytes to the 693-byte visibility baseline.
    # Preserve the original 56-byte headroom; do not allow tab layouts here.
    assert interactions["tab:overview:revisit"]["response_bytes"] <= 789 + 56
    assert "lookup:artist:custom:first" in interactions
    assert "library:songs:custom-period" in interactions
    assert fake_raw.read_text(encoding="utf-8") == "not a synthetic benchmark export"


def test_worker_rejects_direct_invocation_without_orchestrator(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A worker cannot accidentally process the caller's current directory."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DASHBOARD_BENCHMARK_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="orchestrator"):
        benchmark.main(["--worker", "cold"])
