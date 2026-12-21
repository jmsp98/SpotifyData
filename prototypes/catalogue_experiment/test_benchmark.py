"""Focused tests for the synthetic catalogue measurement harness."""

import unittest

import benchmark


class BenchmarkTest(unittest.TestCase):
    def test_comparison_scopes_and_refresh(self) -> None:
        results = {name: benchmark.run_strategy(name) for name in benchmark.STRATEGIES}
        self.assertEqual(
            [results[name]["initial_retained"] for name in benchmark.STRATEGIES],
            [50, 250, 1000],
        )
        self.assertEqual(
            [results[name]["target_refresh_retained"] for name in benchmark.STRATEGIES],
            [100, 500, 1000],
        )
        self.assertEqual(results["song"]["lookup_candidate_counts"], [10, 0, 0, 0])
        self.assertEqual(results["artist"]["lookup_candidate_counts"], [10, 10, 0, 0])
        self.assertEqual(results["full"]["lookup_candidate_counts"], [10, 10, 10, 0])
        for result in results.values():
            self.assertTrue(result["previous_bytes_preserved"])
            self.assertEqual(result["retry_scanned"], benchmark.RECORDS)
            self.assertGreaterEqual(
                result["sampled_peak_sandbox_bytes"], result["final_database_bytes"]
            )

    def test_invalid_strategy_rejected(self) -> None:
        with self.assertRaises(ValueError):
            benchmark.run_strategy("unknown")


if __name__ == "__main__":
    unittest.main()
