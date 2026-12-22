"""Focused tests for the synthetic browser benchmark."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from scripts import benchmark_dashboard_browser as benchmark


@pytest.mark.parametrize("slow_stage", ["click", "assertions", "frames"])
def test_lookup_timing_includes_click_assertions_and_frames(monkeypatch, slow_stage):
    """Verify timer boundaries with simulated delays, not browser behaviour."""
    playwright = pytest.importorskip("playwright.sync_api")
    clock = [0.0]
    page = MagicMock()
    page.locator.return_value.get_by_role.return_value.click.side_effect = lambda: (
        clock.__setitem__(0, clock[0] + (5 if slow_stage == "click" else 0))
    )
    page.evaluate.side_effect = lambda *_: clock.__setitem__(
        0, clock[0] + (5 if slow_stage == "frames" else 0)
    )
    assertion = MagicMock()
    assertion.to_be_visible.side_effect = lambda: clock.__setitem__(
        0, clock[0] + (2.5 if slow_stage == "assertions" else 0)
    )
    monkeypatch.setattr(playwright, "expect", lambda *_: assertion)
    monkeypatch.setattr(
        benchmark, "time", SimpleNamespace(perf_counter=lambda: clock[0])
    )
    timings = {}

    benchmark._scenario(page, "lookup", timings, {})

    assert timings["lookup_handoff"] == 5
    assert assertion.to_be_visible.call_count == 2
    assert assertion.to_have_text.call_count == 2
    assertion.to_have_text.assert_called_with("2")
    assert page.evaluate.call_count == 1


def test_synthetic_lookup_callback_timing(tmp_path, monkeypatch):
    """Measure the actual profile callback, separately from browser handoff."""
    from dash import Dash, html

    from src.dashboard.tabs.lookup import LookupTab
    from src.pipeline.runner import RunPipeline

    monkeypatch.chdir(tmp_path)
    benchmark.baseline.generate_history(tmp_path, 1000, profile="browser")
    pipeline = RunPipeline(
        data_dir=tmp_path / benchmark.baseline.RAW_DIR,
        album_enricher=benchmark._SyntheticEnrichment(None).enrich,
    )
    pipeline.run()
    tab = LookupTab(pipeline.get_all_data())
    app = Dash(__name__)
    app.layout = html.Div()
    tab.register_callbacks(app)
    client = app.server.test_client()

    def stat_value(node, title):
        if isinstance(node, dict):
            children = node.get("props", {}).get("children")
            if isinstance(children, list) and len(children) >= 2:
                first, second = children[:2]
                if isinstance(first, dict) and isinstance(second, dict):
                    if first.get("props", {}).get("children") == title:
                        return second.get("props", {}).get("children")
            for value in node.values():
                result = stat_value(value, title)
                if result is not None:
                    return result
        elif isinstance(node, list):
            for item in node:
                result = stat_value(item, title)
                if result is not None:
                    return result
        return None

    samples = {}
    for period, start, end, expected in (
        ("all", None, None, "2"),
        ("custom", "2024-06-30", "2024-07-01", "1"),
    ):
        inputs = [
            {"id": component, "property": prop, "value": value}
            for component, prop, value in (
                ("lookup-type", "value", "song"),
                (
                    "lookup-search",
                    "value",
                    "Benchmark Artist One|||Benchmark Track One 0",
                ),
                ("lookup-compare", "value", None),
                ("genres-period", "value", period),
                ("genres-year", "value", None),
                ("genres-dates", "start_date", start),
                ("genres-dates", "end_date", end),
            )
        ]
        samples[period] = []
        for _ in range(3):
            before = time.perf_counter()
            response = client.post(
                "/_dash-update-component",
                json={
                    "output": "lookup-content.children",
                    "outputs": {"id": "lookup-content", "property": "children"},
                    "inputs": inputs,
                    "state": [],
                    "changedPropIds": ["lookup-search.value"],
                },
            )
            samples[period].append(time.perf_counter() - before)
            assert response.status_code == 200
            profile = response.get_json()["response"]["lookup-content"]["children"]
            text = json.dumps(profile)
            assert "Benchmark Track One 0" in text
            assert "Benchmark Artist One" in text
            assert stat_value(profile, "Total Plays") == expected
            assert text.count('"type": "Graph"') == 3
    print(f"\nSynthetic Lookup callback seconds (first/repeat/repeat): {samples}")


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


def test_worker_failures_are_published(tmp_path, monkeypatch):
    output = tmp_path / "result.json"
    monkeypatch.setattr(benchmark.baseline, "_machine_info", lambda: {})
    monkeypatch.setattr(benchmark.baseline, "generate_history", lambda *a, **k: {})
    monkeypatch.setattr(
        benchmark,
        "_run_process",
        lambda *a, **k: SimpleNamespace(returncode=1, stderr="synthetic failure"),
    )
    assert (
        benchmark.main(["--sizes", "1000", "--repeats", "1", "--json-out", str(output)])
        == 1
    )
    runs = json.loads(output.read_text())["sizes"]["1000"]["runs"]
    assert len(runs) == 2 * 2 * len(benchmark.SCENARIOS)
    assert all(
        run["status"] == "failure" and "synthetic failure" in run["error"]
        for run in runs
    )


def test_output_created_during_campaign_is_not_overwritten(tmp_path, monkeypatch):
    output = tmp_path / "result.json"
    monkeypatch.setattr(benchmark.baseline, "_machine_info", lambda: {})
    monkeypatch.setattr(benchmark.baseline, "generate_history", lambda *a, **k: {})

    def worker(*args, **kwargs):
        output.write_text("concurrent owner")
        return SimpleNamespace(returncode=0, stdout=benchmark.MARKER + "{}\n")

    monkeypatch.setattr(benchmark, "_run_process", worker)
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

    monkeypatch.setattr(benchmark, "_run_process", worker)
    with pytest.raises(FileExistsError):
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


def test_scenario_timeout_does_not_prevent_later_scenarios(tmp_path, monkeypatch):
    output = tmp_path / "result.json"
    monkeypatch.setattr(benchmark.baseline, "_machine_info", lambda: {})
    monkeypatch.setattr(benchmark.baseline, "generate_history", lambda *a, **k: {})
    monkeypatch.setattr(benchmark, "SCENARIOS", ("custom_lookup", "library"))

    def worker(command, **kwargs):
        if command[-1] == "custom_lookup":
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        return SimpleNamespace(
            returncode=0,
            stdout=benchmark.MARKER
            + json.dumps(
                {
                    "status": "success",
                    "timings_s": {
                        key: 0.1 for key in benchmark.SCENARIO_TIMINGS["library"]
                    },
                }
            ),
        )

    monkeypatch.setattr(benchmark, "_run_process", worker)
    assert (
        benchmark.main(["--sizes", "1000", "--repeats", "1", "--json-out", str(output)])
        == 1
    )
    runs = json.loads(output.read_text())["sizes"]["1000"]["runs"]
    assert len(runs) == 8
    assert all(
        run["status"] == "timeout" for run in runs if run["scenario"] == "custom_lookup"
    )
    assert all(
        run["status"] == "success" for run in runs if run["scenario"] == "library"
    )


def test_timeout_kills_worker_and_same_group_child(tmp_path):
    """A child ignoring TERM cannot outlive a timed-out worker."""
    child_pid = tmp_path / "child.pid"
    code = (
        "import subprocess,sys,time; "
        "subprocess.Popen([sys.executable,'-c',sys.argv[1],sys.argv[2]]); "
        "time.sleep(30)"
    )
    child_code = (
        "import os,signal,sys,time; "
        "signal.signal(signal.SIGTERM,signal.SIG_IGN); "
        "open(sys.argv[1],'w').write(str(os.getpid())); time.sleep(30)"
    )
    with pytest.raises(subprocess.TimeoutExpired):
        benchmark._run_process(
            [sys.executable, "-c", code, child_code, str(child_pid)],
            cwd=tmp_path,
            env=os.environ.copy(),
            timeout=1,
        )
    assert child_pid.exists()
    pid = int(child_pid.read_text())
    # A briefly orphaned zombie is dead but may not yet be reaped by the OS.
    result = subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True
    )
    assert result.returncode != 0 or result.stdout.strip().startswith("Z")


def test_scenario_and_browser_errors_are_both_preserved(monkeypatch):
    monkeypatch.setattr(
        benchmark,
        "_check_blocked_requests",
        lambda blocked: (_ for _ in ()).throw(RuntimeError("unexpected request")),
    )
    result = benchmark._scenario_diagnostics(
        "timeout", "selection timed out", ["console failed"], ["blocked"]
    )
    assert result["status"] == "timeout"
    assert result["error"] == "selection timed out"
    assert result["browser_errors"] == ["console failed"]
    assert "unexpected request" in result["network_error"]


def test_worker_count_limit_rejected_before_start(tmp_path):
    with pytest.raises(SystemExit):
        benchmark.main(
            [
                "--sizes",
                "1000",
                "--repeats",
                "11",
                "--json-out",
                str(tmp_path / "out.json"),
            ]
        )


@pytest.mark.parametrize(
    "option,value", [("--max-runtime", "14401"), ("--timeout", "901")]
)
def test_time_limits_rejected_before_start(tmp_path, option, value):
    with pytest.raises(SystemExit):
        benchmark.main(
            ["--sizes", "1000", option, value, "--json-out", str(tmp_path / "out.json")]
        )


def test_missing_success_timings_are_failures(tmp_path, monkeypatch):
    output = tmp_path / "out.json"
    monkeypatch.setattr(benchmark.baseline, "_machine_info", lambda: {})
    monkeypatch.setattr(benchmark.baseline, "generate_history", lambda *a, **k: {})
    monkeypatch.setattr(benchmark, "SCENARIOS", ("lookup",))
    monkeypatch.setattr(
        benchmark,
        "_run_process",
        lambda *a, **k: SimpleNamespace(
            returncode=0,
            stdout=benchmark.MARKER + '{"status":"success","timings_s":{}}',
        ),
    )
    assert (
        benchmark.main(["--sizes", "1000", "--repeats", "1", "--json-out", str(output)])
        == 1
    )
    runs = json.loads(output.read_text())["sizes"]["1000"]["runs"]
    assert all(
        run["status"] == "failure" and run["unavailable_timings"] == ["lookup_handoff"]
        for run in runs
    )


def test_deadline_marks_unstarted_scenarios_unavailable(tmp_path, monkeypatch):
    output = tmp_path / "out.json"
    monkeypatch.setattr(benchmark.baseline, "_machine_info", lambda: {})
    monkeypatch.setattr(benchmark.baseline, "generate_history", lambda *a, **k: {})
    monkeypatch.setattr(benchmark, "SCENARIOS", ("lookup",))
    values = iter([0, 0] + [2] * 4)
    monkeypatch.setattr(benchmark.time, "monotonic", lambda: next(values))
    monkeypatch.setattr(
        benchmark,
        "_run_process",
        lambda *a, **k: pytest.fail("deadline should prevent launch"),
    )
    assert (
        benchmark.main(
            [
                "--sizes",
                "1000",
                "--repeats",
                "1",
                "--max-runtime",
                "1",
                "--json-out",
                str(output),
            ]
        )
        == 1
    )
    runs = json.loads(output.read_text())["sizes"]["1000"]["runs"]
    assert len(runs) == 4
    assert all(run["status"] == "unavailable" for run in runs)


def test_output_under_data_is_rejected(tmp_path):
    with pytest.raises(SystemExit):
        benchmark.main(
            ["--sizes", "1000", "--json-out", str(tmp_path / "data" / "result.json")]
        )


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
        timeout=1800,
    )
    result = json.loads(output.read_text())
    runs = result["sizes"]["1000"]["runs"]
    assert len(runs) == 4 * len(benchmark.SCENARIOS)
    for run in runs:
        assert run["status"] == "success", run
        assert run["sample"]["records_all"] + run["sample"]["overlong_records"] == 1000
        assert run["blocked_external_requests"] >= 2
        assert all(value > 0 for value in run["timings_s"].values())
