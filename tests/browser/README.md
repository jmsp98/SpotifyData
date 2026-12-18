# Browser journeys

These tests are opt-in and use generated records in a temporary working directory.
They run the real pipeline and Dash app directly, not the full launcher, cache,
Discogs, or artwork service, and do not use workspace data or configuration.
The test server sets the app's host allowlist for its ephemeral loopback port;
this is normally done by `DashboardApp.run`, which the test server does not call.
Chromium is headless with a fresh
context per test. Browser requests are restricted to the test server, external
traffic is sent to an unreachable loopback proxy, DNS is restricted, WebSockets
and service workers are disabled, and Python sockets are loopback-only. These
are layered application-level controls, not an operating-system firewall.

Install and run from the repository root. Installing the Python packages and
Chromium requires network access and substantial disk space. The Chromium
download is several hundred MB; exact download and installed sizes vary by
platform and Playwright version. The tests themselves block external traffic.

```sh
uv sync --group browser
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.venv/playwright-browsers"
uv run --group browser playwright install chromium
RUN_BROWSER_TESTS=1 uv run --group browser pytest tests/browser -v
```

On Linux, Chromium also needs system libraries. If launch reports missing shared
libraries, install the Playwright system dependencies using
`uv run --group browser playwright install-deps chromium` (may require sudo and
network access), or use the packages specified by your Linux distribution.

The explicit browser path above keeps the downloaded browser in `.venv`. If you
omit `PLAYWRIGHT_BROWSERS_PATH` for both install and test, the normal Playwright
browser cache is used instead, even though the app and browser run with a
temporary `HOME`. Use the same path for installation and testing; a launch error
reports the effective path and installation command. A relative explicit path is
resolved against the directory where pytest was started.

Ordinary `uv sync` and `uv run pytest` do not install or run the browser tests.
The app's external Bootstrap and icon stylesheets are deliberately blocked, so
these tests verify behaviour with local CSS only, not the complete online visual
appearance or external fonts/icons. No system browser is inspected or used.
The same song is deliberately handed off twice consecutively to exercise a
repeated request even when its selection has not changed.
