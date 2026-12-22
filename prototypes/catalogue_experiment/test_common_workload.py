"""Lightweight tests for the unified synthetic catalogue workload."""

import io
import json
import subprocess
import sys
import time
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import catalogue
import common_workload as workload


class CommonWorkloadTest(unittest.TestCase):
    def test_strategies_share_source_and_workload(self) -> None:
        with (
            patch.object(workload, "RECORDS", 120),
            patch.object(workload, "LOOKUP_REPEATS", 1),
        ):
            results = {
                name: workload.run_strategy(name) for name in workload.STRATEGIES
            }

        for field in (
            "initial_source_sha256",
            "refresh_source_sha256",
            "retry_source_sha256",
        ):
            self.assertEqual(len({result[field] for result in results.values()}), 1)
        self.assertNotEqual(
            results["song"]["initial_source_sha256"],
            results["song"]["refresh_source_sha256"],
        )
        self.assertEqual(
            [results[name]["initial_retained"] for name in workload.STRATEGIES],
            [10, 30, 120, 30, 0],
        )
        self.assertEqual(
            [item["candidate_count"] for item in results["song"]["lookup_per_key"]],
            [2, 0, 2, 2, 0, 0, 0],
        )
        self.assertEqual(
            [item["candidate_count"] for item in results["artist"]["lookup_per_key"]],
            [2, 1, 2, 2, 0, 0, 0],
        )
        for name in ("full", "hybrid", "streaming"):
            self.assertEqual(
                [item["candidate_count"] for item in results[name]["lookup_per_key"]],
                [2, 1, 2, 2, 2, 0, 0],
            )
        self.assertEqual(
            [x["full_scans"] for x in results["hybrid"]["lookup_per_key"]],
            [0, 0, 0, 1, 1, 1, 1],
        )
        self.assertEqual(
            [x["full_scans"] for x in results["streaming"]["lookup_per_key"]], [1] * 7
        )
        for name, result in results.items():
            self.assertEqual(result["initial_scanned"], 120)
            self.assertEqual(result["refresh_scanned"], 120)
            self.assertEqual(result["retry_scanned"], 120)
            self.assertTrue(result["previous_state_preserved"])
            self.assertGreater(result["monitoring"]["limit_checks"], 0)
            self.assertGreater(result["monitoring"]["disk_walks"], 0)
            self.assertGreater(result["monitoring"]["phase_walks"], 0)
            self.assertGreaterEqual(result["monitoring"]["phase_walk_seconds"], 0)
            self.assertGreaterEqual(result["monitoring"]["limit_check_seconds"], 0)
            self.assertEqual(
                result["monitoring"]["limit_checks"]
                + result["monitoring"]["phase_walks"],
                result["monitoring"]["disk_walks"],
            )
            for item in result["lookup_per_key"]:
                self.assertEqual(len(item["monitored_elapsed_samples_ms"]), 1)
                self.assertEqual(len(item["lookup_scoped_samples_ms"]), 1)
                self.assertGreaterEqual(
                    item["monitored_elapsed_samples_ms"][0],
                    item["lookup_scoped_samples_ms"][0],
                )
                self.assertNotIn("mean_ms", item)
            self.assertGreaterEqual(
                result["sampled_peak_sandbox_bytes"], result["final_database_bytes"]
            )
            self.assertEqual(
                result["target_refresh_scanned"],
                0 if name in ("full", "hybrid") else 120,
            )
            self.assertEqual(
                result["target_refresh_seconds"] is None, name in ("full", "hybrid")
            )

    def test_sampled_limits_stop_work(self) -> None:
        for limit, value in (("MAX_DISK", 1), ("MAX_RSS", 1), ("MAX_SECONDS", -1)):
            with self.subTest(limit=limit), patch.object(catalogue, limit, value):
                with self.assertRaises(RuntimeError):
                    workload.run_strategy("song")

    def test_phase_sampling_observes_short_lived_staged_file(self) -> None:
        build = catalogue.build

        def with_phase_file(path: object, **kwargs: object) -> dict:
            hook = kwargs["_phase"]

            def phase(name: str, stage: object) -> None:
                if name == "before_publish":
                    temporary = stage / "catalogue.sqlite3-journal"
                    temporary.write_bytes(b"x" * 100_000)
                    try:
                        hook(name, stage)
                    finally:
                        temporary.unlink()
                else:
                    hook(name, stage)

            kwargs["_phase"] = phase
            return build(path, **kwargs)

        with (
            patch.object(workload, "RECORDS", 10),
            patch.object(workload, "LOOKUP_REPEATS", 1),
            patch.object(catalogue, "build", side_effect=with_phase_file),
        ):
            result = workload.run_strategy("song")
        self.assertGreaterEqual(result["sampled_peak_sandbox_bytes"], 100_000)

    def test_scoped_lookup_excludes_outer_limit_checks(self) -> None:
        check = catalogue._check_limits

        def delayed_check(path: object, start: float) -> None:
            time.sleep(0.01)
            check(path, start)

        with (
            patch.object(workload, "RECORDS", 10),
            patch.object(workload, "LOOKUP_REPEATS", 1),
            patch.object(workload, "KEYS", ((0, 0),)),
            patch.object(catalogue, "_check_limits", side_effect=delayed_check),
        ):
            item = workload.run_strategy("full")["lookup_per_key"][0]
        self.assertGreaterEqual(
            item["monitored_elapsed_samples_ms"][0]
            - item["lookup_scoped_samples_ms"][0],
            15,
        )

    def test_invalid_strategy_rejected(self) -> None:
        with self.assertRaises(ValueError):
            workload.run_strategy("other")

    def test_worker_failure_and_timeout_keep_diagnostics(self) -> None:
        cases = (
            (
                subprocess.CompletedProcess(
                    [], 7, "partial output", "worker traceback"
                ),
                "status 7",
            ),
            (
                subprocess.TimeoutExpired(
                    "worker",
                    180,
                    output=b"partial output",
                    stderr=b"temporary directory: /tmp/example",
                ),
                "timed out",
            ),
            (
                subprocess.CompletedProcess([], 0, "not JSON", "worker log"),
                "invalid JSON",
            ),
        )
        for outcome, message in cases:
            with self.subTest(message=message):
                kwargs = (
                    {"side_effect": outcome}
                    if isinstance(outcome, Exception)
                    else {"return_value": outcome}
                )
                with patch.object(workload.subprocess, "run", **kwargs):
                    with self.assertRaises(RuntimeError) as error:
                        workload._worker("hybrid")
                text = str(error.exception)
                self.assertIn("hybrid", text)
                self.assertIn(message, text)
                self.assertIn(
                    "partial output" if message != "invalid JSON" else "not JSON", text
                )
                self.assertIn(
                    (
                        "temporary directory: /tmp/example"
                        if message == "timed out"
                        else "worker"
                    ),
                    text,
                )

    def test_real_worker_entry_point_with_small_fixture(self) -> None:
        run = subprocess.run

        def small_worker(
            args: list[str], **kwargs: object
        ) -> subprocess.CompletedProcess:
            script = (
                "import common_workload as w; "
                "w.RECORDS = 120; w.LOOKUP_REPEATS = 1; "
                "w.sys.argv = ['common_workload.py', '--worker', 'hybrid']; w.main()"
            )
            return run([sys.executable, "-B", "-c", script], **kwargs)

        with patch.object(workload.subprocess, "run", side_effect=small_worker):
            result = workload._worker("hybrid")
        self.assertEqual(result["strategy"], "hybrid")
        self.assertEqual(result["refresh_scanned"], 120)
        self.assertTrue(result["previous_state_preserved"])
        self.assertEqual(
            [item["candidate_count"] for item in result["lookup_per_key"]],
            [2, 1, 2, 2, 2, 0, 0],
        )

    def test_real_worker_failure_and_timeout_diagnostics(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "Invalid strategy"):
            workload._worker("invalid")

        run = subprocess.run

        def sleeping_worker(
            args: list[str], **kwargs: object
        ) -> subprocess.CompletedProcess:
            script = (
                "import sys, time; "
                "print('worker started', file=sys.stderr, flush=True); time.sleep(10)"
            )
            return run([sys.executable, "-B", "-u", "-c", script], **kwargs)

        with (
            patch.object(workload, "WORKER_TIMEOUT", 0.5),
            patch.object(workload.subprocess, "run", side_effect=sleeping_worker),
            self.assertRaises(RuntimeError) as error,
        ):
            workload._worker("hybrid")
        self.assertIn("timed out", str(error.exception))
        self.assertIn("worker started", str(error.exception))

    def test_negative_controls_are_absent_for_distinct_reasons(self) -> None:
        with (
            patch.object(workload, "RECORDS", 120),
            patch.object(workload, "LOOKUP_REPEATS", 1),
        ):
            result = workload.run_strategy("full")
        counts = {
            (item["artist_id"], item["track_id"]): item["candidate_count"]
            for item in result["lookup_per_key"]
        }
        self.assertGreater(counts[(0, 0)], 0)
        self.assertEqual(counts[(0, 1)], 0)
        self.assertEqual(counts[(99, 99)], 0)
        self.assertEqual(catalogue._record(1, 2)["track"], "Synthetic track 1")
        self.assertNotIn(99, {catalogue._record(i, 2)["artist_id"] for i in range(120)})

    def test_parent_rejects_mismatched_digests_without_report(self) -> None:
        for field in (
            "initial_source_sha256",
            "refresh_source_sha256",
            "retry_source_sha256",
        ):
            with self.subTest(field=field):
                good = {
                    key: "same"
                    for key in (
                        "initial_source_sha256",
                        "refresh_source_sha256",
                        "retry_source_sha256",
                    )
                }
                good.update(
                    strategy="song",
                    initial_seconds=1.0,
                    target_refresh_seconds=1.0,
                    source_refresh_seconds=1.0,
                    retry_seconds=1.0,
                    lookup_per_key=[],
                )
                bad = dict(good, **{field: "different"})
                output = io.StringIO()
                with (
                    patch.object(workload.sys, "argv", ["common_workload.py"]),
                    patch.object(workload, "TRIALS", 1),
                    patch.object(workload, "_worker", side_effect=[good] * 4 + [bad]),
                    redirect_stdout(output),
                ):
                    with self.assertRaisesRegex(ValueError, field):
                        workload.main()
                self.assertEqual(output.getvalue(), "")

    def test_parent_success_and_failure_do_not_emit_partial_json(self) -> None:
        good = {
            key: "same"
            for key in (
                "initial_source_sha256",
                "refresh_source_sha256",
                "retry_source_sha256",
            )
        }
        good.update(
            strategy="song",
            initial_seconds=1.0,
            target_refresh_seconds=1.0,
            source_refresh_seconds=1.0,
            retry_seconds=1.0,
            lookup_per_key=[],
        )
        output = io.StringIO()
        with (
            patch.object(workload.sys, "argv", ["common_workload.py"]),
            patch.object(workload, "TRIALS", 1),
            patch.object(
                workload, "_worker", side_effect=lambda name: dict(good, strategy=name)
            ),
            redirect_stdout(output),
        ):
            workload.main()
        self.assertEqual(len(json.loads(output.getvalue())["trials"][0]["results"]), 5)
        output = io.StringIO()
        with (
            patch.object(workload.sys, "argv", ["common_workload.py"]),
            patch.object(
                workload, "_worker", side_effect=[good, RuntimeError("worker failed")]
            ),
            redirect_stdout(output),
        ):
            with self.assertRaisesRegex(RuntimeError, "worker failed"):
                workload.main()
        self.assertEqual(output.getvalue(), "")

    def test_trials_rotate_order_and_report_unrounded_samples(self) -> None:
        calls = []

        def worker(name: str) -> dict:
            calls.append(name)
            return {
                "strategy": name,
                "initial_source_sha256": "a",
                "refresh_source_sha256": "b",
                "retry_source_sha256": "c",
                "initial_seconds": float(len(calls)),
                "target_refresh_seconds": None,
                "source_refresh_seconds": 1.0,
                "retry_seconds": 1.0,
                "lookup_per_key": [],
            }

        output = io.StringIO()
        with (
            patch.object(workload.sys, "argv", ["common_workload.py"]),
            patch.object(workload, "TRIALS", 2),
            patch.object(workload, "_worker", side_effect=worker),
            redirect_stdout(output),
        ):
            workload.main()
        report = json.loads(output.getvalue())
        self.assertEqual(
            calls, list(workload.STRATEGIES) + list(workload.STRATEGIES[1:]) + ["song"]
        )
        self.assertEqual(
            report["comparison"]["song"]["initial_seconds"]["samples"], [1.0, 10.0]
        )
        self.assertEqual(report["comparison"]["song"]["initial_seconds"]["median"], 5.5)
        self.assertIsNone(report["comparison"]["song"]["target_refresh_seconds"])

    def test_inconsistent_complete_lookup_counts_prevent_report(self) -> None:
        def worker(name: str) -> dict:
            return {
                "strategy": name,
                "initial_source_sha256": "a",
                "refresh_source_sha256": "b",
                "retry_source_sha256": "c",
                "lookup_per_key": [
                    {
                        "artist_id": 0,
                        "track_id": 0,
                        "candidate_count": 2 if name == "full" else 1,
                    }
                ],
            }

        output = io.StringIO()
        with (
            patch.object(workload.sys, "argv", ["common_workload.py"]),
            patch.object(workload, "TRIALS", 1),
            patch.object(workload, "_worker", side_effect=worker),
            redirect_stdout(output),
        ):
            with self.assertRaisesRegex(ValueError, "lookup counts"):
                workload.main()
        self.assertEqual(output.getvalue(), "")

    def test_repeated_report_with_small_in_process_strategies(self) -> None:
        output = io.StringIO()
        with (
            patch.object(workload.sys, "argv", ["common_workload.py"]),
            patch.object(workload, "TRIALS", 2),
            patch.object(workload, "RECORDS", 120),
            patch.object(workload, "LOOKUP_REPEATS", 1),
            patch.object(workload, "_worker", side_effect=workload.run_strategy),
            redirect_stdout(output),
        ):
            workload.main()
        report = json.loads(output.getvalue())
        self.assertEqual(len(report["trials"]), 2)
        self.assertEqual(report["settings"]["records"], 120)
        self.assertFalse(report["scope"]["production_decision_supported"])
        self.assertEqual(
            len(report["comparison"]["full"]["initial_seconds"]["samples"]), 2
        )
        self.assertIsNone(report["comparison"]["hybrid"]["target_refresh_seconds"])
        self.assertEqual(
            set(report["source_sha256"]),
            {"common_workload.py", "catalogue.py", "alternatives.py"},
        )


if __name__ == "__main__":
    unittest.main()
