#!/usr/bin/env python3
"""Bounded, synthetic-only browser benchmark for the Library journey.

Run with the browser dependencies and Chromium already installed. No real
history, artwork, catalogue metadata or external network access is used.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import signal
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts import benchmark_dashboard as baseline

MARKER = "BROWSER_BENCHMARK_RESULT "
VIEWPORTS = {
    "desktop": {"width": 1440, "height": 900},
    "mobile": {"width": 390, "height": 844},
}
SCENARIOS = (
    "tabs",
    "lookup",
    "custom_lookup",
    "ranking",
    "library",
    "album_one",
    "album_two",
)
SCENARIO_TIMINGS = {
    "tabs": ("songs_first", "songs_revisit"),
    "lookup": ("lookup_handoff",),
    "custom_lookup": ("lookup_handoff",),
    "ranking": ("ranking_plays", "date_year"),
    "library": (
        "library_first",
        "songs_first",
        "next_page",
        "previous_page",
        "search_no_match",
    ),
    "album_one": ("library_first", "album_search", "album_handoff"),
    "album_two": ("library_first", "album_search", "album_handoff"),
}
MAX_WORKERS = 280
MAX_RUNTIME_S = 14400
MAX_WORKER_TIMEOUT_S = 900


def _run_process(command, *, cwd, env, timeout):
    """Run an isolated POSIX process group and kill it on timeout or interruption."""
    process = subprocess.Popen(
        command,
        cwd=cwd,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except BaseException:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            # A detached descendant may retain the pipes, outside this group.
            process.stdout.close()
            process.stderr.close()
            process.wait(timeout=5)
        raise
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def _scenario_diagnostics(status, error, browser_errors, blocked):
    """Retain scenario and browser/network failures independently."""
    network_error = None
    try:
        _check_blocked_requests(blocked)
    except RuntimeError as exc:
        network_error = str(exc)
    if status == "success" and (browser_errors or network_error):
        status = "failure"
    return {
        "status": status,
        "error": error,
        "browser_errors": list(browser_errors),
        "network_error": network_error,
        "blocked_urls": list(blocked),
    }


class _SyntheticEnrichment:
    """Use no local catalogue or metadata service in browser workers."""

    fingerprint = "browser-benchmark-synthetic-only-v1"
    needs_refresh = False
    warning = None

    def __init__(self, _digest):
        pass

    def enrich(self, albums):
        result = albums.copy()
        result["matched"] = None
        result["ambiguous"] = None
        result["genres"] = [[] for _ in range(len(result))]
        result["styles"] = [[] for _ in range(len(result))]
        return result


def _scenario(page, name: str, timings: dict, data: dict) -> None:
    """Run one isolated browser journey, asserting its selected synthetic result."""
    from playwright.sync_api import expect

    nav = page.get_by_role("navigation", name="Main navigation")

    def measure(label, action, verify):
        start = time.perf_counter()
        action()
        verify()
        page.evaluate(
            "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
        )
        verify()
        timings[label] = time.perf_counter() - start

    def select_period(label):
        page.locator("#genres-period").click()
        page.locator("#shared-period-control").get_by_text(label, exact=True).click()

    def verify_songs(text):
        result = page.locator("#songs-results")
        expect(result).to_be_visible()
        expect(result).to_contain_text(text)
        expect(result.locator("tbody tr").first).to_be_visible()

    if name == "tabs":
        measure(
            "songs_first",
            lambda: nav.get_by_role("button", name="Songs", exact=True).click(),
            lambda: verify_songs("All-Time Top 10 Songs"),
        )
        nav.get_by_role("button", name="Genres", exact=True).click()
        expect(page.locator("#genres-results")).to_be_visible()
        measure(
            "songs_revisit",
            lambda: nav.get_by_role("button", name="Songs", exact=True).click(),
            lambda: verify_songs("All-Time Top 10 Songs"),
        )
    elif name in ("lookup", "custom_lookup"):
        nav.get_by_role("button", name="Library", exact=True).click()
        expect(page.locator("#library-status")).to_contain_text("observed artists")
        if name == "custom_lookup":
            select_period("Custom dates")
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
            "button",
            name="View Benchmark Track One 0 by Benchmark Artist One in Lookup",
        )

        def verify_profile():
            profile = page.locator("#lookup-content")
            expect(
                profile.get_by_role("heading", name="Benchmark Track One 0")
            ).to_be_visible()
            expect(profile).to_contain_text("Benchmark Artist One")
            expect(
                profile.get_by_text("Total Plays").locator("..").locator("h3")
            ).to_have_text("1" if name == "custom_lookup" else "2")

        measure("lookup_handoff", button.click, verify_profile)
    elif name == "ranking":
        from src.pipeline.constants import MIN_PLAY_MS
        from src.pipeline.period import select_period_records

        nav.get_by_role("button", name="Genres", exact=True).click()
        result = page.locator("#genres-results")
        expect(result).to_contain_text("included listening time")
        all_plays = int((data["records"]["msPlayed"] >= MIN_PLAY_MS).sum())
        year_records = select_period_records(data["records"], "year", year=2024)
        year_plays = int((year_records["msPlayed"] >= MIN_PLAY_MS).sum())

        def verify_plays(count):
            expect(result).to_contain_text("included plays")
            expect(result.locator("th").filter(has_text="Plays")).to_be_visible()
            expect(
                result.locator("tbody tr")
                .filter(has_text="Unclassified")
                .locator("td")
                .nth(2)
            ).to_have_text(f"{count:,}")

        measure(
            "ranking_plays",
            lambda: (
                page.locator("#genres-measure")
                .get_by_role("radio", name="Plays")
                .check()
            ),
            lambda: verify_plays(all_plays),
        )
        measure(
            "date_year",
            lambda: select_period("Year"),
            lambda: (
                expect(page.locator("#genres-year")).to_contain_text("2024"),
                verify_plays(year_plays),
            ),
        )
    elif name in ("library", "album_one", "album_two"):
        measure(
            "library_first",
            lambda: nav.get_by_role("button", name="Library", exact=True).click(),
            lambda: expect(page.locator("#library-status")).to_contain_text(
                "observed artists"
            ),
        )
        status = page.locator("#library-status")
        results = page.locator("#library-results")
        if name == "library":
            measure(
                "songs_first",
                lambda: page.get_by_role("radio", name="Songs").check(),
                lambda: expect(status).to_contain_text("observed songs"),
            )
            measure(
                "next_page",
                lambda: page.get_by_role("button", name="Next page").click(),
                lambda: expect(status).to_contain_text("Showing 21-40"),
            )
            measure(
                "previous_page",
                lambda: page.get_by_role("button", name="Previous page").click(),
                lambda: expect(status).to_contain_text("Showing 1-20"),
            )
            search = page.get_by_label("Search library")
            search.fill("no-synthetic-match-xyz")
            measure(
                "search_no_match",
                lambda: search.press("Enter"),
                lambda: expect(status).to_contain_text("No matching observed items"),
            )
        else:
            page.get_by_role("radio", name="Albums").check()
            search = page.get_by_label("Search library")
            search.fill("Benchmark Shared Album")
            measure(
                "album_search",
                lambda: search.press("Enter"),
                lambda: expect(status).to_contain_text("Showing 1-2 of 2"),
            )
            for artist in ("One", "Two"):
                expect(results).to_contain_text(f"Artist: Benchmark Artist {artist}")
            artist = "One" if name == "album_one" else "Two"
            other = "Two" if artist == "One" else "One"

            def verify_album():
                expect(page.locator("#album-profile-heading")).to_have_text(
                    f"Benchmark Shared Album - Benchmark Artist {artist}"
                )
                profile = page.locator("#album-profile")
                expect(profile).to_contain_text(f"Benchmark Track {artist} 0")
                expect(profile).not_to_contain_text(f"Benchmark Track {other} 0")
                expect(profile).to_contain_text("10 plays")
                ranking = page.locator("#albums-results")
                expect(ranking).to_contain_text("at least five different track names")
                for ranked_artist in ("One", "Two"):
                    expect(
                        ranking.locator("tbody tr")
                        .filter(has_text=f"Benchmark Artist {ranked_artist}")
                        .first
                    ).to_contain_text("Benchmark Shared Album")

            measure(
                "album_handoff",
                lambda: results.get_by_role(
                    "button",
                    name=f"View album profile for Benchmark Shared Album by Benchmark Artist {artist}",
                ).click(),
                verify_album,
            )
    else:
        raise ValueError(f"Unknown scenario: {name}")


def _loopback_only() -> None:
    """Restrict Python connect, connect_ex and getaddrinfo to loopback."""
    connect, connect_ex, resolve = (
        socket.socket.connect,
        socket.socket.connect_ex,
        socket.getaddrinfo,
    )

    def check(address: object) -> None:
        if isinstance(address, str):
            return  # Unix-domain sockets
        try:
            host = address[0]
            if host == "localhost" or ipaddress.ip_address(host).is_loopback:
                return
        except (ValueError, TypeError, IndexError):
            pass
        raise RuntimeError(f"Non-loopback connection blocked: {address!r}")

    def safe_connect(sock, address):
        check(address)
        return connect(sock, address)

    def safe_connect_ex(sock, address):
        check(address)
        return connect_ex(sock, address)

    def safe_resolve(host, *args, **kwargs):
        check((host,))
        return resolve(host, *args, **kwargs)

    socket.socket.connect = safe_connect
    socket.socket.connect_ex = safe_connect_ex
    socket.getaddrinfo = safe_resolve


def _route_request(route, port: int, blocked: list[str]) -> None:
    """Allow only the dashboard origin and record all other browser requests."""
    url = urlsplit(route.request.url)
    if url.scheme == "http" and url.hostname == "127.0.0.1" and url.port == port:
        route.continue_()
    else:
        blocked.append(route.request.url)
        route.abort()


def _check_blocked_requests(blocked: list[str]) -> None:
    """Require both expected Bootstrap resources and no other blocked requests."""
    import dash_bootstrap_components as dbc

    expected = {dbc.themes.DARKLY, dbc.icons.BOOTSTRAP}
    if set(blocked) != expected:
        raise RuntimeError(f"Unexpected or missing blocked browser requests: {blocked}")


@contextmanager
def _result_output(path: Path):
    """Publish completed output without overwriting an existing destination."""
    if os.path.lexists(path):
        raise FileExistsError(f"Output already exists: {path}")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=".browser-benchmark-",
            delete=False,
        ) as output:
            temporary = Path(output.name)
            yield output
        # A hard link publishes a complete file and atomically fails if path exists.
        os.link(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _worker(kind: str, viewport: str, scenario: str = "library") -> dict:
    """Build and serve the synthetic app, then measure a fresh browser journey."""
    token = os.environ.get(baseline.WORKER_TOKEN)
    marker = Path(baseline.WORKER_MARKER)
    if not token or not marker.is_file() or marker.read_text() != token:
        raise RuntimeError("Benchmark workers must be started by the orchestrator")
    _loopback_only()
    from playwright.sync_api import expect, sync_playwright
    from werkzeug.serving import make_server
    import threading

    mods, _ = baseline._import_stack()
    mods.DiscogsEnrichment = _SyntheticEnrichment
    if kind == "cold":
        digest = mods.compute_raw_data_hash()
        enrichment = mods.DiscogsEnrichment(digest)
        if mods.is_cache_valid(enrichment_fingerprint=enrichment.fingerprint):
            raise RuntimeError("Cold worker found a valid cache")
        pipeline = mods.RunPipeline(
            album_enricher=enrichment.enrich, expected_source_hash=digest
        )
        pipeline.run()
        data = pipeline.get_all_data()
        data["discogs_warning"] = enrichment.warning
        mods.save_cache(
            data,
            enrichment_fingerprint=enrichment.fingerprint,
            source_hash=pipeline.source_hash,
        )
        if mods.compute_raw_data_hash() != digest:
            raise RuntimeError("History changed during cold startup")
    else:
        data, _ = baseline._load_warm(mods)
    dashboard = mods.DashboardApp(data, artwork_service=None)
    server = make_server("127.0.0.1", 0, dashboard.server, threaded=True)
    port = server.server_port
    dashboard._authorities = {f"127.0.0.1:{port}"}
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    ready_s = time.monotonic() - float(os.environ["BROWSER_BENCHMARK_START"])
    timings = {}
    errors = []
    blocked = []
    try:
        # A bound but unlistening proxy prevents proxy-port reuse during this run.
        with socket.socket() as proxy, sync_playwright() as playwright:
            proxy.bind(("127.0.0.1", 0))
            browser = playwright.chromium.launch(
                headless=True,
                args=[
                    "--disable-background-networking",
                    "--disable-quic",
                    f"--proxy-server=http://127.0.0.1:{proxy.getsockname()[1]}",
                    "--proxy-bypass-list=127.0.0.1",
                    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1",
                ],
            )
            try:
                context = browser.new_context(
                    viewport=VIEWPORTS[viewport], service_workers="block"
                )

                def route_request(route):
                    _route_request(route, port, blocked)

                context.route("**/*", route_request)
                context.route_web_socket("**/*", lambda ws: ws.close())
                page = context.new_page()
                page.set_default_timeout(30000)
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on(
                    "console",
                    lambda message: (
                        errors.append(message.text)
                        if message.type == "error"
                        and not (
                            message.text == "Failed to load resource: net::ERR_FAILED"
                            and message.location.get("url") in blocked
                        )
                        else None
                    ),
                )
                page.on(
                    "response",
                    lambda response: (
                        errors.append(f"HTTP {response.status}: {response.url}")
                        if response.status >= 400
                        else None
                    ),
                )
                page.on(
                    "requestfailed",
                    lambda request: (
                        errors.append(
                            f"Request failed: {request.url}: {request.failure}"
                        )
                        if request.url not in blocked
                        else None
                    ),
                )

                def frames():
                    page.evaluate(
                        "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))"
                    )

                def measure_navigation(name, action, verify):
                    start = time.perf_counter()
                    action()
                    verify()
                    frames()
                    timings[name] = time.perf_counter() - start

                url = f"http://127.0.0.1:{port}"
                measure_navigation(
                    "navigation_home",
                    lambda: page.goto(url, wait_until="domcontentloaded"),
                    lambda: expect(
                        page.locator("#landing-tile-library")
                    ).to_be_visible(),
                )
                if not page.evaluate(
                    """() => [...document.styleSheets].some(sheet =>
                      sheet.href && new URL(sheet.href).pathname === '/assets/custom.css' &&
                      [...sheet.cssRules].some(rule => rule.selectorText === '.landing-tile:hover'))"""
                ):
                    raise RuntimeError("Local dashboard stylesheet was not applied")
                if viewport == "mobile":
                    page.get_by_role("button", name="Collapse sidebar").click()
                scenario_error = None
                scenario_status = "success"
                try:
                    _scenario(page, scenario, timings, data)
                except Exception as exc:
                    scenario_error = f"{type(exc).__name__}: {exc}"
                    scenario_status = (
                        "timeout" if type(exc).__name__ == "TimeoutError" else "failure"
                    )
                return {
                    "kind": kind,
                    "viewport": viewport,
                    "scenario": scenario,
                    **_scenario_diagnostics(
                        scenario_status, scenario_error, errors, blocked
                    ),
                    "server_ready_s": ready_s,
                    "timings_s": timings,
                    "server_worker_peak_rss_mib": baseline._peak_rss_mib(),
                    "sample": baseline._sample_sizes(data),
                    "browser_version": browser.version,
                    "blocked_external_requests": len(blocked),
                }
            finally:
                browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=10)
        server.server_close()
        if thread.is_alive():
            raise RuntimeError("Server failed to stop")


def main(argv: list[str] | None = None) -> int:
    """Run bounded fresh-process cold/warm journeys and write synthetic results."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sizes", type=baseline._positive_sizes, default=(10000, 100000)
    )
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument(
        "--max-runtime",
        type=int,
        default=3600,
        help="Campaign scheduling deadline in seconds (default: 3600)",
    )
    parser.add_argument("--json-out", type=Path)
    parser.add_argument("--worker", choices=("cold", "warm"), help=argparse.SUPPRESS)
    parser.add_argument("--scenario", choices=SCENARIOS, help=argparse.SUPPRESS)
    parser.add_argument(
        "--viewport", choices=VIEWPORTS, default="desktop", help=argparse.SUPPRESS
    )
    args = parser.parse_args(argv)
    if (
        args.repeats < 1
        or not 1 <= args.timeout <= MAX_WORKER_TIMEOUT_S
        or not 1 <= args.max_runtime <= MAX_RUNTIME_S
    ):
        parser.error(
            f"repeats must be positive; timeout <= {MAX_WORKER_TIMEOUT_S} and max-runtime <= {MAX_RUNTIME_S} seconds"
        )
    if args.worker:
        if not args.scenario:
            parser.error("worker requires a scenario")
        print(
            MARKER + json.dumps(_worker(args.worker, args.viewport, args.scenario)),
            flush=True,
        )
        return 0
    if args.json_out is None:
        parser.error("--json-out is required")
    if any(size < 1000 for size in args.sizes):
        parser.error("browser profile requires at least 1000 records")
    if len(set(args.sizes)) != len(args.sizes):
        parser.error("sizes must be distinct")
    if (
        len(args.sizes) * args.repeats * len(VIEWPORTS) * len(SCENARIOS) * 2
        > MAX_WORKERS
    ):
        parser.error(f"campaign exceeds {MAX_WORKERS} workers")
    if "data" in args.json_out.resolve().parts:
        parser.error("output must not be under a data directory")
    with _result_output(args.json_out) as output:
        machine = baseline._machine_info()
        machine["network"] = (
            "Python connect/connect_ex/getaddrinfo restricted; Chromium proxy, DNS and request routing"
        )
        machine["browser"] = "headless Chromium; see each run for version"
        machine["playwright"] = baseline._package_version("playwright")
        results = {
            "machine": machine,
            "config": {
                "sizes": args.sizes,
                "repeats": args.repeats,
                "profile": "browser",
                "seed": baseline.SEED,
                "viewports": VIEWPORTS,
                "scenarios": SCENARIOS,
                "timeout_s": args.timeout,
                "max_runtime_s": args.max_runtime,
            },
            "sizes": {},
        }
        with tempfile.TemporaryDirectory(
            prefix="dashboard-browser-benchmark-"
        ) as temporary:
            root = Path(temporary)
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
            deadline = time.monotonic() + args.max_runtime
            for size in args.sizes:
                dataset_root = root / str(size)
                dataset_root.mkdir()
                dataset = (
                    baseline.generate_history(dataset_root, size, profile="browser")
                    if time.monotonic() < deadline
                    else None
                )
                runs = []
                for viewport in VIEWPORTS:
                    for repeat in range(args.repeats):
                        for scenario in SCENARIOS:
                            shutil.rmtree(
                                dataset_root / baseline.CACHE_DIR, ignore_errors=True
                            )
                            for kind in ("cold", "warm"):
                                import secrets

                                remaining = deadline - time.monotonic()
                                if remaining <= 0:
                                    runs.append(
                                        {
                                            "kind": kind,
                                            "viewport": viewport,
                                            "scenario": scenario,
                                            "repeat": repeat + 1,
                                            "status": "unavailable",
                                            "error": "campaign scheduling deadline reached",
                                            "unavailable_timings": list(
                                                SCENARIO_TIMINGS[scenario]
                                            ),
                                        }
                                    )
                                    continue

                                token = secrets.token_hex(32)
                                (dataset_root / baseline.WORKER_MARKER).write_text(
                                    token
                                )
                                env = {
                                    **os.environ,
                                    baseline.WORKER_TOKEN: token,
                                    "BROWSER_BENCHMARK_START": str(time.monotonic()),
                                    "PLAYWRIGHT_BROWSERS_PATH": browser_path,
                                }
                                for name in (
                                    "HOME",
                                    "XDG_CONFIG_HOME",
                                    "XDG_CACHE_HOME",
                                    "TMPDIR",
                                ):
                                    env[name] = str(dataset_root)
                                try:
                                    completed = _run_process(
                                        [
                                            sys.executable,
                                            str(Path(__file__).resolve()),
                                            "--worker",
                                            kind,
                                            "--viewport",
                                            viewport,
                                            "--scenario",
                                            scenario,
                                        ],
                                        cwd=dataset_root,
                                        env=env,
                                        timeout=min(args.timeout, remaining),
                                    )
                                except subprocess.TimeoutExpired:
                                    runs.append(
                                        {
                                            "kind": kind,
                                            "viewport": viewport,
                                            "scenario": scenario,
                                            "repeat": repeat + 1,
                                            "status": "timeout",
                                            "error": f"worker exceeded {min(args.timeout, remaining):.3f} seconds (worker or campaign limit)",
                                            "unavailable_timings": list(
                                                SCENARIO_TIMINGS[scenario]
                                            ),
                                        }
                                    )
                                    continue
                                if completed.returncode:
                                    result = {
                                        "status": "failure",
                                        "error": completed.stderr[-4000:]
                                        or f"worker exited {completed.returncode}",
                                    }
                                else:
                                    lines = [
                                        line[len(MARKER) :]
                                        for line in completed.stdout.splitlines()
                                        if line.startswith(MARKER)
                                    ]
                                    try:
                                        if len(lines) != 1:
                                            raise ValueError(
                                                "worker did not return one result"
                                            )
                                        result = json.loads(lines[0])
                                        if not isinstance(result, dict) or result.get(
                                            "status"
                                        ) not in ("success", "failure", "timeout"):
                                            raise ValueError(
                                                "worker returned invalid result"
                                            )
                                    except (ValueError, TypeError) as exc:
                                        result = {
                                            "status": "failure",
                                            "error": str(exc),
                                        }
                                result.update(
                                    {
                                        "kind": kind,
                                        "viewport": viewport,
                                        "scenario": scenario,
                                        "repeat": repeat + 1,
                                    }
                                )
                                result["unavailable_timings"] = [
                                    name
                                    for name in SCENARIO_TIMINGS[scenario]
                                    if name not in result.get("timings_s", {})
                                ]
                                if (
                                    result["status"] == "success"
                                    and result["unavailable_timings"]
                                ):
                                    result["status"] = "failure"
                                    result["error"] = (
                                        "worker reported success without all expected timings"
                                    )
                                runs.append(result)
                results["sizes"][str(size)] = {"dataset": dataset, "runs": runs}
        json.dump(results, output, indent=2)
    return int(
        any(
            run["status"] != "success"
            for entry in results["sizes"].values()
            for run in entry["runs"]
        )
    )


if __name__ == "__main__":
    sys.exit(main())
