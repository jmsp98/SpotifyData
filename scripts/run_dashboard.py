#!/usr/bin/env python3
"""Launch the Listening History Dashboard.

Runs the data pipeline (with caching), builds the Dash application, and
opens a browser tab.  Use ``--reprocess`` to force a full pipeline re-run
even when the cache is valid.

Usage::

    python scripts/run_dashboard.py
    python scripts/run_dashboard.py --port 8051
    python scripts/run_dashboard.py --reprocess
    python scripts/run_dashboard.py --debug
"""

import argparse
import logging
import socket
import sys
import webbrowser
from pathlib import Path
from threading import Timer

# Ensure the project root is on sys.path so ``src.*`` imports work.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.dashboard.cache import (
    compute_raw_data_hash,
    is_cache_valid,
    load_cache,
    save_cache,
)
from src.dashboard.app import DashboardApp
from src.artwork import ArtworkService
from src.pipeline.discogs_enrichment import DiscogsEnrichment
from src.pipeline.runner import RunPipeline
from src.pipeline.sources import SourceChangedError

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# ── Helpers ──────────────────────────────────────────────────────────────────

DEFAULT_PORT = 8050
MAX_PORT_ATTEMPTS = 5


def _find_open_port(
    start: int = DEFAULT_PORT, attempts: int = MAX_PORT_ATTEMPTS
) -> int:
    """Return the first available port starting from *start*.

    :param start: First port to try
    :param attempts: Maximum number of consecutive ports to probe
    :return: An available port number
    :raises RuntimeError: If no open port is found in the range
    """
    for port in range(start, start + attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            if sock.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise RuntimeError(f"No open port found in range {start}–{start + attempts - 1}")


def _port_number(value: str) -> int:
    """Parse an explicit ``--port`` value, rejecting anything outside 1..65535.

    :param value: Raw command-line text for the port
    :return: The validated port number
    :raises argparse.ArgumentTypeError: If the value is not an integer in range
    """
    try:
        port = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid port: {value!r}") from None
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError(
            f"port must be between 1 and 65535, not {port}"
        )
    return port


def _open_browser(port: int) -> None:
    """Open the dashboard URL in the default browser.

    :param port: Port the Dash server is listening on
    """
    webbrowser.open(f"http://127.0.0.1:{port}")


# ── Pipeline execution ───────────────────────────────────────────────────────


def _run_pipeline(enrichment: DiscogsEnrichment, source_hash: str) -> dict:
    """Execute the data pipeline and return the results dictionary.

    :param enrichment: Local Discogs lookup coordinator for this launch
    :param source_hash: Source identity used to configure enrichment
    :return: Dictionary of pipeline outputs (DataFrames and objects)
    """
    logger.info("Running data pipeline …")
    pipeline = RunPipeline(
        album_enricher=enrichment.enrich,
        expected_source_hash=source_hash,
        genre_decisions=getattr(enrichment, "genre_decisions", None),
    )
    pipeline.run()
    return pipeline.get_all_data()


def _load_or_run_pipeline(reprocess: bool, *, saved_discogs_only: bool = False) -> dict:
    """Load cached data or run the pipeline, respecting *reprocess*.

    :param reprocess: If True, ignore any existing cache and re-run
    :param saved_discogs_only: Use saved tags without scanning the masters dump
    :return: Dictionary of pipeline outputs
    """
    source_hash = compute_raw_data_hash()
    enrichment = DiscogsEnrichment(source_hash)
    if saved_discogs_only:
        enrichment.needs_refresh = False
    if (
        not reprocess
        and not enrichment.needs_refresh
        and is_cache_valid(enrichment_fingerprint=enrichment.fingerprint)
    ):
        logger.info("Cache is valid — loading cached data")
        data = load_cache(
            source_hash=source_hash, enrichment_fingerprint=enrichment.fingerprint
        )
        if data is not None:
            if compute_raw_data_hash() != source_hash:
                raise SourceChangedError()
            return data
        logger.warning("Cache load failed — falling back to pipeline run")

    data = _run_pipeline(enrichment, source_hash)
    data["discogs_warning"] = enrichment.warning
    save_cache(
        data, enrichment_fingerprint=enrichment.fingerprint, source_hash=source_hash
    )
    if compute_raw_data_hash() != source_hash:
        raise SourceChangedError()
    return data


# ── CLI ──────────────────────────────────────────────────────────────────────


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments.

    :return: Parsed argument namespace
    """
    parser = argparse.ArgumentParser(
        description="Launch the Listening History Dashboard",
    )
    parser.add_argument(
        "--reprocess",
        action="store_true",
        help="Force a full pipeline re-run, ignoring any cached data",
    )
    parser.add_argument(
        "--port",
        type=_port_number,
        default=None,
        help=f"Port for the Dash server (default: auto-detect from {DEFAULT_PORT})",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Open Classic in Dash debug mode (without hot reload)",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not open a browser tab on launch",
    )
    parser.add_argument(
        "--saved-discogs-only", action="store_true", help=argparse.SUPPRESS
    )
    parser.add_argument(
        "--classic",
        action="store_true",
        help="Open Classic instead of History",
    )
    return parser.parse_args()


def main() -> None:
    """Entry point: process data, build dashboard, and start server."""
    args = parse_args()

    # 1. Data
    try:
        data = _load_or_run_pipeline(
            reprocess=args.reprocess, saved_discogs_only=args.saved_discogs_only
        )
    except (FileNotFoundError, SourceChangedError) as error:
        logger.error("%s", error)
        sys.exit(1)

    # 2. Port
    port = args.port if args.port is not None else _find_open_port()
    logger.info("Using port %d", port)

    artwork = None

    def build_classic(prefix="/"):
        nonlocal artwork
        try:
            artwork = ArtworkService()
        except Exception:
            logger.exception(
                "Artwork service unavailable; Classic will continue without artwork"
            )
        if prefix == "/":
            return DashboardApp(data, artwork_service=artwork)
        return DashboardApp(
            data, artwork_service=artwork, requests_pathname_prefix=prefix
        )

    def mounted_classic(authorities):
        dashboard = build_classic("/classic/")
        dashboard._authorities = authorities
        return dashboard.server

    try:
        if not (args.classic or args.debug):
            from src.dashboard.experience_app import create_experience

            app = create_experience(data, port, mounted_classic)
            if not args.no_browser:
                Timer(1.5, _open_browser, args=[port]).start()
            logger.info("Starting listening dashboard on http://127.0.0.1:%d", port)
            # Summary URLs can contain names typed into Library or opened in a profile.
            logging.getLogger("werkzeug").setLevel(logging.WARNING)
            app.run(host="127.0.0.1", port=port, debug=False)
            return

        dashboard = build_classic()

        # 4. Open browser after a short delay (server needs time to bind)
        if not args.no_browser:
            Timer(1.5, _open_browser, args=[port]).start()

        # 5. Start server (blocks)
        logger.info("Starting Dash server on http://127.0.0.1:%d", port)
        dashboard.run(port=port, debug=args.debug)
    finally:
        if artwork is not None:
            try:
                artwork.close()
            except Exception:
                logger.exception(
                    "Could not close artwork storage safely; recovery may be required"
                )


if __name__ == "__main__":
    main()
