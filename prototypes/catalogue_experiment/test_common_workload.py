"""Lightweight tests for the unified synthetic catalogue workload."""

import io
import json
import subprocess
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
                bad = dict(good, **{field: "different"})
                output = io.StringIO()
                with (
                    patch.object(workload.sys, "argv", ["common_workload.py"]),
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
        output = io.StringIO()
        with (
            patch.object(workload.sys, "argv", ["common_workload.py"]),
            patch.object(workload, "_worker", return_value=good),
            redirect_stdout(output),
        ):
            workload.main()
        self.assertEqual(len(json.loads(output.getvalue())["results"]), 5)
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


if __name__ == "__main__":
    unittest.main()
