#!/usr/bin/env python3
"""Opt-in, synthetic-only phase trace of one Library-to-Lookup handoff."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts import benchmark_dashboard as baseline
from scripts import benchmark_dashboard_browser as browser

MARKER = "LOOKUP_TRACE_RESULT "
MAX_TIMEOUT = 300

# Browser-side sampling retains only fixed booleans and numbers from the fixture.
PROBE_START = r"""() => {
  const started = performance.now();
  const samples = [];
  const manualPhases = new Set(['before_click', 'before_artist', 'after_artist']);
  const recordedManual = new Set();
  const dropped = {interval: 0, manual: 0};
  let intervalCount = 0;
  let intervalStop = null;
  let last = started;
  const sample = phase => {
    const now = performance.now();
    if (phase === 'interval' && (intervalCount >= 100 || now - started >= 20000)) {
      dropped.interval++;
      intervalStop ||= intervalCount >= 100 ? 'cap' : 'deadline';
      clearInterval(timer);
      return;
    }
    if (phase !== 'interval' && (!manualPhases.has(phase) || recordedManual.has(phase))) {
      dropped.manual++;
      return;
    }
    const profile = document.querySelector('#lookup-content');
    const heading = profile && [...profile.querySelectorAll('h3')].find(
      e => e.textContent === 'Benchmark Track One 0');
    const artist = profile && [...profile.querySelectorAll('p')].find(
      e => e.textContent === 'Benchmark Artist One');
    const visible = el => {
      if (!el) return false;
      for (let node = el; node; node = node.parentElement) {
        const style = getComputedStyle(node);
        if (style.display === 'none' || style.visibility === 'hidden' ||
            style.visibility === 'collapse') return false;
      }
      const rect = el.getBoundingClientRect();
      return rect.width > 0 && rect.height > 0;
    };
    const rect = artist && artist.getBoundingClientRect();
    let activeAnimations = profile ? profile.getAnimations({subtree: true}).filter(
      a => a.playState === 'running').length : 0;
    for (let node = profile && profile.parentElement; node; node = node.parentElement)
      activeAnimations += node.getAnimations().filter(a => a.playState === 'running').length;
    const entry = {
      phase, t_ms: now - started, gap_ms: now - last,
      heading_present: !!heading, heading_visible: visible(heading),
      artist_present: !!artist, artist_visible: visible(artist),
      artist_in_viewport: !!rect && rect.width > 0 && rect.height > 0 && rect.bottom > 0 && rect.right > 0 &&
        rect.top < innerHeight && rect.left < innerWidth,
      scroll_x: scrollX, scroll_y: scrollY,
      active_animations: activeAnimations
    };
    if (profile && (phase === 'before_artist' || phase === 'after_artist')) {
      const readStarted = performance.now();
      entry.text_matches = profile.textContent.includes('Benchmark Artist One');
      entry.text_read_ms = performance.now() - readStarted;
      entry.descendant_count = profile.querySelectorAll('*').length;
    }
    samples.push(entry);
    if (phase === 'interval') intervalCount++;
    else recordedManual.add(phase);
    last = now;
  };
  const timer = setInterval(() => sample('interval'), 200);
  window.__lookupSyntheticProbe = {started, samples, timer, sample, dropped,
    intervalStop: () => intervalStop};
  sample('before_click');
}"""

PROBE_STOP = r"""() => {
  const probe = window.__lookupSyntheticProbe;
  if (!probe) return {status: 'unavailable'};
  clearInterval(probe.timer);
  delete window.__lookupSyntheticProbe;
  const profile = document.querySelector('#lookup-content');
  let text_read_ms = null, text_matches = false, descendant_count = null;
  if (profile) {
    const started = performance.now();
    text_matches = profile.textContent.includes('Benchmark Artist One');
    text_read_ms = performance.now() - started;
    descendant_count = profile.querySelectorAll('*').length;
  }
  return {status: 'ok', samples: probe.samples, dropped: probe.dropped,
          interval_stop: probe.intervalStop(), text_read_ms, text_matches,
          descendant_count, elapsed_ms: performance.now() - probe.started};
}"""


@contextmanager
def _workdir(cleanup: dict):
    """Clean the synthetic tree without suppressing a timeout result."""
    directory = tempfile.TemporaryDirectory(prefix="lookup-trace-", dir="/tmp")
    try:
        yield Path(directory.name)
    finally:
        try:
            directory.cleanup()
        except OSError:
            cleanup["failed"] = True


@lru_cache(maxsize=1)
def _handoff_signature() -> tuple[str, dict[str, str]]:
    """Recreate the registered Library callback's duplicate-output key."""
    from dash import ALL, Input, Output
    from dash._utils import create_callback_id

    outputs = [
        Output("active-tab", "data", allow_duplicate=True),
        Output("tab-panel-lookup", "children", allow_duplicate=True),
        Output("rendered-tabs", "data", allow_duplicate=True),
        Output("ranking-focus-request", "data", allow_duplicate=True),
    ]
    pattern = {"type": "library-lookup", "kind": ALL, "artist": ALL, "track": ALL}
    key = create_callback_id(outputs, [Input(pattern, "n_clicks")])
    properties = dict(item.rsplit(".", 1) for item in key[2:-2].split("..."))
    return key, properties


