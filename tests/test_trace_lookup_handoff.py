"""Lightweight tests for the synthetic Lookup trace; no browser is started."""

import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

from scripts import trace_lookup_handoff as trace


def request(payload, method="POST", url="http://127.0.0.1:123/_dash-update-component"):
    return SimpleNamespace(method=method, url=url, post_data_json=payload)


def handoff_payload():
    identity = {
        "type": "library-lookup",
        "kind": "song",
        "artist": "Benchmark Artist One",
        "track": "Benchmark Track One 0",
    }
    output, properties = trace._handoff_signature()
    return {
        "output": output,
        "outputs": [
            {"id": component, "property": prop}
            for component, prop in properties.items()
        ],
        "changedPropIds": [json.dumps(identity, separators=(",", ":")) + ".n_clicks"],
    }


def test_classification_requires_exact_trigger_and_outputs():
    payload = handoff_payload()
    assert trace._classify_request(request(payload)) == "handoff"
    # Older clients may send unsuffixed properties while using the same key.
    for item in payload["outputs"]:
        item["property"] = item["property"].split("@", 1)[0]
    assert trace._classify_request(request(payload)) == "handoff"
    payload["outputs"].pop()
    assert trace._classify_request(request(payload)) == "other_dash"
    payload = handoff_payload()
    payload["outputs"][0]["property"] += "invalid"
    assert trace._classify_request(request(payload)) == "other_dash"
    payload = handoff_payload()
    payload["output"] += "invalid"
    assert trace._classify_request(request(payload)) == "other_dash"
    payload = handoff_payload()
    payload["outputs"][1] = payload["outputs"][0]
    assert trace._classify_request(request(payload)) == "other_dash"
    payload = handoff_payload()
    payload["changedPropIds"] = ['{"type":"library-lookup"}.n_clicks']
    assert trace._classify_request(request(payload)) == "other_dash"
    assert (
        trace._classify_request(
            request({"outputs": {"id": "lookup-content", "property": "children"}})
        )
        == "lookup_content"
    )
    assert trace._classify_request(request({"outputs": None})) == "unclassified_dash"
    assert trace._classify_request(request(payload, method="GET")) is None
    assert (
        trace._classify_request(
            request(payload, url="http://127.0.0.1:123/_dash-update-component/extra")
        )
        is None
    )


def test_lifecycle_tracks_exact_objects_and_never_retains_payload():
    times = iter([10, 11, 12, 13, 14, 15])
    capture = trace._Requests(clock=lambda: next(times))

    # Identity semantics mirror Playwright Request objects.
    class Request:
        method = "POST"
        url = "http://127.0.0.1:123/_dash-update-component"
        post_data_json = handoff_payload()

    first, second = Request(), Request()
    capture.request(first)
    capture.request(second)
    capture.response(SimpleNamespace(request=second, status=200))
    capture.finished(second)
    capture.failed(first)
    assert capture.events == [
        {"kind": "handoff", "request_s": 1, "failed_s": 5},
        {
            "kind": "handoff",
            "request_s": 2,
            "response_s": 3,
            "status": 200,
            "finished_s": 4,
        },
    ]
    assert capture.pending == {}
    assert "Benchmark" not in json.dumps(capture.events)


def test_signature_matches_registered_library_callback():
    from dash import Dash
    from src.dashboard.app import DashboardApp

    app = Dash(__name__)
    dashboard = DashboardApp.__new__(DashboardApp)
    dashboard._app = app
    dashboard._register_ranking_navigation("library-lookup")
    assert list(app.callback_map) == [trace._handoff_signature()[0]]


def test_hashed_handoff_request_lifecycle_and_privacy():
    class Request:
        method = "POST"
        url = "http://127.0.0.1:123/_dash-update-component"
        post_data_json = handoff_payload()

    req = Request()
    times = iter([1.0, 1.1, 1.2, 1.3])
    capture = trace._Requests(clock=lambda: next(times))
    capture.request(req)
    capture.response(SimpleNamespace(request=req, status=200))
    capture.finished(req)
    assert capture.events[0]["kind"] == "handoff"
    assert capture.events[0]["status"] == 200
    assert "finished_s" in capture.events[0]
    assert not capture.pending
    output = json.dumps(capture.events)
    assert "Benchmark" not in output and "127.0.0.1" not in output


def test_requires_opt_in_and_bounds():
    for args in ([], ["--run", "--timeout", "301"], ["--run", "--size", "999"]):
        with pytest.raises(SystemExit):
            trace.main(args)


