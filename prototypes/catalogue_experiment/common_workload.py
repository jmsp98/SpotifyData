"""Common bounded synthetic workload; not a real catalogue benchmark."""

from __future__ import annotations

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

import alternatives
import catalogue

STRATEGIES = ("song", "artist", "full", "hybrid", "streaming")
RECORDS = 1000
INITIAL_TARGETS = 5
REFRESH_TARGETS = 10
KEYS = ((0, 0), (0, 20), (4, 4), (5, 5), (10, 10), (0, 1), (99, 99))
LOOKUP_REPEATS = 3
WORKER_TIMEOUT = 180
TRIALS = 3


def run_strategy(strategy: str) -> dict:
    """Run the same synthetic lifecycle in one isolated worker.

    :param strategy: One of the five synthetic strategies.
    :return: Aggregate timings, scope, recovery and sampled resource usage.
    """
    if strategy not in STRATEGIES:
        raise ValueError("Invalid strategy")
    original_check = catalogue._check_limits
    original_disk_bytes = catalogue._disk_bytes
    peak_disk = 0
    disk_walks = 0
    phase_walks = 0
    phase_walk_seconds = 0.0
    limit_checks = 0
    limit_check_seconds = 0.0
    source_sizes: dict[str, int] = {}

    def measured_disk(path: Path) -> int:
        nonlocal peak_disk, disk_walks
        size = original_disk_bytes(path)
        disk_walks += 1
        peak_disk = max(peak_disk, size)
        return size

    def checked(path: Path, start: float) -> None:
        nonlocal limit_checks, limit_check_seconds
        started = time.perf_counter()
        try:
            original_check(path, start)
        finally:
            limit_checks += 1
            limit_check_seconds += time.perf_counter() - started

    def phase(name: str, stage: Path) -> None:
        nonlocal phase_walks, phase_walk_seconds
        started = time.perf_counter()
        try:
            measured_disk(stage.parent)
        finally:
            phase_walks += 1
            phase_walk_seconds += time.perf_counter() - started
        if name == "source":
            source_sizes["latest"] = (stage / "generated.jsonl.gz").stat().st_size

    def fail(name: str, stage: Path) -> None:
        phase(name, stage)
        if name == ("before_return" if strategy == "streaming" else "before_publish"):
            raise RuntimeError("synthetic interruption")

    catalogue._check_limits = checked
    catalogue._disk_bytes = measured_disk
    try:
        with tempfile.TemporaryDirectory(
            prefix="common-workload-", dir=Path(__file__).parent
        ) as temp:
            print(
                f"{strategy}: temporary directory: {temp}", file=sys.stderr, flush=True
            )
            path = Path(temp) / "sandbox"
            catalogue.create_sandbox(path)
            active = path / "catalogue.sqlite3"

            def operation(generation: int, targets: int, hook=phase) -> dict:
                if strategy == "streaming":
                    keys = tuple((i % 20, i % 100) for i in range(targets))
                    return alternatives.scan(
                        path, generation, RECORDS, keys, _phase=hook
                    )
                return catalogue.build(
                    path,
                    generation=generation,
                    records=RECORDS,
                    strategy="artist" if strategy == "hybrid" else strategy,
                    targets=INITIAL_TARGETS if strategy == "hybrid" else targets,
                    _phase=hook,
                )

            def timed(generation: int, targets: int, hook=phase) -> tuple[float, dict]:
                print(
                    f"{strategy}: starting generation {generation}, targets {targets}",
                    file=sys.stderr,
                    flush=True,
                )
                start = time.perf_counter()
                result = operation(generation, targets, hook)
                return time.perf_counter() - start, result

            initial_s, initial = timed(1, INITIAL_TARGETS)
            initial_source_bytes = source_sizes["latest"]
            initial_db = active.stat().st_size if active.exists() else 0
            if strategy in ("full", "hybrid"):
                target_s, target_refresh = None, None
            else:
                target_s, target_refresh = timed(1, REFRESH_TARGETS)
                if target_refresh["source_sha256"] != initial["source_sha256"]:
                    raise ValueError("Target refresh source differs")
                if int(target_refresh["scanned"]) != RECORDS:
                    raise ValueError("Incomplete target refresh")
            refresh_s, refresh = timed(2, REFRESH_TARGETS)
            refresh_source_bytes = source_sizes["latest"]
            if initial["source_sha256"] == refresh["source_sha256"]:
                raise ValueError("Refreshed source is identical")
            if any(int(item["scanned"]) != RECORDS for item in (initial, refresh)):
                raise ValueError("Incomplete synthetic source")

            per_key = []
            for artist, track in KEYS:
                print(
                    f"{strategy}: lookup ({artist}, {track})",
                    file=sys.stderr,
                    flush=True,
                )
                monitored_samples = []
                scoped_samples = []
                counts = []
                scans = 0
                checks_before = limit_checks
                check_seconds_before = limit_check_seconds
                for _ in range(LOOKUP_REPEATS):
                    start = time.perf_counter()
                    lookup_start = time.monotonic()
                    checked(path, lookup_start)
                    scoped_start = time.perf_counter()
                    rows = []
                    if strategy != "streaming":
                        _, rows = catalogue.lookup(
                            path,
                            f"Synthetic artist {artist}",
                            f"Synthetic track {track}",
                        )
                    if strategy == "streaming" or (strategy == "hybrid" and not rows):
                        result = alternatives.scan(
                            path, 2, RECORDS, ((artist, track),), _phase=phase
                        )
                        if (
                            result["source_sha256"] != refresh["source_sha256"]
                            or result["scanned"] != RECORDS
                        ):
                            raise ValueError("Incomplete or inconsistent lookup source")
                        counts.append(result["counts"][0])
                        scans += 1
                    else:
                        counts.append(len(rows))
                    scoped_samples.append((time.perf_counter() - scoped_start) * 1000)
                    checked(path, lookup_start)
                    monitored_samples.append((time.perf_counter() - start) * 1000)
                if len(set(counts)) != 1:
                    raise ValueError("Inconsistent lookup counts")
                per_key.append(
                    {
                        "artist_id": artist,
                        "track_id": track,
                        "candidate_count": counts[0],
                        "full_scans": scans,
                        "limit_checks": limit_checks - checks_before,
                        "limit_check_seconds": limit_check_seconds
                        - check_seconds_before,
                        "monitored_elapsed_samples_ms": monitored_samples,
                        "lookup_scoped_samples_ms": scoped_samples,
                    }
                )

            before = active.read_bytes() if active.exists() else None
            print(f"{strategy}: injecting interruption", file=sys.stderr, flush=True)
            start = time.perf_counter()
            try:
                operation(3, REFRESH_TARGETS, fail)
            except RuntimeError as exc:
                if str(exc) != "synthetic interruption":
                    raise
            else:
                raise AssertionError("Fault was not injected")
            interrupted_s = time.perf_counter() - start
            preserved = (active.read_bytes() if active.exists() else None) == before
            if not preserved:
                raise AssertionError("Previous state changed")
            retry_s, retry = timed(3, REFRESH_TARGETS)
            if int(retry["scanned"]) != RECORDS:
                raise ValueError("Incomplete retry")
            return {
                "strategy": strategy,
                "initial_source_sha256": initial["source_sha256"],
                "refresh_source_sha256": refresh["source_sha256"],
                "retry_source_sha256": retry["source_sha256"],
                "initial_source_bytes": initial_source_bytes,
                "refresh_source_bytes": refresh_source_bytes,
                "initial_scanned": int(initial["scanned"]),
                "initial_retained": int(initial.get("retained", 0)),
                "target_refresh_scanned": (
                    int(target_refresh["scanned"]) if target_refresh else 0
                ),
                "target_refresh_retained": (
                    int(target_refresh.get("retained", 0)) if target_refresh else None
                ),
                "refresh_scanned": int(refresh["scanned"]),
                "refresh_retained": int(refresh.get("retained", 0)),
                "retry_scanned": int(retry["scanned"]),
                "initial_database_bytes": initial_db,
                "final_database_bytes": active.stat().st_size if active.exists() else 0,
                "sampled_peak_sandbox_bytes": peak_disk,
                "process_peak_rss_bytes": catalogue._rss_bytes(),
                "monitoring": {
                    "limit_checks": limit_checks,
                    "disk_walks": disk_walks,
                    "limit_check_seconds": limit_check_seconds,
                    "phase_walks": phase_walks,
                    "phase_walk_seconds": phase_walk_seconds,
                },
                "initial_seconds": initial_s,
                "target_refresh_seconds": target_s,
                "source_refresh_seconds": refresh_s,
                "lookup_per_key": per_key,
                "interrupted_seconds": interrupted_s,
                "previous_state_preserved": preserved,
                "preservation_scope": (
                    "no published catalogue exists"
                    if strategy == "streaming"
                    else "previous catalogue bytes unchanged before publication"
                ),
                "retry_seconds": retry_s,
            }
    finally:
        catalogue._check_limits = original_check
        catalogue._disk_bytes = original_disk_bytes


