"""Synthetic-only tests for the dashboard baseline benchmark."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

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
