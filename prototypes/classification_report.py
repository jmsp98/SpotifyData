"""Run a fabricated classification evaluation without reading local history."""

import json

from prototypes.classification_evaluation import (
    Context,
    Record,
    Reference,
    SongReview,
    calculate_coverage,
    compare_uniform_samples,
    evaluate_uniform_sample,
    sample_songs,
)


def main() -> None:
    """Print aggregate demonstration results; no external inputs are read."""
    records = [
        Record(
            "A",
            "First",
            60_000,
            Context(
                "one", match="matched", genres=frozenset({"g"}), styles=frozenset({"s"})
            ),
        ),
        Record("A", "First", 5_000, None),
        Record(
            "B", "Second", 30_000, Context("two", match="unresolved", ambiguous=True)
        ),
        Record("C", "Third", 40_000, Context("three", match="matched")),
        Record("D", "Fourth", 0, Context("four", available=False)),
    ]
    reviews = {
        ("A", "First"): SongReview(
            {"one": Reference("confirmed", frozenset({"g"}), frozenset({"s"}))}, True
        ),
        ("B", "Second"): SongReview(
            {"two": Reference("rejected", frozenset({"g"}), frozenset())}, True
        ),
        ("C", "Third"): SongReview(
            {"three": Reference("confirmed", frozenset(), frozenset())}, True
        ),
        ("D", "Fourth"): SongReview(
            {"four": Reference("rejected", frozenset(), frozenset())}, True
        ),
    }
    samples = sample_songs(records, seed=37)
    accuracy = {}
    for kind in ("genre", "style"):
        evaluated = evaluate_uniform_sample(records, reviews, kind, seed=37)
        metrics = evaluated["evaluation"]
        accuracy[kind] = {
            "sampled_songs": evaluated["sampled_songs"],
            "exact_label_set_accuracy": evaluated["exact_label_set_accuracy"],
            "counts": metrics["counts"],
            "micro_precision": metrics["micro_precision"],
            "micro_recall": metrics["micro_recall"],
            "context_match_precision": metrics["context_match_precision"],
            "candidate_recall_in_reviewed_scope": metrics[
                "candidate_recall_in_reviewed_scope"
            ],
            "paired_self_comparison": compare_uniform_samples(evaluated, evaluated),
        }
    report = {
        "scope": "fabricated demonstration only",
        "coverage": {
            kind: calculate_coverage(records, kind) for kind in ("genre", "style")
        },
        "sampling": {
            "seed": samples["seed"],
            "frame_size": samples["frame_size"],
            "uniform_draws": len(samples["uniform_draws"]),
            "uniform_inclusion_probability": samples["uniform_inclusion_probability"],
            "weighted_draws": len(samples["weighted_draws"]),
            "weighted_distinct_songs": samples["weighted_distinct_songs"],
            "zero_time_songs": samples["zero_time_songs"],
            "overlap_songs": samples["overlap_songs"],
        },
        "accuracy": accuracy,
    }
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