def _worker(strategy: str) -> dict:
    """Run one worker, preserving diagnostics on failure or timeout."""
    try:
        result = subprocess.run(
            [sys.executable, "-B", str(Path(__file__).resolve()), "--worker", strategy],
            check=False,
            capture_output=True,
            text=True,
            timeout=WORKER_TIMEOUT,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
    except subprocess.TimeoutExpired as exc:
        # TimeoutExpired output can be bytes even when text=True.
        stderr = exc.stderr or b""
        stdout = exc.stdout or b""
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", errors="replace")
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", errors="replace")
        raise RuntimeError(
            f"{strategy} worker timed out after {WORKER_TIMEOUT}s; "
            f"partial stderr:\n{stderr}\npartial stdout:\n{stdout}"
        ) from exc
    if result.returncode:
        raise RuntimeError(
            f"{strategy} worker exited with status {result.returncode}; "
            f"stderr:\n{result.stderr}\nstdout:\n{result.stdout}"
        )
    try:
        return json.loads(result.stdout)
    except (ValueError, TypeError) as exc:
        raise RuntimeError(
            f"{strategy} worker returned invalid JSON; "
            f"stderr:\n{result.stderr}\nstdout:\n{result.stdout}"
        ) from exc


def main() -> None:
    """Run isolated workers and print synthetic aggregate results.

    :return: None.
    """
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        print(json.dumps(run_strategy(sys.argv[2]), sort_keys=True))
        return
    if len(sys.argv) != 1:
        raise SystemExit("Usage: python3 common_workload.py")
    trials = []
    results = []
    for trial in range(TRIALS):
        offset = trial % len(STRATEGIES)
        order = STRATEGIES[offset:] + STRATEGIES[:offset]
        trial_results = [_worker(strategy) for strategy in order]
        trials.append({"trial": trial + 1, "order": order, "results": trial_results})
        results.extend(trial_results)
    for field in (
        "initial_source_sha256",
        "refresh_source_sha256",
        "retry_source_sha256",
    ):
        if len({result[field] for result in results}) != 1:
            raise ValueError(f"Strategies used different synthetic sources: {field}")
    for trial in trials:
        complete_counts = []
        for result in trial["results"]:
            if result["strategy"] in ("full", "hybrid", "streaming"):
                complete_counts.append(
                    [
                        (item["artist_id"], item["track_id"], item["candidate_count"])
                        for item in result["lookup_per_key"]
                    ]
                )
        if any(counts != complete_counts[0] for counts in complete_counts[1:]):
            raise ValueError("Inconsistent complete-source lookup counts")
    comparison = {}
    for strategy in STRATEGIES:
        runs = [result for result in results if result["strategy"] == strategy]
        comparison[strategy] = {}
        for field in (
            "initial_seconds",
            "target_refresh_seconds",
            "source_refresh_seconds",
            "retry_seconds",
        ):
            samples = [run[field] for run in runs]
            if all(sample is None for sample in samples):
                comparison[strategy][field] = None
            elif any(sample is None for sample in samples):
                raise ValueError(f"Inconsistent applicability: {strategy} {field}")
            else:
                comparison[strategy][field] = {
                    "samples": samples,
                    "median": statistics.median(samples),
                    "min": min(samples),
                    "max": max(samples),
                }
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
                    "trials": TRIALS,
                    "records": RECORDS,
                    "initial_targets": INITIAL_TARGETS,
                    "refresh_targets": REFRESH_TARGETS,
                    "generations": [1, 2, 3],
                    "lookup_keys": KEYS,
                    "lookup_repeats_per_key": LOOKUP_REPEATS,
                    "check_interval": catalogue.CHECK_INTERVAL,
                    "max_seconds_per_operation": catalogue.MAX_SECONDS,
                    "max_rss_bytes": catalogue.MAX_RSS,
                    "max_sandbox_bytes": catalogue.MAX_DISK,
                    "max_database_bytes": catalogue.MAX_DATABASE,
                    "worker_timeout_seconds": WORKER_TIMEOUT,
                },
                "scope": {
                    "synthetic_only": True,
                    "production_decision_supported": False,
                    "source_completeness": "generated stream only; gzip EOF validated",
                    "lookup_results": "indexed candidate rows versus ephemeral scan counts",
                    "timings": "monitored elapsed includes outer checks; lookup scoped excludes only outer checks; scans include internal checks, phase walks and regenerated source; not comparable production work",
                    "resources": "sampled apparent sandbox bytes and worker lifetime peak RSS; not hard limits",
                    "target_refresh_null": "no rebuild performed, not a measured zero-cost operation",
                },
                "source_sha256": {
                    name: hashlib.sha256(
                        (Path(__file__).parent / name).read_bytes()
                    ).hexdigest()
                    for name in (
                        "common_workload.py",
                        "catalogue.py",
                        "alternatives.py",
                    )
                },
                "trials": trials,
                "comparison": comparison,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