def test_worker_guard_refuses_direct_call(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(trace.baseline.WORKER_TOKEN, raising=False)
    with pytest.raises(RuntimeError, match="orchestrator"):
        trace._child(1000, "desktop", "lookup")


def test_orchestrator_isolates_worker_and_does_not_publish_stderr(monkeypatch, capsys):
    def run(command, *, cwd, env, timeout):
        assert timeout == 3
        assert cwd != trace.ROOT
        assert (cwd / trace.baseline.WORKER_MARKER).read_text() == env[
            trace.baseline.WORKER_TOKEN
        ]
        assert env["HOME"] == env["XDG_CONFIG_HOME"] == env["TMPDIR"] == str(cwd)
        assert "--worker" in command
        return SimpleNamespace(returncode=1, stdout="", stderr="private DOM name")

    monkeypatch.setattr(trace.browser, "_run_process", run)
    assert trace.main(["--run", "--timeout", "3"]) == 1
    output = capsys.readouterr().out
    assert "private DOM name" not in output
    assert json.loads(output)["status"] == "failure"


def test_timeout_is_reported_without_payload(monkeypatch, capsys):
    def run(command, **kwargs):
        raise subprocess.TimeoutExpired(
            command, kwargs["timeout"], output="private DOM name"
        )

    monkeypatch.setattr(trace.browser, "_run_process", run)
    assert trace.main(["--run", "--timeout", "1"]) == 1
    output = capsys.readouterr().out
    assert "private DOM name" not in output
    assert json.loads(output)["status"] == "timeout"


def test_orchestrator_explicitly_controls_dom_probe(monkeypatch, capsys):
    observed = []

    def run(command, *, cwd, env, timeout):
        observed.append(env["LOOKUP_TRACE_DOM_PROBE"])
        return SimpleNamespace(
            returncode=0, stdout=trace.MARKER + '{"status":"success"}'
        )

    monkeypatch.setattr(trace.browser, "_run_process", run)
    monkeypatch.setenv("LOOKUP_TRACE_DOM_PROBE", "1")
    assert trace.main(["--run"]) == 0
    assert not json.loads(capsys.readouterr().out)["config"]["dom_probe"]
    assert trace.main(["--run", "--dom-probe"]) == 0
    assert json.loads(capsys.readouterr().out)["config"]["dom_probe"]
    assert observed == ["0", "1"]


def test_child_rejects_missing_handoff_and_keeps_fixture_separate(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(trace.baseline.WORKER_TOKEN, "token")
    (tmp_path / trace.baseline.WORKER_MARKER).write_text("token")

    def generate(root, size, profile):
        assert root != tmp_path
        assert profile == "browser"

    def worker(kind, viewport, scenario):
        assert kind == "cold"
        return {
            "status": "success",
            "error": None,
            "timings_s": {"dash_requests": []},
            "browser_errors": [],
            "network_error": None,
            "blocked_external_requests": 2,
            "sample": {},
            "browser_version": "test",
        }

    monkeypatch.setattr(trace.baseline, "generate_history", generate)
    monkeypatch.setattr(trace.browser, "_worker", worker)
    result = trace._child(1000, "desktop", "lookup")
    assert result["status"] == "failure"
    assert result["failure_categories"] == ["handoff_missing"]
    assert not result["handoff_request_complete"]
    assert list(tmp_path.iterdir()) == [tmp_path / trace.baseline.WORKER_MARKER]


@pytest.mark.parametrize(
    "events,expected_status,categories",
    [
        ([{"kind": "handoff", "status": 200, "finished_s": 1}], "success", []),
        (
            [{"kind": "handoff", "status": 200, "finished_s": 1}] * 2,
            "failure",
            ["handoff_multiple"],
        ),
        (
            [{"kind": "handoff", "failed_s": 1}],
            "failure",
            ["handoff_request_failed", "handoff_incomplete"],
        ),
        (
            [{"kind": "handoff", "status": 500, "finished_s": 1}],
            "failure",
            ["handoff_http_status"],
        ),
        ([{"kind": "handoff", "status": 200}], "failure", ["handoff_incomplete"]),
    ],
)
def test_child_classifies_handoff_outcome(
    tmp_path, monkeypatch, events, expected_status, categories
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(trace.baseline.WORKER_TOKEN, "token")
    (tmp_path / trace.baseline.WORKER_MARKER).write_text("token")
    monkeypatch.setattr(trace.baseline, "generate_history", lambda *a, **k: None)
    original_scenario = trace.browser._scenario

    def worker(*args):
        assert trace.browser._scenario is trace._scenario
        return {
            "status": "success",
            "error": None,
            "timings_s": {"dash_requests": events},
            "browser_errors": [],
            "network_error": None,
            "blocked_external_requests": 2,
            "sample": {},
            "browser_version": "test",
        }

    monkeypatch.setattr(trace.browser, "_worker", worker)
    result = trace._child(1000, "desktop", "lookup")
    assert result["status"] == expected_status
    assert result["failure_categories"] == categories
    assert result["handoff_request_complete"] == (expected_status == "success")
    assert trace.browser._scenario is original_scenario


def test_child_restores_scenario_and_directory_on_worker_error(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(trace.baseline.WORKER_TOKEN, "token")
    (tmp_path / trace.baseline.WORKER_MARKER).write_text("token")
    monkeypatch.setattr(trace.baseline, "generate_history", lambda *a, **k: None)
    original_scenario = trace.browser._scenario

    def worker(*args):
        assert trace.browser._scenario is trace._scenario
        raise RuntimeError("private payload")

    monkeypatch.setattr(trace.browser, "_worker", worker)
    with pytest.raises(RuntimeError):
        trace._child(1000, "desktop", "lookup")
    assert trace.browser._scenario is original_scenario
    assert trace.Path.cwd() == tmp_path
    assert list(tmp_path.iterdir()) == [tmp_path / trace.baseline.WORKER_MARKER]


def test_child_reports_coarse_failure_categories_without_details(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(trace.baseline.WORKER_TOKEN, "token")
    (tmp_path / trace.baseline.WORKER_MARKER).write_text("token")
    monkeypatch.setattr(trace.baseline, "generate_history", lambda *a, **k: None)
    monkeypatch.setattr(
        trace.browser,
        "_worker",
        lambda *args: {
            "status": "timeout",
            "error": "private scenario",
            "timings_s": {"dash_requests": []},
            "browser_errors": ["private DOM"],
            "network_error": "private URL",
            "blocked_external_requests": 3,
            "sample": {},
            "browser_version": "test",
        },
    )
    result = trace._child(1000, "desktop", "lookup")
    assert result["status"] == "timeout"
    assert result["failure_categories"] == [
        "scenario_timeout",
        "browser_error",
        "blocked_requests",
        "handoff_missing",
    ]
    assert "private" not in json.dumps(result)


def test_timeout_cleanup_failure_reports_both_without_private_details(
    monkeypatch, capsys, tmp_path
):
    real_tempdir = trace.tempfile.TemporaryDirectory

    class TempDir:
        def __init__(self, **kwargs):
            self.wrapped = real_tempdir(dir=tmp_path)
            self.name = self.wrapped.name

        def cleanup(self):
            self.wrapped.cleanup()
            raise OSError("private cleanup path")

    monkeypatch.setattr(trace.tempfile, "TemporaryDirectory", TempDir)

    def timeout(command, **kwargs):
        raise subprocess.TimeoutExpired(
            command, kwargs["timeout"], output="private DOM name"
        )

    monkeypatch.setattr(trace.browser, "_run_process", timeout)
    assert trace.main(["--run", "--timeout", "1"]) == 1
    output = capsys.readouterr().out
    result = json.loads(output)
    assert result["status"] == "failure"
    assert result["status_before_cleanup"] == "timeout"
    assert result["failure_categories"] == [
        "worker_timeout",
        "temporary_cleanup_failure",
    ]
    assert "private" not in output
    assert list(tmp_path.iterdir()) == []


def test_real_subprocess_timeout_removes_synthetic_tree(monkeypatch, capsys):
    run_process = trace.browser._run_process
    roots = []

    def run(command, *, cwd, env, timeout):
        roots.append(cwd)
        return run_process(
            [
                sys.executable,
                "-c",
                "import pathlib,time; pathlib.Path('synthetic').write_text('fixture'); time.sleep(30)",
            ],
            cwd=cwd,
            env=env,
            timeout=timeout,
        )

    monkeypatch.setattr(trace.browser, "_run_process", run)
    assert trace.main(["--run", "--timeout", "1"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "timeout"
    assert result["failure_categories"] == ["worker_timeout"]
    assert len(roots) == 1 and not roots[0].exists()


@pytest.mark.parametrize("stop_reason", ["cap", "deadline"])
def test_probe_retains_manual_snapshots_after_interval_stops(stop_reason):
    import playwright
    from pathlib import Path

    node = Path(playwright.__file__).parent / "driver" / "node"
    # Execute the actual probe JavaScript with a minimal synthetic DOM, no browser.
    script = """
const assert = require('assert');
let now = 0, tick, cancelled = false;
global.window = global;
global.performance = {now: () => now};
global.document = {querySelector: () => null};
global.scrollX = 0; global.scrollY = 0;
global.innerWidth = 1440; global.innerHeight = 900;
global.setInterval = cb => {tick = cb; return 7};
global.clearInterval = () => {cancelled = true};
const start = eval('(' + process.argv[1] + ')');
const stop = eval('(' + process.argv[2] + ')');
start();
if (process.argv[3] === 'cap') {
  for (let i = 0; i < 100; i++) { now += 1; tick(); }
  tick();
} else { now = 20000; tick(); }
assert(cancelled);
window.__lookupSyntheticProbe.sample('before_artist');
window.__lookupSyntheticProbe.sample('after_artist');
window.__lookupSyntheticProbe.sample('before_artist');
window.__lookupSyntheticProbe.sample('unexpected');
const result = stop();
assert.equal(result.interval_stop, process.argv[3]);
assert.equal(result.dropped.interval, 1);
assert.equal(result.dropped.manual, 2);
assert.equal(result.samples.filter(x => x.phase === 'interval').length,
             process.argv[3] === 'cap' ? 100 : 0);
for (const phase of ['before_click', 'before_artist', 'after_artist'])
  assert.equal(result.samples.filter(x => x.phase === phase).length, 1);
assert(result.samples.length <= 103);
assert(!JSON.stringify(result).includes('Benchmark'));
"""
    completed = subprocess.run(
        [str(node), "-e", script, trace.PROBE_START, trace.PROBE_STOP, stop_reason],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert completed.returncode == 0, completed.stderr


@pytest.mark.parametrize("probe", [False, True])
def test_scenario_measures_actions_and_captures_exact_request(monkeypatch, probe):
    import playwright.sync_api

    calls = []

    class Node:
        def __init__(self, path):
            self.path = path

        def get_by_role(self, role, **kwargs):
            return Node(self.path + "/" + role)

        def get_by_text(self, text, **kwargs):
            return Node(self.path + "/" + text)

        def locator(self, selector):
            return Node(self.path + "/" + selector)

        def click(self, **kwargs):
            calls.append(("click", kwargs))
            if (
                not kwargs
                and self.path.endswith("/button")
                and "#library-results" in self.path
            ):
                page.emit("request", req)
                page.emit("response", SimpleNamespace(request=req, status=200))
                page.emit("requestfinished", req)

        def check(self):
            pass

        def fill(self, value):
            pass

        def press(self, value):
            pass

    class Page(Node):
        def __init__(self):
            super().__init__("page")
            self.handlers = {}

        def get_by_label(self, label):
            return Node(label)

        def on(self, name, handler):
            self.handlers[name] = handler

        def remove_listener(self, name, handler):
            assert self.handlers.pop(name) == handler

        def emit(self, name, obj):
            self.handlers[name](obj)

        def evaluate(self, expression):
            calls.append(("frames", expression))
            if expression == trace.PROBE_STOP:
                return {"status": "ok", "samples": [{"artist_present": True}]}

    class Expect:
        def to_contain_text(self, value):
            calls.append(("text", value))

        def to_be_visible(self):
            calls.append(("visible",))

        def to_have_text(self, value):
            calls.append(("stat", value))

    class Request:
        method = "POST"
        url = "http://127.0.0.1:123/_dash-update-component"
        post_data_json = handoff_payload()

    page, req = Page(), Request()
    monkeypatch.setenv("LOOKUP_TRACE_DOM_PROBE", "1" if probe else "0")
    monkeypatch.setattr(playwright.sync_api, "expect", lambda node: Expect())
    timings = {}
    trace._scenario(page, "lookup", timings, {})
    expected = {
        "actionability_trial_s",
        "click_s",
        "heading_wait_s",
        "artist_wait_s",
        "stat_wait_s",
        "frames_s",
        "repeat_assertions_s",
        "repeat_heading_s",
        "repeat_artist_s",
        "repeat_stat_s",
        "click_to_verified_s",
        "dash_requests",
        "pending_requests",
    }
    if probe:
        expected.update({"dom_probe", "probe_before_artist_s", "probe_after_artist_s"})
        assert timings["dom_probe"] == {
            "status": "ok",
            "samples": [{"artist_present": True}],
        }
        assert any(call == ("frames", trace.PROBE_START) for call in calls)
        assert any(
            "sample('before_artist')" in call[1]
            for call in calls
            if call[0] == "frames"
        )
        assert any(
            "sample('after_artist')" in call[1] for call in calls if call[0] == "frames"
        )
    assert set(timings) == expected
    assert timings["dash_requests"][0]["kind"] == "handoff"
    assert timings["dash_requests"][0]["status"] == 200
    assert "finished_s" in timings["dash_requests"][0]
    assert timings["pending_requests"] == 0
    assert not page.handlers
    assert ("click", {"trial": True}) in calls
    assert calls.count(("stat", "2")) == 2
