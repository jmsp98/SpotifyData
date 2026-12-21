#!/usr/bin/env python3
"""Measure album-run detection and profile construction on synthetic frames."""

import argparse
import json
import platform
import resource
import statistics
import sys
import time
from pathlib import Path

import pandas as pd
from plotly.utils import PlotlyJSONEncoder

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.dashboard.tabs.album_profile import render_album_profile
from src.pipeline.album_runs import calculate_album_runs


def synthetic_records(size: int, run_heavy: bool) -> pd.DataFrame:
    """Create alternating artists sharing one album title, without reading files.

    :param size: Number of records, a positive multiple of six
    :param run_heavy: Alternate artists every three records rather than every record
    :return: Chronological included records with one-minute qualifying plays
    """
    if size < 6 or size % 6:
        raise ValueError("size must be a positive multiple of six, at least six")
    return pd.DataFrame(
        {
            "timestamp": pd.date_range(
                "2020-01-01", periods=size, freq="min", tz="UTC"
            ),
            "msPlayed": 60_000,
            "albumName": "Shared Album",
            "artistName": [
                f"Artist {(i // 3 if run_heavy else i) % 2}" for i in range(size)
            ],
            "trackName": [f"Track {i % 3}" for i in range(size)],
        }
    )


def measure(size: int, run_heavy: bool, repeats: int) -> dict:
    """Time complete detection and profile creation, checking synthetic counts.

    :param size: Record count, a positive multiple of six
    :param run_heavy: Whether consecutive triples form runs
    :param repeats: Number of sequential samples in the same process
    :return: Individual durations, memory and validated output counts
    """
    if repeats < 1:
        raise ValueError("repeats must be positive")
    records = synthetic_records(size, run_heavy)
    expected_runs = size // 3 if run_heavy else 0
    expected_selected = size // 6 if run_heavy else 0
    detection_s = []
    profile_s = []
    for _ in range(repeats):
        start = time.perf_counter()
        runs = calculate_album_runs(records)
        detection_s.append(time.perf_counter() - start)
        selected = runs[
            (runs["albumName"] == "Shared Album") & (runs["artistName"] == "Artist 0")
        ]
        if len(runs) != expected_runs or len(selected) != expected_selected:
            raise RuntimeError("Unexpected run counts in synthetic history")
        if run_heavy and not all(
            tracks == ["Track 0", "Track 1", "Track 2"] for tracks in runs["tracks"]
        ):
            raise RuntimeError("Unexpected tracks in synthetic runs")

        start = time.perf_counter()
        profile = render_album_profile(
            {"records": records}, json.dumps(["Shared Album", "Artist 0"])
        )
        profile_s.append(time.perf_counter() - start)
        # Serialisation is only for the check and is not included in the timing.
        text = json.dumps(profile, cls=PlotlyJSONEncoder)
        noun = "run" if expected_selected == 1 else "runs"
        if f"{expected_selected:,} observed {noun}" not in text:
            raise RuntimeError("Unexpected run count in synthetic profile")
    return {
        "records": size,
        "pattern": "triples" if run_heavy else "interrupted",
        "all_album_runs": expected_runs,
        "selected_album_runs": expected_selected,
        "input_frame_bytes_deep": int(
            records.memory_usage(index=True, deep=True).sum()
        ),
        "detection_seconds": detection_s,
        "profile_seconds": profile_s,
        "detection_median_seconds": statistics.median(detection_s),
        "profile_median_seconds": statistics.median(profile_s),
    }


def main() -> None:
    """Print results for deterministic synthetic histories, without disk data."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sizes", default="6000,30000", help="Comma-separated multiples of six"
    )
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    try:
        sizes = [int(value) for value in args.sizes.split(",")]
        if not sizes or any(size < 6 or size > 300_000 or size % 6 for size in sizes):
            raise ValueError
    except ValueError:
        parser.error("sizes must be multiples of six between 6 and 300000")
    if args.repeats < 1:
        parser.error("repeats must be positive")
    results = [
        measure(size, heavy, args.repeats) for size in sizes for heavy in (False, True)
    ]
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(
        json.dumps(
            {
                "platform": platform.platform(),
                "python": platform.python_version(),
                "pandas": pd.__version__,
                "repeats": args.repeats,
                "peak_process_rss_mib": peak
                / (1024**2 if sys.platform == "darwin" else 1024),
                "results": results,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
