"""Bounded synthetic streaming and artist-index-plus-stream experiments."""

from __future__ import annotations

import gzip
import hashlib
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
from typing import Callable

import catalogue

RECORDS = 1000
INITIAL_TARGETS = 5
REFRESH_TARGETS = 10
LOOKUP_REPEATS = 3
INITIAL_GENERATION = 1
REFRESH_GENERATION = 2
KEYS = ((0, 0), (0, 20), (4, 4), (5, 5), (10, 10), (99, 99))
STRATEGIES = ("streaming", "hybrid")


def scan(
    path: Path,
    generation: int,
    records: int,
    keys: tuple[tuple[int, int], ...],
    *,
    _phase: Callable[[str, Path], None] | None = None,
) -> dict:
    """Generate and fully scan a synthetic source, returning ephemeral counts.

    :param path: Existing synthetic sandbox.
    :param generation: Synthetic source version.
    :param records: Number of synthetic releases.
    :param keys: Generated artist and track IDs to count in one scan.
    :param _phase: Optional measurement or fault-injection hook.
    :return: Counts and source information after validation of the entire stream.
    """
    if not 0 <= generation <= 1_000_000 or not 0 <= records <= catalogue.MAX_RECORDS:
        raise ValueError("Synthetic source parameters out of range")
    if len(keys) > catalogue.MAX_TARGETS:
        raise ValueError("Too many synthetic keys")
    catalogue._check_sandbox(path)
    start = time.monotonic()
    catalogue._check_limits(path, start)
    with catalogue._stage(path) as stage:
        source = stage / "generated.jsonl.gz"
        with source.open("xb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as zipped:
                for index in range(records):
                    zipped.write(
                        (
                            json.dumps(catalogue._record(index, generation)) + "\n"
                        ).encode()
                    )
                    if (index + 1) % catalogue.CHECK_INTERVAL == 0:
                        catalogue._check_limits(path, start)
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        catalogue._check_limits(path, start)
        if _phase:
            _phase("source", stage)
        counts = [0] * len(keys)
        key_positions: dict[tuple[int, int], list[int]] = {}
        for i, key in enumerate(keys):
            key_positions.setdefault(key, []).append(i)
        scanned = 0
        with gzip.open(source, "rt", encoding="utf-8") as stream:
            for line in stream:
                item = json.loads(line)
                if item != catalogue._record(scanned, generation):
                    raise ValueError("Corrupt or inconsistent synthetic source")
                key = (int(item["artist_id"]), scanned % 100)
                for i in key_positions.get(key, ()):
                    counts[i] += 1
                scanned += 1
                if scanned % catalogue.CHECK_INTERVAL == 0:
                    catalogue._check_limits(path, start)
        if scanned != records:
            raise ValueError("Synthetic source ended early")
        catalogue._check_limits(path, start)
        if _phase:
            _phase("before_return", stage)
        catalogue._check_limits(path, start)
        return {"counts": counts, "scanned": scanned, "source_sha256": digest}


def run_strategy(strategy: str) -> dict:
    """Measure an alternative in its own synthetic sandbox.

    :param strategy: Streaming or fixed-artist hybrid strategy.
    :return: Aggregate timings, scope, recovery and sampled resource usage.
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

    def fail(name: str, stage: Path) -> None:
        phase(name, stage)
        if name == ("before_return" if strategy == "streaming" else "before_publish"):
            raise RuntimeError("synthetic interruption")

    def target_keys(count: int) -> tuple[tuple[int, int], ...]:
        return tuple((i % 20, i % 100) for i in range(count))

    catalogue._check_limits = checked
    try:
        with tempfile.TemporaryDirectory(
            prefix="synthetic-alternatives-", dir=Path(__file__).parent
        ) as temp:
            path = Path(temp) / "sandbox"
            catalogue.create_sandbox(path)

            def operation(generation: int, targets: int, hook=phase) -> dict:
                if strategy == "streaming":
                    return scan(
                        path, generation, RECORDS, target_keys(targets), _phase=hook
                    )
                return catalogue.build(
                    path,
                    generation=generation,
                    records=RECORDS,
                    strategy="artist",
                    targets=INITIAL_TARGETS,
                    _phase=hook,
                )

            start = time.perf_counter()
            initial = operation(INITIAL_GENERATION, INITIAL_TARGETS)
            initial_s = time.perf_counter() - start
            active = path / "catalogue.sqlite3"
            initial_db = active.stat().st_size if active.exists() else 0
            start = time.perf_counter()
            if strategy == "streaming":
                target_refresh = operation(INITIAL_GENERATION, REFRESH_TARGETS)
                target_s = time.perf_counter() - start
                if target_refresh["source_sha256"] != initial["source_sha256"]:
                    raise ValueError(
                        "Target refresh source differs from initial source"
                    )
                if int(target_refresh["scanned"]) != RECORDS:
                    raise ValueError("Target refresh did not scan the complete source")
            else:
                # The fixed artist index is unchanged; new keys use fallback at lookup.
                target_s = None
            start = time.perf_counter()
            refresh = operation(REFRESH_GENERATION, REFRESH_TARGETS)
            refresh_s = time.perf_counter() - start
            if initial["source_sha256"] == refresh["source_sha256"]:
                raise ValueError("Refreshed source is identical to initial source")
            if int(initial["scanned"]) != RECORDS or int(refresh["scanned"]) != RECORDS:
                raise ValueError(
                    "Initial or refreshed source was not completely scanned"
                )

            samples = []
            counts = []
            per_key = []
            fallback_scans = 0
            for artist, track in KEYS:
                key_samples = []
                key_scans = 0
                for repeat in range(LOOKUP_REPEATS):
                    start = time.perf_counter()
                    rows = []
                    if strategy == "hybrid":
                        _, rows = catalogue.lookup(
                            path,
                            f"Synthetic artist {artist}",
                            f"Synthetic track {track}",
                        )
                    if strategy == "streaming" or not rows:
                        result = scan(
                            path,
                            REFRESH_GENERATION,
                            RECORDS,
                            ((artist, track),),
                            _phase=phase,
                        )
                        if result["source_sha256"] != refresh["source_sha256"]:
                            raise ValueError(
                                "Fallback source differs from refreshed source"
                            )
                        count = result["counts"][0]
                        fallback_scans += 1
                        key_scans += 1
                    else:
                        count = len(rows)
                    elapsed_ms = (time.perf_counter() - start) * 1000
                    samples.append(elapsed_ms)
                    key_samples.append(elapsed_ms)
                    if repeat == 0:
                        counts.append(count)
                key_samples.sort()
                per_key.append(
                    {
                        "artist_id": artist,
                        "track_id": track,
                        "candidate_count": count,
                        "full_scans": key_scans,
                        "mean_ms": statistics.mean(key_samples),
                        "p95_ms": key_samples[(95 * len(key_samples) + 99) // 100 - 1],
                    }
                )

            before = active.read_bytes() if active.exists() else None
            start = time.perf_counter()
            try:
                operation(REFRESH_GENERATION + 1, REFRESH_TARGETS, fail)
            except RuntimeError as exc:
                if str(exc) != "synthetic interruption":
                    raise
            else:
                raise AssertionError("Fault was not injected")
            failure_s = time.perf_counter() - start
            preserved = (active.read_bytes() if active.exists() else None) == before
            if not preserved:
                raise AssertionError("Previous state changed")
            start = time.perf_counter()
            retry = operation(REFRESH_GENERATION + 1, REFRESH_TARGETS)
            retry_s = time.perf_counter() - start
            samples.sort()
            return {
                "strategy": strategy,
                "source_records": RECORDS,
                "initial_source_sha256": initial["source_sha256"],
                "new_source_sha256": refresh["source_sha256"],
                "initial_scanned": int(initial["scanned"]),
                "new_source_scanned": int(refresh["scanned"]),
                "initial_retained": int(initial.get("retained", 0)),
                "new_source_retained": int(refresh.get("retained", 0)),
                "initial_database_bytes": initial_db,
                "final_database_bytes": active.stat().st_size if active.exists() else 0,
                "source_bytes": source_bytes,
                "sampled_peak_sandbox_bytes": peak_disk,
                "process_peak_rss_bytes": catalogue._rss_bytes(),
                "initial_seconds": initial_s,
                "target_refresh_seconds": target_s,
                "new_source_refresh_seconds": refresh_s,
                "lookup_mean_ms": statistics.mean(samples),
                "lookup_p95_ms": samples[(95 * len(samples) + 99) // 100 - 1],
                "lookup_candidate_counts": counts,
                "lookup_per_key": per_key,
                "lookup_full_scans": fallback_scans,
                "interrupted_seconds": failure_s,
                "previous_state_preserved": preserved,
                "retry_scanned": int(retry["scanned"]),
                "retry_seconds": retry_s,
            }
    finally:
        catalogue._check_limits = original_check


def main() -> None:
    """Run each alternative in a separate process and print aggregates.

    :return: None.
    """
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        print(json.dumps(run_strategy(sys.argv[2]), sort_keys=True))
        return
    if len(sys.argv) != 1:
        raise SystemExit("Usage: python3 alternatives.py")
    results = []
    for strategy in STRATEGIES:
        result = subprocess.run(
            [sys.executable, "-B", str(Path(__file__).resolve()), "--worker", strategy],
            check=True,
            capture_output=True,
            text=True,
            timeout=180,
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
                    "initial_generation": INITIAL_GENERATION,
                    "refresh_generation": REFRESH_GENERATION,
                    "lookup_repeats_per_key": LOOKUP_REPEATS,
                    "check_interval": catalogue.CHECK_INTERVAL,
                    "max_seconds_per_operation": catalogue.MAX_SECONDS,
                    "max_rss_bytes": catalogue.MAX_RSS,
                    "max_sandbox_bytes": catalogue.MAX_DISK,
                    "max_database_bytes": catalogue.MAX_DATABASE,
                    "worker_timeout_seconds": 180,
                },
                "results": results,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
