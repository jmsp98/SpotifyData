"""Opt-in, synthetic-only browser fixtures for the real Dash application."""

import ipaddress
import json
import os
import socket
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from werkzeug.serving import make_server

from src.dashboard.app import DashboardApp
from src.pipeline.runner import RunPipeline


def _browser_path() -> str:
    """Resolve Playwright's browser cache before isolating the home directory.

    :return: Absolute browser cache path, or Playwright's bundled-path sentinel
    """
    configured = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if configured:
        return configured if configured == "0" else str(Path(configured).absolute())
    if sys.platform == "darwin":
        cache = Path.home() / "Library" / "Caches"
    elif sys.platform == "win32":
        cache = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    else:
        cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return str((cache / "ms-playwright").absolute())


@pytest.fixture(autouse=True)
def block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Allow the Python process to connect only to numeric loopback addresses."""
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex
    original_getaddrinfo = socket.getaddrinfo

    def check(address: object) -> None:
        if isinstance(address, str):  # Local Unix sockets used by subprocesses.
            return
        try:
            host = address[0]
            if host == "localhost" or ipaddress.ip_address(host).is_loopback:
                return
        except (ValueError, TypeError, IndexError):
            pass
        raise RuntimeError(f"Non-loopback connection blocked: {address!r}")

    def connect(sock: socket.socket, address: object) -> None:
        check(address)
        return original_connect(sock, address)

    def connect_ex(sock: socket.socket, address: object) -> int:
        check(address)
        return original_connect_ex(sock, address)

    def getaddrinfo(host: str, *args: object, **kwargs: object) -> list:
        check((host,))
        return original_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


@pytest.fixture
def dashboard_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> str:
    """Generate overlapping exports and serve the real pipeline on loopback."""
    browser_path = _browser_path()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", browser_path)
    for variable in ("HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "TMPDIR"):
        monkeypatch.setenv(variable, str(tmp_path))
    history = tmp_path / "history"
    history.mkdir()

    def record(timestamp: datetime, song: str, duration: int = 60000) -> dict:
        return {
            "ts": timestamp.isoformat(),
            "ms_played": duration,
            "conn_country": "GB",
            "master_metadata_track_name": song,
            "master_metadata_album_artist_name": "Synthetic Artist",
            "master_metadata_album_album_name": "Synthetic Album",
        }

    start = datetime(2020, 1, 1, tzinfo=timezone.utc)
    old = [record(start + timedelta(days=i), "Synthetic Sunrise") for i in range(25)]
    other = [
        record(start + timedelta(days=i), "Synthetic Moonlight") for i in range(25)
    ]
    latest = record(datetime(2024, 7, 1, tzinfo=timezone.utc), "Synthetic Recent")
    overlong = record(datetime(2024, 6, 1, tzinfo=timezone.utc), "Excluded", 3600001)
    (history / "Streaming_History_Audio_a.json").write_text(
        json.dumps(old + other + [latest, overlong]), encoding="utf-8"
    )
    (history / "Streaming_History_Audio_b.json").write_text(
        json.dumps([old[0]]), encoding="utf-8"
    )
    if getattr(request, "param", "overlap") == "identical":
        (history / "Streaming_History_Audio_c.json").write_text(
            json.dumps([old[0]]), encoding="utf-8"
        )
    pipeline = RunPipeline(history)
    pipeline.run()
    dashboard = DashboardApp(pipeline.get_all_data())
    server = make_server("127.0.0.1", 0, dashboard.server, threaded=True)
    port = server.server_port
    # DashboardApp.run normally sets this allowlist; make_server bypasses run().
    dashboard._authorities = {f"127.0.0.1:{port}"}
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        thread.join(timeout=10)
        server.server_close()
        assert not thread.is_alive(), "Dashboard server failed to stop"


@pytest.fixture
def browser_route_log() -> list[tuple[str, str, str]]:
    """Record URL, resource type and routing decision from initial page load."""
    return []


@pytest.fixture
def browser_request_log() -> list[tuple[str, str]]:
    """Record page requests, including those made during initial navigation."""
    return []


@pytest.fixture
def page(
    dashboard_url: str,
    request: pytest.FixtureRequest,
    browser_route_log: list,
    browser_request_log: list,
):
    """Use a fresh headless Chromium context with all external requests blocked."""
    preview = "experience_preview" in request.fixturenames
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        pytest.fail(
            "Install browser tooling first: uv sync --group browser", pytrace=False
        )

    errors = []
    blocked = []
    blocked_stylesheets = set()
    # Reserve an unlistened port, so the proxy cannot forward external traffic.
    with socket.socket() as proxy_socket, sync_playwright() as playwright:
        proxy_socket.bind(("127.0.0.1", 0))
        proxy_port = proxy_socket.getsockname()[1]
        try:
            browser = playwright.chromium.launch(
                headless=True,
                args=[
                    "--disable-background-networking",
                    "--disable-quic",
                    f"--proxy-server=http://127.0.0.1:{proxy_port}",
                    "--proxy-bypass-list=127.0.0.1",
                    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1",
                ],
            )
        except Error as error:
            pytest.fail(
                f"Chromium could not start using PLAYWRIGHT_BROWSERS_PATH="
                f"{os.environ['PLAYWRIGHT_BROWSERS_PATH']!r}. Install it with "
                "the same path: uv run --group browser playwright install chromium. "
                "On Linux, system libraries may also be needed; see "
                f"tests/browser/README.md.\n{error}",
                pytrace=False,
            )
        try:
            context = browser.new_context(
                viewport=request.param, service_workers="block"
            )

            def route_request(route) -> None:
                url = urlsplit(route.request.url)
                if (
                    url.scheme == "http"
                    and url.hostname == "127.0.0.1"
                    and url.port == int(dashboard_url.rsplit(":", 1)[1])
                ):
                    route.continue_()
                    browser_route_log.append(
                        (route.request.url, route.request.resource_type, "continued")
                    )
                else:
                    blocked.append(route.request.url)
                    try:
                        loopback = ipaddress.ip_address(url.hostname).is_loopback
                    except (ValueError, TypeError):
                        loopback = url.hostname in (None, "localhost")
                    if (
                        route.request.resource_type == "stylesheet"
                        and url.scheme in ("http", "https")
                        and not loopback
                    ):
                        blocked_stylesheets.add(route.request.url)
                    route.abort()
                    browser_route_log.append(
                        (route.request.url, route.request.resource_type, "blocked")
                    )

            context.route("**/*", route_request)
            context.route_web_socket("**/*", lambda ws: ws.close())
            page = context.new_page()
            page.on(
                "request",
                lambda outgoing: browser_request_log.append(
                    (outgoing.url, outgoing.resource_type)
                ),
            )
            page.on("pageerror", lambda error: errors.append(str(error)))

            def record_console_error(message) -> None:
                if message.type != "error":
                    return
                if (
                    message.text == "Failed to load resource: net::ERR_FAILED"
                    and message.location.get("url") in blocked_stylesheets
                ):
                    return
                errors.append(f"{message.location.get('url', '')}: {message.text}")

            page.on("console", record_console_error)
            page.on(
                "requestfailed",
                lambda request: (
                    errors.append(f"Request failed: {request.url}: {request.failure}")
                    if request.url not in blocked_stylesheets
                    and not (
                        preview
                        and request.failure == "net::ERR_ABORTED"
                        and urlsplit(request.url).path.startswith("/api/")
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
            css_path = "/ui/style.css" if preview else "/assets/custom.css"
            selector = ".profile-link" if preview else ".landing-tile:hover"
            with page.expect_response(
                lambda response: urlsplit(response.url).path == css_path
            ) as stylesheet:
                page.goto(dashboard_url, wait_until="domcontentloaded")
            assert stylesheet.value.status == 200, "Production local CSS did not load"
            assert page.evaluate(
                """([path, selector]) => [...document.styleSheets].some(sheet =>
                    sheet.href && new URL(sheet.href).pathname === path
                    && [...sheet.cssRules].some(rule =>
                        rule.selectorText === selector))""",
                [css_path, selector],
            ), "Production local CSS rules were not applied"
            yield page
            if preview:
                assert (
                    set(blocked) <= blocked_stylesheets
                ), "Unexpected external request"
            else:
                assert (
                    sum("bootstrap" in url.lower() for url in blocked) >= 2
                ), "Expected both external Bootstrap stylesheets to be blocked"
            assert not errors, "Browser errors: " + "\n".join(errors)
        finally:
            browser.close()