def _classify_request(request: object) -> str | None:
    """Classify exact Dash callback requests without retaining their payloads."""
    if (
        request.method != "POST"
        or urlsplit(request.url).path != "/_dash-update-component"
    ):
        return None
    try:
        payload = request.post_data_json
        outputs = payload.get("outputs")
        if isinstance(outputs, dict):
            outputs = [outputs]
        if not isinstance(outputs, list):
            return "unclassified_dash"
        output_pairs = [(item["id"], item["property"]) for item in outputs]
        changed = payload.get("changedPropIds", [])
        triggered = []
        for prop in changed:
            component, separator, attribute = prop.rpartition(".")
            if separator and attribute == "n_clicks" and component.startswith("{"):
                triggered.append(json.loads(component))
        key, expected = _handoff_signature()
        if (
            payload.get("output") == key
            and len(output_pairs) == len(expected)
            and len({component for component, _ in output_pairs}) == len(expected)
            and all(
                component in expected
                and prop in (expected[component], expected[component].split("@", 1)[0])
                for component, prop in output_pairs
            )
            and any(
                item
                == {
                    "type": "library-lookup",
                    "kind": "song",
                    "artist": "Benchmark Artist One",
                    "track": "Benchmark Track One 0",
                }
                for item in triggered
            )
        ):
            return "handoff"
        if output_pairs == [("lookup-content", "children")]:
            return "lookup_content"
        return "other_dash"
    except (AttributeError, TypeError, ValueError, KeyError):
        return "unclassified_dash"


class _Requests:
    """Capture host-observed request lifecycle timestamps, not payloads or URLs."""

    def __init__(self, clock=time.perf_counter):
        self.clock = clock
        self.start = clock()
        self.events = []
        self.pending = {}

    def request(self, request):
        kind = _classify_request(request)
        if kind is not None:
            event = {"kind": kind, "request_s": self.clock() - self.start}
            self.events.append(event)
            self.pending[request] = event

    def response(self, response):
        event = self.pending.get(response.request)
        if event is not None:
            event["response_s"] = self.clock() - self.start
            event["status"] = response.status

    def finished(self, request):
        event = self.pending.pop(request, None)
        if event is not None:
            event["finished_s"] = self.clock() - self.start

    def failed(self, request):
        event = self.pending.pop(request, None)
        if event is not None:
            event["failed_s"] = self.clock() - self.start


