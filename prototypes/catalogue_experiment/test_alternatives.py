"""Focused tests for synthetic streaming and hybrid alternatives."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import alternatives
import catalogue


class AlternativesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "sandbox"
        catalogue.create_sandbox(self.path)

    def test_scan_matches_full_index_and_fully_consumes_source(self) -> None:
        keys = ((0, 0), (0, 20), (10, 10), (99, 99))
        result = alternatives.scan(self.path, 1, 120, keys)
        metadata = catalogue.build(
            self.path, generation=1, records=120, strategy="full", targets=0
        )
        expected = [
            len(
                catalogue.lookup(
                    self.path, f"Synthetic artist {a}", f"Synthetic track {t}"
                )[1]
            )
            for a, t in keys
        ]
        self.assertEqual(result["counts"], expected)
        self.assertEqual(result["scanned"], 120)
        self.assertEqual(result["source_sha256"], metadata["source_sha256"])

    def test_scan_preserves_order_and_duplicate_targets(self) -> None:
        result = alternatives.scan(self.path, 1, 120, ((0, 0), (99, 99), (0, 0)))
        self.assertEqual(result["counts"], [2, 0, 2])

    def test_corruption_and_interruption_return_no_partial_results(self) -> None:
        def corrupt(phase: str, stage: Path) -> None:
            if phase == "source":
                source = stage / "generated.jsonl.gz"
                source.write_bytes(source.read_bytes()[:-4])

        with self.assertRaises((EOFError, OSError, ValueError)):
            alternatives.scan(self.path, 1, 120, ((0, 0),), _phase=corrupt)

        def interrupt(phase: str, stage: Path) -> None:
            if phase == "before_return":
                raise RuntimeError("stop")

        with self.assertRaisesRegex(RuntimeError, "stop"):
            alternatives.scan(self.path, 1, 120, ((0, 0),), _phase=interrupt)
        self.assertEqual(list(self.path.glob("incomplete-*")), [])
        self.assertFalse((self.path / "catalogue.sqlite3").exists())

    def test_limits_stop_scans_without_affecting_previous_index(self) -> None:
        catalogue.build(
            self.path, generation=1, records=120, strategy="artist", targets=5
        )
        active = self.path / "catalogue.sqlite3"
        before = active.read_bytes()
        for name, value in (("MAX_DISK", 1), ("MAX_RSS", 1), ("MAX_SECONDS", -1)):
            with patch.object(catalogue, name, value):
                with self.assertRaises(RuntimeError):
                    alternatives.scan(self.path, 2, 120, ((0, 0),))
            self.assertEqual(active.read_bytes(), before)
        with self.assertRaises(ValueError):
            alternatives.scan(self.path, 1, 1001, ())
        with self.assertRaises(ValueError):
            alternatives.scan(self.path, 1, 1, ((0, 0),) * 101)

    def test_comparison_counts_refresh_and_fallback(self) -> None:
        with (
            patch.object(alternatives, "RECORDS", 120),
            patch.object(alternatives, "LOOKUP_REPEATS", 1),
        ):
            results = {
                name: alternatives.run_strategy(name)
                for name in alternatives.STRATEGIES
            }
        for result in results.values():
            self.assertEqual(result["lookup_candidate_counts"], [2, 1, 2, 2, 2, 0])
            self.assertEqual(
                [item["candidate_count"] for item in result["lookup_per_key"]],
                [2, 1, 2, 2, 2, 0],
            )
            self.assertEqual(result["initial_scanned"], 120)
            self.assertEqual(result["new_source_scanned"], 120)
            self.assertEqual(result["retry_scanned"], 120)
            self.assertTrue(result["previous_state_preserved"])
        self.assertEqual(results["streaming"]["lookup_full_scans"], 6)
        self.assertEqual(results["hybrid"]["lookup_full_scans"], 3)
        self.assertEqual(
            [item["full_scans"] for item in results["hybrid"]["lookup_per_key"]],
            [0, 0, 0, 1, 1, 1],
        )
        self.assertEqual(results["hybrid"]["initial_retained"], 30)
        self.assertEqual(results["hybrid"]["new_source_retained"], 30)
        self.assertEqual(results["streaming"]["initial_database_bytes"], 0)
        self.assertGreater(results["hybrid"]["initial_database_bytes"], 0)
        self.assertIsNone(results["hybrid"]["target_refresh_seconds"])

    def test_hybrid_retains_five_distinct_artists_on_each_build(self) -> None:
        build = catalogue.build
        seen = []

        def capture(path: Path, **kwargs: object) -> dict:
            result = build(path, **kwargs)
            with catalogue.sqlite3.connect(path / "catalogue.sqlite3") as db:
                artists = {
                    row[0]
                    for row in db.execute("SELECT DISTINCT artist_id FROM releases")
                }
            seen.append((kwargs["targets"], artists))
            return result

        with (
            patch.object(alternatives, "RECORDS", 120),
            patch.object(alternatives, "LOOKUP_REPEATS", 1),
            patch.object(catalogue, "build", side_effect=capture),
        ):
            alternatives.run_strategy("hybrid")
        self.assertEqual(seen, [(5, {0, 1, 2, 3, 4})] * 3)

    def test_refresh_generation_drives_fallback(self) -> None:
        with (
            patch.object(alternatives, "RECORDS", 120),
            patch.object(alternatives, "LOOKUP_REPEATS", 1),
            patch.object(alternatives, "REFRESH_GENERATION", 7),
        ):
            result = alternatives.run_strategy("hybrid")
        self.assertEqual(result["lookup_full_scans"], 3)

    def test_source_checks_raise_explicit_errors(self) -> None:
        scan = alternatives.scan
        cases = (
            (2, "source_sha256", "wrong", "Target refresh source"),
            (2, "scanned", 119, "Target refresh did not scan"),
            (3, "source_sha256", "initial", "Refreshed source is identical"),
            (3, "scanned", 119, "not completely scanned"),
        )
        for call, field, value, message in cases:
            with self.subTest(message=message):
                results = []

                def inconsistent(*args: object, **kwargs: object) -> dict:
                    result = scan(*args, **kwargs)
                    results.append(result.copy())
                    if len(results) == call:
                        result[field] = (
                            results[0][field] if value == "initial" else value
                        )
                    return result

                with (
                    patch.object(alternatives, "RECORDS", 120),
                    patch.object(alternatives, "scan", side_effect=inconsistent),
                ):
                    with self.assertRaisesRegex(ValueError, message):
                        alternatives.run_strategy("streaming")

    def test_invalid_strategy_rejected(self) -> None:
        with self.assertRaises(ValueError):
            alternatives.run_strategy("unknown")


if __name__ == "__main__":
    unittest.main()
