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


def _worker(kind: str, viewport: str) -> dict:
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
                navigation = page.get_by_role("navigation", name="Main navigation")

                def measure(
                    name,
                    action,
                    expected,
                    count=20,
                    event="click",
                    row_text=None,
                    row_changed=False,
                ):
                    # Capture the event in Chromium, not Playwright's polling interval.
                    page.evaluate(
                        """({expected, count, event, rowText, rowChanged}) => {
                          const visible = el => el && el.getClientRects().length > 0 &&
                            getComputedStyle(el).visibility !== 'hidden';
                          const oldRow = document.querySelector('#library-results li')?.textContent;
                          const matches = () => {
                            const status = document.querySelector('#library-status');
                            const rows = [...document.querySelectorAll('#library-results li')];
                            return visible(status) && status.textContent.includes(expected) &&
                              rows.length === count && (!count || (visible(rows[0]) &&
                                (!rowText || rows[0].textContent.includes(rowText)) &&
                                (!rowChanged || rows[0].textContent !== oldRow)));
                          };
                          if (matches()) throw new Error('Expected result is already present');
                          window.benchmarkResult = new Promise((resolve, reject) => {
                            const timer = setTimeout(() => reject(new Error('Result timeout')), 30000);
                            const handler = e => {
                              if (event === 'keydown' && e.key !== 'Enter') return;
                              window.removeEventListener(event, handler, true);
                              const start = performance.now();
                              const observer = new MutationObserver(check);
                              observer.observe(document.documentElement, {subtree: true, childList: true, characterData: true, attributes: true});
                              function check() {
                                if (!matches()) return;
                                observer.disconnect();
                                document.querySelector('#library-status').scrollIntoView({block: 'center', behavior: 'instant'});
                                requestAnimationFrame(() => requestAnimationFrame(() => {
                                  clearTimeout(timer);
                                  if (!matches()) return reject(new Error('Result changed before frames'));
                                  const rect = document.querySelector('#library-status').getBoundingClientRect();
                                  if (rect.bottom <= 0 || rect.top >= innerHeight || rect.right <= 0 || rect.left >= innerWidth)
                                    return reject(new Error('Status is outside viewport'));
                                  resolve((performance.now() - start) / 1000);
                                }));
                              }
                              check();
                            };
                            window.addEventListener(event, handler, true);
                          });
                        }""",
                        {
                            "expected": expected,
                            "count": count,
                            "event": event,
                            "rowText": row_text,
                            "rowChanged": row_changed,
                        },
                    )
                    action()
                    timings[name] = page.evaluate("() => window.benchmarkResult")

                measure(
                    "library_first",
                    lambda: navigation.get_by_role(
                        "button", name="Library", exact=True
                    ).click(),
                    "observed artists",
                    row_text="Artist ",
                )
                measure(
                    "songs_first",
                    lambda: page.get_by_role("radio", name="Songs").check(),
                    "observed songs",
                    row_text="Track ",
                    row_changed=True,
                )
                measure(
                    "next_page",
                    lambda: page.get_by_role("button", name="Next page").click(),
                    "Showing 21-40",
                    row_text="Track ",
                    row_changed=True,
                )
                measure(
                    "previous_page",
                    lambda: page.get_by_role("button", name="Previous page").click(),
                    "Showing 1-20",
                    row_text="Track ",
                    row_changed=True,
                )
                search = page.get_by_label("Search library")

                search.fill("no-synthetic-match-xyz")
                measure(
                    "search_no_match",
                    lambda: search.press("Enter"),
                    "No matching observed items",
                    count=0,
                    event="keydown",
                )
                _check_blocked_requests(blocked)
                if errors:
                    raise RuntimeError("Browser errors: " + " | ".join(errors))
                return {
                    "kind": kind,
                    "viewport": viewport,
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
    parser.add_argument("--json-out", type=Path)
    parser.add_argument("--worker", choices=("cold", "warm"), help=argparse.SUPPRESS)
    parser.add_argument(
        "--viewport", choices=VIEWPORTS, default="desktop", help=argparse.SUPPRESS
    )
    args = parser.parse_args(argv)
    if args.repeats < 1 or args.timeout < 1:
        parser.error("repeats and timeout must be positive")
    if args.worker:
        print(MARKER + json.dumps(_worker(args.worker, args.viewport)), flush=True)
        return 0
    if args.json_out is None:
        parser.error("--json-out is required")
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
                "profile": "catalogue",
                "seed": baseline.SEED,
                "viewports": VIEWPORTS,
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
            for size in args.sizes:
                dataset_root = root / str(size)
                dataset_root.mkdir()
                dataset = baseline.generate_history(
                    dataset_root, size, profile="catalogue"
                )
                runs = []
                for viewport in VIEWPORTS:
                    for _ in range(args.repeats):
                        shutil.rmtree(
                            dataset_root / baseline.CACHE_DIR, ignore_errors=True
                        )
                        for kind in ("cold", "warm"):
                            import secrets

                            token = secrets.token_hex(32)
                            (dataset_root / baseline.WORKER_MARKER).write_text(token)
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
                            completed = subprocess.run(
                                [
                                    sys.executable,
                                    str(Path(__file__).resolve()),
                                    "--worker",
                                    kind,
                                    "--viewport",
                                    viewport,
                                ],
                                cwd=dataset_root,
                                env=env,
                                text=True,
                                capture_output=True,
                                timeout=args.timeout,
                            )
                            if completed.returncode:
                                raise RuntimeError(
                                    f"{size} {viewport} {kind} worker failed: {completed.stderr[-4000:]}"
                                )
                            lines = [
                                line[len(MARKER) :]
                                for line in completed.stdout.splitlines()
                                if line.startswith(MARKER)
                            ]
                            if len(lines) != 1:
                                raise RuntimeError("Worker did not return one result")
                            runs.append(json.loads(lines[0]))
                results["sizes"][str(size)] = {"dataset": dataset, "runs": runs}
        json.dump(results, output, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
