#!/usr/bin/env python3
"""Synthetic performance baseline for the dashboard (issue #68).

Generates Spotify-shaped listening history inside temporary directories and
measures, each in a fresh Python process:

* cold startup: no cache, pipeline run, cache write and dashboard build;
* warm startup: valid cache loaded and dashboard build;
* server callbacks: tab changes, Lookup, custom date selection and ranking,
  sent through Dash's own ``/_dash-update-component`` endpoint with Flask's
  test client.

No browser is started, so callback timings exclude browser rendering and
network transfer. Network sockets are refused in every measuring process.
Real listening history under ``data/`` is never read.

Usage::

    uv run python scripts/benchmark_dashboard.py
    uv run python scripts/benchmark_dashboard.py --sizes 10000 --repeats 1
    uv run python scripts/benchmark_dashboard.py --json-out /tmp/baseline.json
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import platform
import random
import resource
import secrets
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from importlib import metadata
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, TypeVar

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

DEFAULT_SIZES = (10_000, 100_000)
DEFAULT_REPEATS = 3
DEFAULT_TIMEOUT_S = 900
MAX_RECORDS = 1_000_000
SEED = 68
DATASET_PROFILES = ("baseline", "catalogue", "browser")
RAW_DIR = Path("data/raw/SpotifyExtendedStreamingHistory")
CACHE_DIR = Path("data/cache")
CACHE_FILE = "pipeline_cache.pkl"
RESULT_MARKER = "BENCHMARK_RESULT "
WORKER_TOKEN = "DASHBOARD_BENCHMARK_TOKEN"
WORKER_MARKER = ".dashboard-benchmark-worker"
WORKER_KINDS = ("cold", "warm", "interactions")
PACKAGES = ("dash", "pandas", "numpy", "flask", "plotly", "dash-bootstrap-components")
# Custom range inside the synthetic history, which spans 2019 to 2024.
CUSTOM_START = "2021-01-01"
CUSTOM_END = "2022-12-31"

T = TypeVar("T")


# ── Synthetic data ───────────────────────────────────────────────────────────


def generate_history(
    root: Path, records: int, seed: int = SEED, profile: str = "baseline"
) -> dict[str, Any]:
    """Write a deterministic synthetic export under *root* and describe it.

    Records use the raw export field names the loader reads. Roughly 10% are
    sub-threshold skips and 2% are overlong, so those rules are exercised.

    :param root: Directory that will receive the ``data/raw`` tree
    :param records: Number of synthetic plays to generate
    :param seed: Seed for the pseudo-random generator
    :param profile: Baseline distribution or higher-cardinality catalogue
    :return: Description of the generated export (sizes, years, seed)
    """
    if profile not in DATASET_PROFILES:
        raise ValueError(f"Unknown dataset profile: {profile}")
    if profile == "browser" and records < 1000:
        raise ValueError("Browser profile requires at least 1000 records")
    rng = random.Random(seed)
    raw_dir = root / RAW_DIR
    raw_dir.mkdir(parents=True, exist_ok=True)
    artist_pool = (
        max(40, records // 100)
        if profile in ("catalogue", "browser")
        else max(20, records // 500)
    )
    start = datetime(2019, 1, 1, tzinfo=timezone.utc)
    span_s = int((datetime(2025, 1, 1, tzinfo=timezone.utc) - start).total_seconds())
    by_year: dict[int, list[dict[str, Any]]] = {}
    for _ in range(records - (20 if profile == "browser" else 0)):
        # Squaring a uniform draw skews plays towards low-numbered artists.
        artist = int(artist_pool * rng.random() ** 2)
        track = rng.randrange(8)
        album = rng.randrange(3)
        if profile in ("catalogue", "browser"):
            # Consistent album membership and titles shared across artists.
            album = track // 4
        when = start + timedelta(seconds=rng.randrange(span_s))
        roll = rng.random()
        if roll < 0.02:
            played = rng.randrange(3_600_001, 7_200_000)
        elif roll < 0.12:
            played = rng.randrange(0, 30_000)
        else:
            played = rng.randrange(30_000, 400_000)
        by_year.setdefault(when.year, []).append(
            {
                "ts": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "ms_played": played,
                "conn_country": "GB",
                "master_metadata_track_name": f"Track {artist}-{track}",
                "master_metadata_album_artist_name": f"Artist {artist}",
                "master_metadata_album_album_name": (
                    f"Shared Album {album}"
                    if profile in ("catalogue", "browser")
                    else f"Album {artist}-{album}"
                ),
            }
        )
    if profile == "browser":
        for year in (2021, 2024):
            for artist in ("One", "Two"):
                for track in range(5):
                    by_year.setdefault(year, []).append(
                        {
                            "ts": f"{year}-07-01T10:00:00Z",
                            "ms_played": 60000,
                            "conn_country": "GB",
                            "master_metadata_track_name": f"Benchmark Track {artist} {track}",
                            "master_metadata_album_artist_name": f"Benchmark Artist {artist}",
                            "master_metadata_album_album_name": "Benchmark Shared Album",
                        }
                    )
    for year, rows in sorted(by_year.items()):
        rows.sort(key=lambda row: row["ts"])
        path = raw_dir / f"Streaming_History_Audio_{year}.json"
        path.write_text(json.dumps(rows), encoding="utf-8")
    files = sorted(raw_dir.glob("Streaming_History_Audio_*.json"))
    return {
        "records": records,
        "raw_files": len(files),
        "raw_bytes": sum(path.stat().st_size for path in files),
        "years": sorted(by_year),
        "artist_pool": artist_pool,
        "seed": seed,
        "profile": profile,
    }


# ── Measuring helpers (run inside worker processes) ──────────────────────────


def _refuse_network(*_args: object, **_kwargs: object) -> None:
    """Fail any attempt to reach the network during a measurement.

    :raises RuntimeError: Always
    """
    raise RuntimeError("Network access is disabled during dashboard benchmarks")


def _disable_network() -> None:
    """Patch socket entry points so accidental network use fails loudly."""
    socket.socket.connect = _refuse_network  # type: ignore[method-assign]
    socket.socket.connect_ex = _refuse_network  # type: ignore[method-assign]
    socket.create_connection = _refuse_network  # type: ignore[assignment]
    socket.getaddrinfo = _refuse_network  # type: ignore[assignment]


def _timed(action: Callable[[], T]) -> tuple[T, float]:
    """Run *action* and return its result with elapsed wall-clock seconds.

    :param action: Zero-argument callable to time
    :return: Tuple of the action's result and elapsed seconds
    """
    start = time.perf_counter()
    result = action()
    return result, time.perf_counter() - start


def _current_rss_mib() -> float | None:
    """Return this process's current resident set size, or None if unavailable.

    :return: Resident memory in MiB
    """
    try:
        output = subprocess.run(
            ["ps", "-o", "rss=", "-p", str(os.getpid())],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    # ps reports KiB on both macOS and Linux.
    return int(output.strip()) / 1024


def _peak_rss_mib() -> float:
    """Return the peak resident set size of this process in MiB.

    :return: Peak memory in MiB (macOS reports bytes, Linux reports KiB)
    """
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    divisor = 1024**2 if sys.platform == "darwin" else 1024
    return peak / divisor


def _file_bytes(path: Path) -> int | None:
    """Return the size of *path* in bytes, or None when it is missing.

    :param path: File to measure
    :return: Size in bytes
    """
    return path.stat().st_size if path.exists() else None


def _import_stack() -> tuple[SimpleNamespace, float]:
    """Import the dashboard modules and time the imports.

    :return: Namespace of the imported names and elapsed import seconds
    """

    def load() -> SimpleNamespace:
        from src.dashboard.app import DashboardApp, NAV_ITEMS
        from src.dashboard.cache import (
            compute_raw_data_hash,
            is_cache_valid,
            load_cache,
            save_cache,
        )
        from src.dashboard.components import rank_top_artists
        from src.dashboard.tabs.library import PAGE_SIZE
        from src.pipeline.discogs_enrichment import DiscogsEnrichment
        from src.pipeline.runner import RunPipeline

        return SimpleNamespace(
            DashboardApp=DashboardApp,
            NAV_ITEMS=NAV_ITEMS,
            compute_raw_data_hash=compute_raw_data_hash,
            is_cache_valid=is_cache_valid,
            load_cache=load_cache,
            save_cache=save_cache,
            rank_top_artists=rank_top_artists,
            library_page_size=PAGE_SIZE,
            DiscogsEnrichment=DiscogsEnrichment,
            RunPipeline=RunPipeline,
        )

    return _timed(load)


def _sample_sizes(data: dict[str, Any]) -> dict[str, int]:
    """Count the rows behind the measured outputs.

    :param data: Pipeline output dictionary
    :return: Row counts for the main analytical tables
    """
    return {
        "records_all": len(data["records"]),
        "valid_plays": len(data["valid_plays"]),
        "skips": len(data["skips"]),
        "overlong_records": len(data["overlong_records"]),
        "expanded_valid_plays": len(data["expanded_valid_plays"]),
        "distinct_artist_rows": len(data["plays_per_artist"]),
        "distinct_song_rows": len(data["plays_per_song"]),
        "distinct_album_rows": len(data["plays_per_album"]),
    }


def _build_dashboard(mods: SimpleNamespace, data: dict[str, Any]) -> tuple[Any, float]:
    """Build the Dash app with no artwork service, as an offline baseline.

    :param mods: Imported dashboard names
    :param data: Pipeline output dictionary
    :return: Dashboard instance and elapsed seconds
    """
    return _timed(lambda: mods.DashboardApp(data, artwork_service=None))


def _worker_cold() -> dict[str, Any]:
    """Measure startup with no valid cache: pipeline run, save and app build.

    Mirrors ``_load_or_run_pipeline`` in ``scripts/run_dashboard.py``.

    :return: Timings, sample sizes and memory for the cold startup
    :raises RuntimeError: If a valid cache already exists
    """
    mods, import_s = _import_stack()
    rss_after_import = _current_rss_mib()
    digest, hash_s = _timed(mods.compute_raw_data_hash)
    enrichment, enrichment_s = _timed(lambda: mods.DiscogsEnrichment(digest))
    valid, validity_s = _timed(
        lambda: mods.is_cache_valid(enrichment_fingerprint=enrichment.fingerprint)
    )
    if valid:
        raise RuntimeError("Cold run found a valid cache; the cache was not cleared")
    pipeline = mods.RunPipeline(
        album_enricher=enrichment.enrich, expected_source_hash=digest
    )
    _, pipeline_s = _timed(pipeline.run)
    data, collect_s = _timed(pipeline.get_all_data)
    data["discogs_warning"] = enrichment.warning
    _, save_s = _timed(
        lambda: mods.save_cache(
            data,
            enrichment_fingerprint=enrichment.fingerprint,
            source_hash=pipeline.source_hash,
        )
    )
    if mods.compute_raw_data_hash() != digest:
        raise RuntimeError("History changed during the cold run")
    _, app_s = _build_dashboard(mods, data)
    phases = {
        "compute_hash_s": hash_s,
        "discogs_lookup_s": enrichment_s,
        "cache_check_s": validity_s,
        "pipeline_run_s": pipeline_s,
        "collect_outputs_s": collect_s,
        "save_cache_s": save_s,
        "build_dashboard_s": app_s,
    }
    return {
        "kind": "cold",
        "cache_hit": False,
        "import_s": import_s,
        "phases_s": phases,
        "startup_s": sum(phases.values()),
        "sample": _sample_sizes(data),
        "cache_bytes": _file_bytes(CACHE_DIR / CACHE_FILE),
        "rss_after_import_mib": rss_after_import,
        "rss_after_startup_mib": _current_rss_mib(),
        "peak_rss_mib": _peak_rss_mib(),
    }


def _load_warm(mods: SimpleNamespace) -> tuple[dict[str, Any], dict[str, float]]:
    """Load the valid cache the way the launcher does, timing each step.

    :param mods: Imported dashboard names
    :return: Loaded pipeline output and phase timings
    :raises RuntimeError: If the cache is missing, stale or needs refreshing
    """
    digest, hash_s = _timed(mods.compute_raw_data_hash)
    enrichment, enrichment_s = _timed(lambda: mods.DiscogsEnrichment(digest))
    valid, validity_s = _timed(
        lambda: mods.is_cache_valid(enrichment_fingerprint=enrichment.fingerprint)
    )
    if not valid or enrichment.needs_refresh:
        raise RuntimeError("Warm run found no valid cache")
    data, load_s = _timed(
        lambda: mods.load_cache(
            source_hash=digest, enrichment_fingerprint=enrichment.fingerprint
        )
    )
    if data is None:
        raise RuntimeError("Warm run could not load the cache")
    if mods.compute_raw_data_hash() != digest:
        raise RuntimeError("History changed during the warm run")
    return data, {
        "compute_hash_s": hash_s,
        "discogs_lookup_s": enrichment_s,
        "cache_check_s": validity_s,
        "load_cache_s": load_s,
    }


def _worker_warm() -> dict[str, Any]:
    """Measure startup with a valid cache: load and app build only.

    :return: Timings, sample sizes and memory for the warm startup
    """
    mods, import_s = _import_stack()
    rss_after_import = _current_rss_mib()
    data, phases = _load_warm(mods)
    _, app_s = _build_dashboard(mods, data)
    phases["build_dashboard_s"] = app_s
    return {
        "kind": "warm",
        "cache_hit": True,
        "import_s": import_s,
        "phases_s": phases,
        "startup_s": sum(phases.values()),
        "sample": _sample_sizes(data),
        "cache_bytes": _file_bytes(CACHE_DIR / CACHE_FILE),
        "rss_after_import_mib": rss_after_import,
        "rss_after_startup_mib": _current_rss_mib(),
        "peak_rss_mib": _peak_rss_mib(),
    }


class _CallbackClient:
    """Send callbacks to Dash's endpoint the way the browser does.

    Request bodies are built from the app's own ``/_dash-dependencies``.
    Timings cover only the server-side request, through Flask's test client.
    """

    def __init__(self, dashboard: Any) -> None:
        """Fetch the dependency list once.

        :param dashboard: Dashboard whose Dash app will serve requests
        :raises RuntimeError: If the dependency list cannot be read
        """
        self._client = dashboard._app.server.test_client()
        response = self._client.get("/_dash-dependencies")
        if response.status_code != 200:
            raise RuntimeError(f"Dependency list returned HTTP {response.status_code}")
        self._dependencies = response.get_json()

    def _dependency(
        self, fragments: tuple[str, ...], input_id: str | None
    ) -> dict[str, Any]:
        """Find the single callback whose output contains every fragment.

        :param fragments: Texts such as ``"genres-results.children"``
        :param input_id: If given, the callback must also take this component as an input
        :return: Dependency entry from the app
        :raises RuntimeError: If zero or several callbacks match
        """
        matches = [
            d
            for d in self._dependencies
            if all(fragment in d["output"] for fragment in fragments)
            and (input_id is None or any(i["id"] == input_id for i in d["inputs"]))
        ]
        if len(matches) != 1:
            raise RuntimeError(
                f"Expected one callback for {fragments}, found {len(matches)}"
            )
        return matches[0]

    def post(
        self,
        *fragments: str,
        values: dict[tuple[str, str], Any],
        input_id: str | None = None,
        changed_id: str | None = None,
        expected_page: int | None = None,
        expected_status: str | None = None,
    ) -> tuple[float, int]:
        """POST one callback and time the server round trip.

        :param fragments: Texts identifying the callback's output
        :param values: Map of ``(component id, property)`` to the value to send
        :param input_id: Optional component id the callback must take as an input
        :param changed_id: Optional input component whose change triggered the callback
        :param expected_page: If set, verify the returned library page
        :param expected_status: If set, require this text in the library status
        :return: Elapsed seconds and response size in bytes
        :raises RuntimeError: On a non-200 response or an unexpected payload
        """
        dependency = self._dependency(fragments, input_id)
        output = dependency["output"]
        targets = _output_targets(output)
        body = {
            "output": output,
            "outputs": targets if output.startswith("..") else targets[0],
            "inputs": [_spec(entry, values) for entry in dependency["inputs"]],
            "state": [_spec(entry, values) for entry in dependency["state"]],
            "changedPropIds": [],
        }
        if dependency["inputs"]:
            first = next(
                (entry for entry in dependency["inputs"] if entry["id"] == changed_id),
                dependency["inputs"][0],
            )
            body["changedPropIds"] = [f"{first['id']}.{first['property']}"]
        start = time.perf_counter()
        response = self._client.post("/_dash-update-component", json=body)
        elapsed = time.perf_counter() - start
        if response.status_code != 200:
            raise RuntimeError(
                f"Callback {fragments} returned HTTP {response.status_code}"
            )
        payload = response.get_json()
        if not isinstance(payload, dict) or "response" not in payload:
            raise RuntimeError(f"Callback {fragments} returned no response")
        if expected_page is not None or expected_status is not None:
            response_data = payload["response"]
            if (
                expected_page is not None
                and response_data.get("library-page", {}).get("data") != expected_page
            ):
                raise RuntimeError(f"Callback {fragments} returned an unexpected page")
            if expected_status is not None:
                status = response_data.get("library-status", {}).get("children")
                if not isinstance(status, str) or expected_status not in status:
                    raise RuntimeError(
                        f"Callback {fragments} returned an unexpected status"
                    )
        return elapsed, len(response.data)


def _output_targets(output: str) -> list[dict[str, str]]:
    """Split a Dash output string into ``{"id", "property"}`` targets.

    :param output: ``"id.prop"`` for one output, or ``"..a.p...b.p.."`` for several
    :return: List of target dictionaries in order
    """
    if output.startswith(".."):
        parts = output.strip(".").split("...")
    else:
        parts = [output]
    targets = []
    for part in parts:
        component_id, prop = part.rsplit(".", 1)
        targets.append({"id": component_id, "property": prop})
    return targets


def _spec(entry: dict[str, Any], values: dict[tuple[str, str], Any]) -> dict[str, Any]:
    """Build one input or state entry with the value the scenario supplies.

    :param entry: Input or state entry from the dependency list
    :param values: Scenario values keyed by ``(id, property)``
    :return: Entry to send in the request body
    """
    key = (entry["id"], entry["property"])
    return {"id": entry["id"], "property": entry["property"], "value": values.get(key)}


def _tab_change(
    client: _CallbackClient, tab: str, rendered: list[str]
) -> tuple[float, int]:
    """Simulate a sidebar tab change: visibility, then lazy render if first visit.

    :param client: Callback client for the running dashboard
    :param tab: Tab identifier to activate
    :param rendered: Tabs already rendered; updated in place on success
    :return: Summed elapsed seconds and response bytes for both callbacks
    """
    visibility_s, visibility_bytes = client.post(
        f"tab-panel-{tab}.style",
        values={("active-tab", "data"): tab},
        input_id="active-tab",
    )
    render_s, render_bytes = client.post(
        f"tab-panel-{tab}.children",
        "rendered-tabs.data",
        input_id="active-tab",
        values={
            ("active-tab", "data"): tab,
            ("rendered-tabs", "data"): list(rendered),
        },
    )
    if tab not in rendered:
        rendered.append(tab)
    return visibility_s + render_s, visibility_bytes + render_bytes


def _interactions(
    client: _CallbackClient,
    nav_tabs: list[str],
    top_artist: str,
    library_counts: dict[str, int],
    library_page_size: int,
) -> tuple[dict[str, dict[str, float]], dict[str, str]]:
    """Time the representative server callbacks, recording failures explicitly.

    :param client: Callback client for the running dashboard
    :param nav_tabs: Tab identifiers, excluding home, in navigation order
    :param top_artist: An artist present in the synthetic history
    :param library_counts: Observed identity counts for pagination checks
    :param library_page_size: Page size used by the library callback
    :return: Measurements keyed by name, and error messages keyed by name
    """
    results: dict[str, dict[str, float]] = {}
    errors: dict[str, str] = {}

    def attempt(name: str, action: Callable[[], tuple[float, int]]) -> bool:
        try:
            elapsed, size = action()
        except Exception as exc:  # recorded and reported, never invented
            errors[name] = f"{type(exc).__name__}: {exc}"
            return False
        results[name] = {"elapsed_s": elapsed, "response_bytes": size}
        return True

    rendered = ["home"]
    for tab in nav_tabs:
        attempt(
            f"tab:{tab}:first",
            lambda tab=tab: _tab_change(client, tab, rendered),
        )
    for tab in nav_tabs:
        attempt(
            f"tab:{tab}:revisit",
            lambda tab=tab: _tab_change(client, tab, rendered),
        )

    lookup_all = {
        ("lookup-type", "value"): "artist",
        ("lookup-search", "value"): top_artist,
        ("lookup-compare", "value"): None,
        ("genres-period", "value"): "all",
    }
    lookup_custom = {
        **lookup_all,
        ("genres-period", "value"): "custom",
        ("genres-dates", "start_date"): CUSTOM_START,
        ("genres-dates", "end_date"): CUSTOM_END,
    }
    for label, values in (("all-time", lookup_all), ("custom", lookup_custom)):
        for phase in ("first", "repeat"):
            attempt(
                f"lookup:artist:{label}:{phase}",
                lambda values=values: client.post(
                    "lookup-content.children", values=values
                ),
            )

    genres_custom = {
        ("genres-labels", "value"): "styles",
        ("genres-measure", "value"): "time",
        ("genres-period", "value"): "custom",
        ("genres-dates", "start_date"): CUSTOM_START,
        ("genres-dates", "end_date"): CUSTOM_END,
    }
    for phase in ("first", "repeat"):
        attempt(
            f"date:custom-genres:{phase}",
            lambda: client.post("genres-results.children", values=genres_custom),
        )

    rankings = {
        "styles-plays": {
            ("genres-labels", "value"): "styles",
            ("genres-measure", "value"): "plays",
            ("genres-period", "value"): "all",
        },
        "genres-time": {
            ("genres-labels", "value"): "genres",
            ("genres-measure", "value"): "time",
            ("genres-period", "value"): "all",
        },
    }
    for label, values in rankings.items():
        for phase in ("first", "repeat"):
            attempt(
                f"ranking:{label}:all-time:{phase}",
                lambda values=values: client.post(
                    "genres-results.children", values=values
                ),
            )
    library = {
        ("library-kind", "value"): "songs",
        ("library-search", "value"): "",
        ("library-order", "value"): "plays",
        ("library-previous", "n_clicks"): 0,
        ("library-next", "n_clicks"): 0,
        ("library-page", "data"): 0,
        ("genres-period", "value"): "all",
        ("active-tab", "data"): "library",
    }
    for kind in ("artists", "songs", "albums"):
        base = {**library, ("library-kind", "value"): kind}
        scenarios = [
            ("first", base, "library-kind", 0, "Showing "),
            ("repeat", base, "library-kind", 0, "Showing "),
            (
                "search",
                {**base, ("library-search", "value"): top_artist},
                "library-search",
                0,
                "Showing ",
            ),
            (
                "empty-search",
                {**base, ("library-search", "value"): "no-synthetic-match-xyz"},
                "library-search",
                0,
                "No matching observed items",
            ),
            (
                "order-time",
                {**base, ("library-order", "value"): "time"},
                "library-order",
                0,
                "Showing ",
            ),
            (
                "order-name",
                {**base, ("library-order", "value"): "name"},
                "library-order",
                0,
                "Showing ",
            ),
        ]
        for label, values, changed, page, status in scenarios:
            attempt(
                f"library:{kind}:{label}",
                lambda values=values, changed=changed, page=page, status=status: (
                    client.post(
                        "library-results.children",
                        values=values,
                        changed_id=changed,
                        expected_page=page,
                        expected_status=status,
                    )
                ),
            )
        # Reset ordering before pagination, then issue distinct next and previous
        # clicks, carrying the validated page and click counts between requests.
        if library_counts[kind] > library_page_size:
            ready = attempt(
                f"library:{kind}:page-setup",
                lambda: client.post(
                    "library-results.children",
                    values=base,
                    changed_id="library-order",
                    expected_page=0,
                    expected_status="Showing 1-",
                ),
            )
            if ready:
                next_values = {**base, ("library-next", "n_clicks"): 1}
                ready = attempt(
                    f"library:{kind}:next-page",
                    lambda: client.post(
                        "library-results.children",
                        values=next_values,
                        changed_id="library-next",
                        expected_page=1,
                        expected_status=f"Showing {library_page_size + 1:,}-",
                    ),
                )
                if ready:
                    previous_values = {
                        **next_values,
                        ("library-previous", "n_clicks"): 1,
                        ("library-page", "data"): 1,
                    }
                    attempt(
                        f"library:{kind}:previous-page",
                        lambda: client.post(
                            "library-results.children",
                            values=previous_values,
                            changed_id="library-previous",
                            expected_page=0,
                            expected_status="Showing 1-",
                        ),
                    )
        attempt(
            f"library:{kind}:custom-period",
            lambda: client.post(
                "library-results.children",
                values={
                    **base,
                    ("genres-period", "value"): "custom",
                    ("genres-dates", "start_date"): CUSTOM_START,
                    ("genres-dates", "end_date"): CUSTOM_END,
                },
                changed_id="genres-period",
                expected_page=0,
            ),
        )
    return results, errors


def _worker_interactions() -> dict[str, Any]:
    """Load the warm cache, build the app and time the server callbacks.

    :return: Interaction timings, errors, sample sizes and memory
    """
    mods, import_s = _import_stack()
    data, phases = _load_warm(mods)
    dashboard, app_s = _build_dashboard(mods, data)
    phases["build_dashboard_s"] = app_s
    rss_after_startup = _current_rss_mib()
    nav_tabs = [item["id"] for item in mods.NAV_ITEMS if item["id"] != "home"]
    top_artist = mods.rank_top_artists(data["expanded_valid_plays"], n=1)[
        "artistName"
    ].iloc[0]
    client = _CallbackClient(dashboard)
    library_counts = {
        "artists": data["expanded_records"][["artistName"]]
        .fillna("")
        .drop_duplicates()
        .shape[0],
        "songs": data["records"][["artistName", "trackName"]]
        .fillna("")
        .drop_duplicates()
        .shape[0],
        "albums": data["records"][["artistName", "albumName"]]
        .fillna("")
        .drop_duplicates()
        .shape[0],
    }
    interactions, errors = _interactions(
        client, nav_tabs, str(top_artist), library_counts, mods.library_page_size
    )
    return {
        "kind": "interactions",
        "cache_hit": True,
        "import_s": import_s,
        "startup_phases_s": phases,
        "interactions": interactions,
        "errors": errors,
        "sample": _sample_sizes(data),
        "library_identity_counts": library_counts,
        "rss_after_startup_mib": rss_after_startup,
        "rss_after_interactions_mib": _current_rss_mib(),
        "peak_rss_mib": _peak_rss_mib(),
    }


def _worker_main(kind: str) -> int:
    """Run one measurement in this process and print its JSON result.

    :param kind: One of ``cold``, ``warm`` or ``interactions``
    :return: Process exit status
    """
    token = os.environ.get(WORKER_TOKEN)
    try:
        marker = Path(WORKER_MARKER).read_text(encoding="utf-8")
    except OSError:
        marker = None
    if not token or marker != token:
        raise RuntimeError("Benchmark workers must be started by the orchestrator")
    logging.basicConfig(level=logging.WARNING)
    _disable_network()
    runners = {
        "cold": _worker_cold,
        "warm": _worker_warm,
        "interactions": _worker_interactions,
    }
    result = runners[kind]()
    print(RESULT_MARKER + json.dumps(result, sort_keys=True), flush=True)
    return 0


# ── Orchestration (runs in the calling process) ──────────────────────────────


def _stats(values: list[float]) -> dict[str, float | int]:
    """Summarise repeated samples.

    :param values: Samples in seconds or MiB
    :return: Count, median, minimum and maximum
    """
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        "median": statistics.median(values),
        "min": min(values),
        "max": max(values),
    }


def _summarise(
    cold: list[dict[str, Any]],
    warm: list[dict[str, Any]],
    interactions: list[dict[str, Any]],
) -> dict[str, Any]:
    """Aggregate repeated runs for one dataset size.

    :param cold: Cold startup results, one per repeat
    :param warm: Warm startup results, one per repeat
    :param interactions: Interaction results, one per repeat
    :return: Medians and ranges for timings and memory, plus any errors
    """
    names = sorted({name for run in interactions for name in run["interactions"]})
    errors = {
        name: sorted(
            {run["errors"][name] for run in interactions if name in run["errors"]}
        )
        for name in sorted({name for run in interactions for name in run["errors"]})
    }
    return {
        "cold_startup_s": _stats([run["startup_s"] for run in cold]),
        "cold_phases_s": _phase_stats(cold, "phases_s"),
        "warm_startup_s": _stats([run["startup_s"] for run in warm]),
        "warm_phases_s": _phase_stats(warm, "phases_s"),
        "interaction_startup_phases_s": _phase_stats(interactions, "startup_phases_s"),
        "interactions_s": {
            name: _stats(
                [
                    run["interactions"][name]["elapsed_s"]
                    for run in interactions
                    if name in run["interactions"]
                ]
            )
            for name in names
        },
        "interaction_errors": errors,
        "peak_rss_mib": {
            "cold": _stats([run["peak_rss_mib"] for run in cold]),
            "warm": _stats([run["peak_rss_mib"] for run in warm]),
            "interactions": _stats([run["peak_rss_mib"] for run in interactions]),
        },
        "rss_after_startup_mib": {
            "cold": _stats(
                [
                    run["rss_after_startup_mib"]
                    for run in cold
                    if run["rss_after_startup_mib"] is not None
                ]
            ),
            "warm": _stats(
                [
                    run["rss_after_startup_mib"]
                    for run in warm
                    if run["rss_after_startup_mib"] is not None
                ]
            ),
        },
    }


def _phase_stats(
    runs: list[dict[str, Any]], key: str
) -> dict[str, dict[str, float | int]]:
    """Summarise each timed phase across repeats.

    :param runs: Worker results
    :param key: Result key holding a mapping of phase name to seconds
    :return: Phase statistics keyed by phase name
    """
    names = sorted({name for run in runs for name in run[key]})
    return {name: _stats([run[key][name] for run in runs]) for name in names}


def _run_worker(kind: str, root: Path, timeout: float) -> dict[str, Any]:
    """Run one measurement in a fresh process rooted at *root*.

    :param kind: Worker kind
    :param root: Temporary directory holding ``data/`` for this dataset
    :param timeout: Seconds before the worker is abandoned
    :return: Parsed worker result
    :raises RuntimeError: If the worker exits with an error or prints no result
    """
    command = [sys.executable, str(Path(__file__).resolve()), "--worker", kind]
    token = secrets.token_hex(32)
    marker = root / WORKER_MARKER
    marker.write_text(token, encoding="utf-8")
    completed = subprocess.run(
        command,
        cwd=root,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
        env={**os.environ, WORKER_TOKEN: token},
    )
    if completed.returncode != 0:
        tail = completed.stderr.strip().splitlines()[-5:]
        raise RuntimeError(f"{kind} worker failed: {' | '.join(tail)}")
    lines = [
        line for line in completed.stdout.splitlines() if line.startswith(RESULT_MARKER)
    ]
    if len(lines) != 1:
        raise RuntimeError(f"{kind} worker printed no single result")
    return json.loads(lines[0][len(RESULT_MARKER) :])


def _cpu_name() -> str:
    """Return a human-readable CPU name for the machine record.

    :return: CPU brand string, or the platform processor name
    """
    if sys.platform == "darwin":
        try:
            output = subprocess.run(
                ["sysctl", "-n", "machdep.cpu.brand_string"],
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
            if output:
                return output
        except (OSError, subprocess.CalledProcessError):
            pass
    return platform.processor() or "unknown"


def _package_version(name: str) -> str:
    """Return an installed package version without importing it.

    :param name: Distribution name
    :return: Version string or ``not installed``
    """
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return "not installed"


def _machine_info() -> dict[str, Any]:
    """Describe the measuring machine and software environment.

    :return: Machine, interpreter and package details
    """
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu": _cpu_name(),
        "logical_cpus": os.cpu_count(),
        "memory_gib": round(
            os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1024**3, 1
        ),
        "python": platform.python_version(),
        "packages": {name: _package_version(name) for name in PACKAGES},
        "network": "refused by socket patches in each measuring process",
        "browser": "not used",
    }


def run_benchmark(
    sizes: tuple[int, ...],
    repeats: int,
    timeout: float,
    work_dir: Path,
    profile: str = "baseline",
) -> dict[str, Any]:
    """Generate each dataset and run the cold, warm and interaction measurements.

    Each repeat clears the cache, then runs cold startup (which writes the cache),
    warm startup and the interaction measurements, each in a fresh process.

    :param sizes: Record counts to generate
    :param repeats: Number of fresh-process repeats per measurement
    :param timeout: Seconds allowed for each worker process
    :param work_dir: Empty temporary directory that will receive the datasets
    :param profile: Synthetic distribution to generate
    :return: Machine details, configuration and results per size
    """
    results: dict[str, Any] = {
        "machine": _machine_info(),
        "config": {
            "sizes": list(sizes),
            "repeats": repeats,
            "seed": SEED,
            "profile": profile,
            "custom_range": [CUSTOM_START, CUSTOM_END],
        },
        "sizes": {},
    }
    for size in sizes:
        size_root = work_dir / f"records-{size}"
        size_root.mkdir()
        dataset = generate_history(size_root, size, profile=profile)
        cold: list[dict[str, Any]] = []
        warm: list[dict[str, Any]] = []
        interactions: list[dict[str, Any]] = []
        for _ in range(repeats):
            shutil.rmtree(size_root / CACHE_DIR, ignore_errors=True)
            cold.append(_run_worker("cold", size_root, timeout))
            warm.append(_run_worker("warm", size_root, timeout))
            interactions.append(_run_worker("interactions", size_root, timeout))
        results["sizes"][str(size)] = {
            "dataset": dataset,
            "cold": cold,
            "warm": warm,
            "interactions": interactions,
            "summary": _summarise(cold, warm, interactions),
        }
    return results


def _format_s(stats: dict[str, Any]) -> str:
    """Format a seconds statistic as ``median (min-max, n)``.

    :param stats: Output of ``_stats``
    :return: Human-readable summary
    """
    if not stats.get("n"):
        return "not measured"
    return f"{stats['median']:.3f} s (min {stats['min']:.3f}, max {stats['max']:.3f}, n={stats['n']})"


def _format_mib(stats: dict[str, Any]) -> str:
    """Format a memory statistic in MiB.

    :param stats: Output of ``_stats``
    :return: Human-readable summary
    """
    if not stats.get("n"):
        return "not measured"
    return f"{stats['median']:.0f} MiB (min {stats['min']:.0f}, max {stats['max']:.0f})"


def render_markdown(results: dict[str, Any]) -> str:
    """Render the results as a Markdown report for the console.

    :param results: Output of ``run_benchmark``
    :return: Markdown text
    """
    machine = results["machine"]
    lines = [
        "# Dashboard synthetic baseline",
        "",
        f"Machine: {machine['cpu']} ({machine['logical_cpus']} logical CPUs, "
        f"{machine['memory_gib']} GiB RAM), {machine['platform']}, Python {machine['python']}.",
        f"Packages: " + ", ".join(f"{k} {v}" for k, v in machine["packages"].items()),
        f"Repeats per measurement: {results['config']['repeats']} (fresh process each).",
        f"Dataset profile: {results['config']['profile']}; seed: {results['config']['seed']}.",
        "Startup phase sums exclude imports, final source recheck, server binding and browser work; "
        "they are not end-to-end startup times.",
        "Cold means no application cache, not a cold operating-system cache.",
        "",
    ]
    for size, entry in results["sizes"].items():
        summary = entry["summary"]
        lines += [
            f"## {int(size):,} synthetic plays",
            "",
            f"Raw export: {entry['dataset']['raw_files']} files, "
            f"{entry['dataset']['raw_bytes']:,} bytes. "
            f"Sample: {entry['cold'][0]['sample']}",
            f"Library identity counts: {entry['interactions'][0]['library_identity_counts']}",
            "",
            f"- Cold startup (no cache): {_format_s(summary['cold_startup_s'])}",
            f"- Warm startup (cache loaded): {_format_s(summary['warm_startup_s'])}",
            f"- Peak RSS, cold: {_format_mib(summary['peak_rss_mib']['cold'])}; "
            f"warm: {_format_mib(summary['peak_rss_mib']['warm'])}; "
            f"interaction worker: {_format_mib(summary['peak_rss_mib']['interactions'])}",
            "",
            "| Interaction (server callback, test client) | Median elapsed |",
            "| --- | --- |",
        ]
        for name, stats in summary["interactions_s"].items():
            lines.append(f"| `{name}` | {_format_s(stats)} |")
        for name, messages in summary["interaction_errors"].items():
            lines.append(f"| `{name}` | not measured: {'; '.join(messages)} |")
        lines.append("")
    return "\n".join(lines)


def _positive_sizes(value: str) -> tuple[int, ...]:
    """Parse a comma-separated list of record counts.

    :param value: Text such as ``10000,100000``
    :return: Tuple of validated record counts
    :raises argparse.ArgumentTypeError: On a non-integer or out-of-range value
    """
    try:
        sizes = tuple(int(part) for part in value.split(",") if part.strip())
    except ValueError:
        raise argparse.ArgumentTypeError(f"sizes must be integers: {value!r}") from None
    if not sizes or any(not 1 <= size <= MAX_RECORDS for size in sizes):
        raise argparse.ArgumentTypeError(
            f"each size must be between 1 and {MAX_RECORDS:,} records"
        )
    return sizes


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments.

    :param argv: Arguments without the program name, or None for ``sys.argv``
    :return: Parsed namespace
    """
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--sizes",
        type=_positive_sizes,
        default=DEFAULT_SIZES,
        help="Comma-separated synthetic record counts (default: 10000,100000)",
    )
    parser.add_argument(
        "--repeats",
        type=int,
        default=DEFAULT_REPEATS,
        help="Fresh-process repeats per measurement (default: 3)",
    )
    parser.add_argument(
        "--profile",
        choices=DATASET_PROFILES,
        default="baseline",
        help="Synthetic distribution (default: baseline; catalogue has more identities)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_S,
        help="Seconds allowed per worker process (default: 900)",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Write full results as JSON to this path (must not exist)",
    )
    parser.add_argument(
        "--keep-work",
        action="store_true",
        help="Keep the temporary synthetic datasets after the run",
    )
    parser.add_argument("--worker", choices=WORKER_KINDS, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    return args


def main(argv: list[str] | None = None) -> int:
    """Entry point: orchestrate the baseline, or act as a measuring worker.

    :param argv: Arguments without the program name, or None for ``sys.argv``
    :return: Process exit status
    """
    args = parse_args(argv)
    if args.worker:
        return _worker_main(args.worker)
    if args.json_out is not None and args.json_out.exists():
        print(f"Refusing to overwrite {args.json_out}", file=sys.stderr)
        return 2
    work_dir = Path(tempfile.mkdtemp(prefix="dashboard-baseline-"))
    try:
        results = run_benchmark(
            args.sizes, args.repeats, args.timeout, work_dir, args.profile
        )
    finally:
        if args.keep_work:
            print(f"Synthetic datasets kept at {work_dir}", file=sys.stderr)
        else:
            shutil.rmtree(work_dir, ignore_errors=True)
    if args.json_out is not None:
        args.json_out.write_text(
            json.dumps(results, indent=2, sort_keys=True), encoding="utf-8"
        )
    print(render_markdown(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