def _scenario(page, name: str, timings: dict, data: dict) -> None:
    """Run the benchmark's synthetic handoff with separately timed waits."""
    from playwright.sync_api import expect

    page.get_by_role("navigation", name="Main navigation").get_by_role(
        "button", name="Library", exact=True
    ).click()
    expect(page.locator("#library-status")).to_contain_text("observed artists")
    if name == "custom_lookup":
        page.locator("#genres-period").click()
        page.locator("#shared-period-control").get_by_text(
            "Custom dates", exact=True
        ).click()
        start = page.locator("#genres-date-control input").nth(0)
        end = page.locator("#genres-date-control input").nth(1)
        start.fill("30 June 2024")
        start.press("Tab")
        end.fill("1 July 2024")
        end.press("Tab")
        expect(start).to_have_value("30 June 2024")
        expect(end).to_have_value("1 July 2024")
        expect(page.locator("#library-status")).to_contain_text(
            "UTC 2024-06-30 to 2024-07-01"
        )
    page.get_by_role("radio", name="Songs").check()
    search = page.get_by_label("Search library")
    search.fill("Benchmark Track One 0")
    search.press("Enter")
    expect(page.locator("#library-status")).to_contain_text("Showing 1-1 of 1")
    button = page.locator("#library-results").get_by_role(
        "button", name="View Benchmark Track One 0 by Benchmark Artist One in Lookup"
    )
    profile = page.locator("#lookup-content")
    heading = profile.get_by_role("heading", name="Benchmark Track One 0")
    plays = profile.get_by_text("Total Plays").locator("..").locator("h3")

    def measure(label, action):
        started = time.perf_counter()
        try:
            action()
        finally:
            timings[label] = time.perf_counter() - started

    measure("actionability_trial_s", lambda: button.click(trial=True))
    probe = os.environ.get("LOOKUP_TRACE_DOM_PROBE") == "1"
    if probe:
        page.evaluate(PROBE_START)
    capture = _Requests()
    listeners = {
        "request": capture.request,
        "response": capture.response,
        "requestfinished": capture.finished,
        "requestfailed": capture.failed,
    }
    for event, handler in listeners.items():
        page.on(event, handler)
    try:
        measure("click_s", button.click)
        measure("heading_wait_s", lambda: expect(heading).to_be_visible())
        if probe:
            measure(
                "probe_before_artist_s",
                lambda: page.evaluate(
                    "() => window.__lookupSyntheticProbe.sample('before_artist')"
                ),
            )
        measure(
            "artist_wait_s",
            lambda: expect(profile).to_contain_text("Benchmark Artist One"),
        )
        if probe:
            measure(
                "probe_after_artist_s",
                lambda: page.evaluate(
                    "() => window.__lookupSyntheticProbe.sample('after_artist')"
                ),
            )
        measure(
            "stat_wait_s",
            lambda: expect(plays).to_have_text("1" if name == "custom_lookup" else "2"),
        )
        measure(
            "frames_s",
            lambda: page.evaluate(
                "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
            ),
        )

        repeated_start = time.perf_counter()
        try:
            measure("repeat_heading_s", lambda: expect(heading).to_be_visible())
            measure(
                "repeat_artist_s",
                lambda: expect(profile).to_contain_text("Benchmark Artist One"),
            )
            measure(
                "repeat_stat_s",
                lambda: expect(plays).to_have_text(
                    "1" if name == "custom_lookup" else "2"
                ),
            )
        finally:
            timings["repeat_assertions_s"] = time.perf_counter() - repeated_start
        timings["click_to_verified_s"] = time.perf_counter() - capture.start
    finally:
        if probe:
            try:
                timings["dom_probe"] = page.evaluate(PROBE_STOP)
            except Exception:
                timings["dom_probe"] = {"status": "unavailable"}
        for event, handler in listeners.items():
            page.remove_listener(event, handler)
        timings["dash_requests"] = capture.events
        timings["pending_requests"] = len(capture.pending)


