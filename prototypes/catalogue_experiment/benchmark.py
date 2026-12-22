"""Bounded, synthetic-only comparison of the existing catalogue prototype."""

from __future__ import annotations

import json
import os
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import catalogue

RECORDS = 1000
INITIAL_TARGETS = 5
REFRESH_TARGETS = 10
LOOKUP_REPEATS = 100
STRATEGIES = ("song", "artist", "full")


def run_strategy(strategy: str) -> dict:
    """Measure one strategy in an isolated synthetic sandbox and process.

    :param strategy: Prototype retention strategy.
    :return: Aggregate measurements and synthetic source completeness.
    """
    if strategy not in STRATEGIES:
        raise ValueError("Invalid strategy")
    original_check = catalogue._check_limits
    peak_disk = 0
    source_bytes = 0

    def checked(path: Path, start: float) -> None:
        nonlocal peak_disk
        original_check(path, start)
        peak_disk = max(peak_disk, catalogue._disk_bytes(path))

    def phase(name: str, stage: Path) -> None:
        nonlocal peak_disk, source_bytes
        peak_disk = max(peak_disk, catalogue._disk_bytes(stage.parent))
        if name == "source":
            source_bytes = (stage / "generated.jsonl.gz").stat().st_size

    catalogue._check_limits = checked
    try:
        with tempfile.TemporaryDirectory(
            prefix="synthetic-benchmark-", dir=Path(__file__).parent
        ) as temp:
            path = Path(temp) / "sandbox"
            catalogue.create_sandbox(path)

            def timed_build(generation: int, targets: int, hook=phase) -> tuple:
                start = time.perf_counter()
                metadata = catalogue.build(
                    path,
                    generation=generation,
                    records=RECORDS,
                    strategy=strategy,
                    targets=targets,
                    _phase=hook,
                )
                return time.perf_counter() - start, metadata

            initial_s, initial = timed_build(1, INITIAL_TARGETS)
            initial_db = (path / "catalogue.sqlite3").stat().st_size
            target_s, target_refresh = timed_build(1, REFRESH_TARGETS)
            refresh_s, refresh = timed_build(2, REFRESH_TARGETS)
            assert initial["source_sha256"] == target_refresh["source_sha256"]
            assert initial["source_sha256"] != refresh["source_sha256"]
            assert all(
                int(item["scanned"]) == RECORDS
                for item in (initial, target_refresh, refresh)
            )

            samples = []
            counts = []
            # A selected pair, an unselected track of a selected artist, another
            # artist, and an absent pair reveal different retained scopes.
            for artist, track in ((0, 0), (0, 20), (10, 10), (99, 99)):
                times = []
                for _ in range(LOOKUP_REPEATS):
                    start = time.perf_counter()
                    _, rows = catalogue.lookup(
                        path, f"Synthetic artist {artist}", f"Synthetic track {track}"
                    )
                    times.append((time.perf_counter() - start) * 1000)
                samples.extend(times)
                counts.append(len(rows))

            before = (path / "catalogue.sqlite3").read_bytes()

            def fail_before_publish(name: str, stage: Path) -> None:
                phase(name, stage)
                if name == "before_publish":
                    raise RuntimeError("synthetic interruption")

            start = time.perf_counter()
            try:
                timed_build(3, REFRESH_TARGETS, fail_before_publish)
            except RuntimeError as exc:
                if str(exc) != "synthetic interruption":
                    raise
            else:
                raise AssertionError("Fault was not injected")
            failure_s = time.perf_counter() - start
            preserved = before == (path / "catalogue.sqlite3").read_bytes()
            if not preserved:
                raise AssertionError("Previous catalogue changed")
            retry_s, retry = timed_build(3, REFRESH_TARGETS)
            samples.sort()
            return {
                "strategy": strategy,
                "source_records": RECORDS,
                "initial_source_sha256": initial["source_sha256"],
                "new_source_sha256": refresh["source_sha256"],
                "initial_retained": int(initial["retained"]),
                "target_refresh_retained": int(target_refresh["retained"]),
                "new_source_retained": int(refresh["retained"]),
                "retry_scanned": int(retry["scanned"]),
                "source_bytes": source_bytes,
                "initial_database_bytes": initial_db,
                "final_database_bytes": (path / "catalogue.sqlite3").stat().st_size,
                "sampled_peak_sandbox_bytes": peak_disk,
                "process_peak_rss_bytes": catalogue._rss_bytes(),
                "initial_seconds": initial_s,
                "target_refresh_seconds": target_s,
                "new_source_refresh_seconds": refresh_s,
                "lookup_mean_ms": statistics.mean(samples),
                "lookup_p95_ms": samples[(95 * len(samples) + 99) // 100 - 1],
                "lookup_candidate_counts": counts,
                "interrupted_seconds": failure_s,
                "previous_bytes_preserved": preserved,
                "retry_seconds": retry_s,
            }
    finally:
        catalogue._check_limits = original_check


def main() -> None:
    """Run each strategy in a fresh interpreter and print synthetic aggregates.

    :return: None.
    """
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        print(json.dumps(run_strategy(sys.argv[2]), sort_keys=True))
        return
    if len(sys.argv) != 1:
        raise SystemExit("Usage: python3 benchmark.py")
    results = []
    for strategy in STRATEGIES:
        result = subprocess.run(
            [sys.executable, "-B", str(Path(__file__).resolve()), "--worker", strategy],
            check=True,
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
        results.append(json.loads(result.stdout))
    print(
        json.dumps(
            {
                "environment": {
                    "python": platform.python_version(),
                    "platform": platform.platform(),
                    "machine": platform.machine(),
                    "sqlite": sqlite3.sqlite_version,
                },
                "settings": {
                    "records": RECORDS,
                    "initial_targets": INITIAL_TARGETS,
                    "refresh_targets": REFRESH_TARGETS,
                    "lookup_repeats_per_key": LOOKUP_REPEATS,
                    "check_interval": catalogue.CHECK_INTERVAL,
                },
                "results": results,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
