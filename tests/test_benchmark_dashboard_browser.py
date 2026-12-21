"""Focused tests for the synthetic browser benchmark."""

import json
import os
import socket
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import benchmark_dashboard_browser as benchmark


def test_worker_refuses_direct_invocation(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DASHBOARD_BENCHMARK_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="orchestrator"):
        benchmark._worker("cold", "desktop")


def test_existing_output_is_not_overwritten(tmp_path):
    output = tmp_path / "result.json"
    output.write_text("do not overwrite")
    with pytest.raises(FileExistsError):
        benchmark.main(["--sizes", "1000", "--repeats", "1", "--json-out", str(output)])
    assert output.read_text() == "do not overwrite"


def test_existing_symlink_is_not_overwritten(tmp_path):
    output = tmp_path / "result.json"
    output.symlink_to(tmp_path / "missing.json")
    with pytest.raises(FileExistsError):
        benchmark.main(["--sizes", "1000", "--repeats", "1", "--json-out", str(output)])
    assert output.is_symlink()
    assert not (tmp_path / "missing.json").exists()


def test_worker_failure_leaves_no_output(tmp_path, monkeypatch):
    output = tmp_path / "result.json"
    monkeypatch.setattr(benchmark.baseline, "_machine_info", lambda: {})
    monkeypatch.setattr(benchmark.baseline, "generate_history", lambda *a, **k: {})
    monkeypatch.setattr(
        benchmark.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(returncode=1, stderr="synthetic failure"),
    )
    with pytest.raises(RuntimeError, match="synthetic failure"):
        benchmark.main(["--sizes", "1000", "--repeats", "1", "--json-out", str(output)])
    assert not output.exists()
    assert list(tmp_path.iterdir()) == []


def test_output_created_during_campaign_is_not_overwritten(tmp_path, monkeypatch):
    output = tmp_path / "result.json"
    monkeypatch.setattr(benchmark.baseline, "_machine_info", lambda: {})
    monkeypatch.setattr(benchmark.baseline, "generate_history", lambda *a, **k: {})

    def worker(*args, **kwargs):
        output.write_text("concurrent owner")
        return SimpleNamespace(returncode=0, stdout=benchmark.MARKER + "{}\n")

    monkeypatch.setattr(benchmark.subprocess, "run", worker)
    with pytest.raises(FileExistsError):
        benchmark.main(["--sizes", "1000", "--repeats", "1", "--json-out", str(output)])
    assert output.read_text() == "concurrent owner"
    assert list(tmp_path.iterdir()) == [output]


def test_failed_campaign_does_not_remove_concurrent_output(tmp_path, monkeypatch):
    output = tmp_path / "result.json"
    monkeypatch.setattr(benchmark.baseline, "_machine_info", lambda: {})
    monkeypatch.setattr(benchmark.baseline, "generate_history", lambda *a, **k: {})

    def worker(*args, **kwargs):
        output.write_text("concurrent owner")
        return SimpleNamespace(returncode=1, stderr="synthetic failure")

    monkeypatch.setattr(benchmark.subprocess, "run", worker)
    with pytest.raises(RuntimeError, match="synthetic failure"):
        benchmark.main(["--sizes", "1000", "--repeats", "1", "--json-out", str(output)])
    assert output.read_text() == "concurrent owner"
    assert list(tmp_path.iterdir()) == [output]


def test_serialization_failure_cleans_partial_output(tmp_path):
    output = tmp_path / "result.json"
    with pytest.raises(TypeError):
        with benchmark._result_output(output) as handle:
            json.dump({"partial": object()}, handle)
    assert not output.exists()
    assert list(tmp_path.iterdir()) == []