def _child(size: int, viewport: str, scenario: str) -> dict:
    """Generate only a temporary fixture and run the existing guarded worker."""
    token = os.environ.get(baseline.WORKER_TOKEN)
    marker = Path(baseline.WORKER_MARKER)
    if not token or not marker.is_file() or marker.read_text() != token:
        raise RuntimeError("Trace worker must be started by the orchestrator")
    original = Path.cwd()
    original_scenario = browser._scenario
    with tempfile.TemporaryDirectory(prefix="fixture-", dir=original) as temporary:
        root = Path(temporary)
        (root / baseline.WORKER_MARKER).write_text(token, encoding="utf-8")
        try:
            os.chdir(root)
            baseline.generate_history(root, size, profile="browser")
            browser._scenario = _scenario
            result = browser._worker("cold", viewport, scenario)
        finally:
            browser._scenario = original_scenario
            os.chdir(original)
    events = result["timings_s"].get("dash_requests", [])
    handoffs = [event for event in events if event["kind"] == "handoff"]
    failures = []
    if result["error"]:
        failures.append(
            "scenario_timeout" if result["status"] == "timeout" else "scenario_failure"
        )
    if result["browser_errors"]:
        failures.append("browser_error")
    if result["network_error"] is not None:
        failures.append("blocked_requests")
    if not handoffs:
        failures.append("handoff_missing")
    elif len(handoffs) > 1:
        failures.append("handoff_multiple")
    else:
        handoff = handoffs[0]
        if "failed_s" in handoff:
            failures.append("handoff_request_failed")
        if "status" in handoff and handoff["status"] != 200:
            failures.append("handoff_http_status")
        if handoff.get("status") is None or "finished_s" not in handoff:
            failures.append("handoff_incomplete")
    status = result["status"]
    if status == "success" and failures:
        status = "failure"
    return {
        "status": status,
        "failure_categories": failures,
        "handoff_request_complete": len(handoffs) == 1
        and handoffs[0].get("status") == 200
        and "finished_s" in handoffs[0]
        and "failed_s" not in handoffs[0],
        "timings": result["timings_s"],
        "browser_error_count": len(result["browser_errors"]),
        "network_error": result["network_error"] is not None,
        "blocked_external_requests": result["blocked_external_requests"],
        "sample": result["sample"],
        "browser_version": result["browser_version"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run", action="store_true", help="Explicitly start the synthetic trace"
    )
    parser.add_argument("--size", type=int, default=1000)
    parser.add_argument("--viewport", choices=browser.VIEWPORTS, default="desktop")
    parser.add_argument(
        "--scenario", choices=("lookup", "custom_lookup"), default="lookup"
    )
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument(
        "--dom-probe",
        action="store_true",
        help="Sample synthetic DOM state during handoff",
    )
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if (
        not 1000 <= args.size <= baseline.MAX_RECORDS
        or not 1 <= args.timeout <= MAX_TIMEOUT
    ):
        parser.error(
            f"size must be 1000..{baseline.MAX_RECORDS} and timeout 1..{MAX_TIMEOUT} seconds"
        )
    if args.worker:
        try:
            print(
                MARKER + json.dumps(_child(args.size, args.viewport, args.scenario)),
                flush=True,
            )
        except Exception:
            print(
                MARKER
                + json.dumps(
                    {"status": "failure", "failure_categories": ["worker_failure"]}
                ),
                flush=True,
            )
        return 0
    if not args.run:
        parser.error("--run is required to start a trace")
    cleanup = {"failed": False}
    with _workdir(cleanup) as root:
        token = secrets.token_hex(32)
        (root / baseline.WORKER_MARKER).write_text(token, encoding="utf-8")
        browser_path = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
        if not browser_path:
            browser_path = str(
                Path.home()
                / (
                    "Library/Caches/ms-playwright"
                    if sys.platform == "darwin"
                    else ".cache/ms-playwright"
                )
            )
        elif browser_path != "0":
            browser_path = str(Path(browser_path).absolute())
        env = {
            **os.environ,
            baseline.WORKER_TOKEN: token,
            "BROWSER_BENCHMARK_START": str(time.monotonic()),
            "PLAYWRIGHT_BROWSERS_PATH": browser_path,
            "LOOKUP_TRACE_DOM_PROBE": "1" if args.dom_probe else "0",
        }
        for name in ("HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "TMPDIR"):
            env[name] = str(root)
        try:
            completed = browser._run_process(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--worker",
                    "--size",
                    str(args.size),
                    "--viewport",
                    args.viewport,
                    "--scenario",
                    args.scenario,
                    "--timeout",
                    str(args.timeout),
                ],
                cwd=root,
                env=env,
                timeout=args.timeout,
            )
        except subprocess.TimeoutExpired:
            result = {"status": "timeout", "failure_categories": ["worker_timeout"]}
        except (OSError, subprocess.SubprocessError):
            result = {
                "status": "failure",
                "failure_categories": ["worker_process_failure"],
            }
        else:
            lines = [
                line[len(MARKER) :]
                for line in completed.stdout.splitlines()
                if line.startswith(MARKER)
            ]
            try:
                if completed.returncode or len(lines) != 1:
                    raise ValueError
                result = json.loads(lines[0])
                if not isinstance(result, dict) or result.get("status") not in (
                    "success",
                    "failure",
                    "timeout",
                ):
                    raise ValueError
            except (TypeError, ValueError):
                result = {
                    "status": "failure",
                    "failure_categories": ["invalid_worker_result"],
                }
    if cleanup["failed"]:
        result["status_before_cleanup"] = result["status"]
        result["status"] = "failure"
        result.setdefault("failure_categories", []).append("temporary_cleanup_failure")
    result["config"] = {
        "size": args.size,
        "viewport": args.viewport,
        "scenario": args.scenario,
        "cache": "cold",
        "seed": baseline.SEED,
        "timeout_s": args.timeout,
        "dom_probe": args.dom_probe,
    }
    print(json.dumps(result, indent=2))
    return int(result["status"] != "success")


if __name__ == "__main__":
    sys.exit(main())
