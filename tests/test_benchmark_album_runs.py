"""Synthetic workload contracts for the album-run microbenchmark."""

import pytest

from scripts.benchmark_album_runs import measure, synthetic_records
from src.pipeline.album_runs import calculate_album_runs


def test_workloads_exercise_interruptions_and_composite_identity() -> None:
    """Triples contain three distinct tracks and alternate between artists."""
    interrupted = synthetic_records(12, False)
    triples = synthetic_records(12, True)
    assert calculate_album_runs(interrupted).empty
    runs = calculate_album_runs(triples)
    assert runs["artistName"].tolist() == ["Artist 0", "Artist 1"] * 2
    assert runs["tracks"].tolist() == [["Track 0", "Track 1", "Track 2"]] * 4
    assert measure(12, True, 1)["selected_album_runs"] == 2


@pytest.mark.parametrize("size", [0, 1, 7])
def test_invalid_workload_size(size: int) -> None:
    with pytest.raises(ValueError):
        synthetic_records(size, True)