def test_loopback_socket_restrictions(monkeypatch):
    calls = []
    monkeypatch.setattr(
        socket.socket,
        "connect",
        lambda sock, address: calls.append(("connect", address)),
    )
    monkeypatch.setattr(
        socket.socket,
        "connect_ex",
        lambda sock, address: calls.append(("connect_ex", address)) or 0,
    )
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, *a, **k: calls.append(("resolve", host)) or [],
    )
    benchmark._loopback_only()
    with socket.socket() as sock:
        sock.connect(("127.0.0.1", 1234))
        assert sock.connect_ex(("::1", 1234)) == 0
        sock.connect("/tmp/synthetic-socket")
        for method in (sock.connect, sock.connect_ex):
            for address in (
                ("example.invalid", 80),
                ("192.0.2.1", 80),
                ("2001:db8::1", 80),
            ):
                with pytest.raises(RuntimeError, match="Non-loopback"):
                    method(address)
    assert socket.getaddrinfo("localhost", 80) == []
    assert socket.getaddrinfo("127.0.0.1", 80) == []
    for host in ("example.invalid", "192.0.2.1", "2001:db8::1"):
        with pytest.raises(RuntimeError, match="Non-loopback"):
            socket.getaddrinfo(host, 80)
    assert calls == [
        ("connect", ("127.0.0.1", 1234)),
        ("connect_ex", ("::1", 1234)),
        ("connect", "/tmp/synthetic-socket"),
        ("resolve", "localhost"),
        ("resolve", "127.0.0.1"),
    ]


@pytest.mark.parametrize(
    "url,allowed",
    [
        ("http://127.0.0.1:1234/_dash-layout", True),
        ("http://127.0.0.1:1235/_dash-layout", False),
        ("http://localhost:1234/_dash-layout", False),
        ("https://127.0.0.1:1234/_dash-layout", False),
        ("https://example.invalid/bootstrap.css", False),
    ],
)
def test_browser_request_routing(url, allowed):
    calls = []
    blocked = []
    route = SimpleNamespace(
        request=SimpleNamespace(url=url),
        continue_=lambda: calls.append("continue"),
        abort=lambda: calls.append("abort"),
    )
    benchmark._route_request(route, 1234, blocked)
    assert calls == (["continue"] if allowed else ["abort"])
    assert blocked == ([] if allowed else [url])


def test_blocked_requests_must_be_exact_expected_stylesheets():
    import dash_bootstrap_components as dbc

    expected = [dbc.themes.DARKLY, dbc.icons.BOOTSTRAP]
    benchmark._check_blocked_requests(expected)
    for blocked in (
        [],
        expected[:1],
        expected[:1] * 2,
        expected + ["https://example.invalid/bootstrap.css"],
        expected + ["https://example.invalid/unexpected"],
    ):
        with pytest.raises(RuntimeError, match="blocked"):
            benchmark._check_blocked_requests(blocked)


@pytest.mark.skipif(
    os.environ.get("RUN_BROWSER_TESTS") != "1", reason="Browser tests are opt-in"
)
def test_synthetic_browser_campaign(tmp_path):
    """Exercise both cache states and viewports in independent subprocesses."""
    output = tmp_path / "results.json"
    subprocess.run(
        [
            sys.executable,
            str(benchmark.ROOT / "scripts/benchmark_dashboard_browser.py"),
            "--sizes",
            "1000",
            "--repeats",
            "1",
            "--json-out",
            str(output),
        ],
        cwd=tmp_path,
        check=True,
        timeout=180,
    )
    result = json.loads(output.read_text())
    runs = result["sizes"]["1000"]["runs"]
    assert [(run["viewport"], run["kind"]) for run in runs] == [
        ("desktop", "cold"),
        ("desktop", "warm"),
        ("mobile", "cold"),
        ("mobile", "warm"),
    ]
    for run in runs:
        assert run["sample"]["records_all"] + run["sample"]["overlong_records"] == 1000
        assert run["blocked_external_requests"] >= 2
        assert set(run["timings_s"]) == {
            "navigation_home",
            "library_first",
            "songs_first",
            "next_page",
            "previous_page",
            "search_no_match",
        }
        assert all(value > 0 for value in run["timings_s"].values())
