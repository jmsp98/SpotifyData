"""Hand-worked fabricated accuracy examples only."""

import json

import pytest

from prototypes.classification_accuracy import (
    Prediction,
    ReviewedTruth,
    compare_accuracy,
    evaluate_accuracy,
)
from prototypes.classification_evaluation import Record, sample_songs


def example():
    records = [
        Record("A", "one", 30_000),
        Record("A", "one", 10_000),
        Record("B", "two", 60_000),
        Record("C", "three", 0),
        Record("D", "four", 30_000),
    ]
    predictions = {
        ("A", "one"): Prediction("id1", frozenset({"g", "wrong"}), frozenset({"s"})),
        ("B", "two"): Prediction("wrong-id", frozenset({"g"}), frozenset()),
        ("C", "three"): Prediction(None, frozenset(), frozenset()),
        ("D", "four"): Prediction("id4", frozenset(), frozenset()),
    }
    reviews = {
        ("A", "one"): ReviewedTruth(
            "id1", frozenset({"g", "missing"}), frozenset({"s"}), None, True
        ),
        ("B", "two"): ReviewedTruth("id2", frozenset(), frozenset({"s"}), None, True),
        ("C", "three"): ReviewedTruth(
            None, None, None, "versions cannot be distinguished", True
        ),
    }
    strata = {
        ("A", "one"): "match",
        ("B", "two"): "hard negative",
        ("C", "three"): "miss",
        ("D", "four"): "all",
    }
    return records, predictions, reviews, strata


def test_census_identity_and_labels_use_distinct_weighted_denominators():
    records, predictions, reviews, strata = example()
    result = evaluate_accuracy(records, predictions, reviews, strata, "genre")
    songs = result.aggregate["results"]["overall"]["songs"]
    assert songs["counts"]["selected"] == 4
    assert songs["counts"]["unreviewed"] == 1
    assert songs["counts"]["identity_unresolved"] == 1
    assert songs["counts"]["labels_blocked_by_identity"] == 1
    assert songs["identity_precision"] == {
        "numerator": 1,
        "denominator": 2,
        "value": 0.5,
    }
    assert songs["identity_recall"]["value"] == 0.5
    assert songs["label_precision"] == {
        "numerator": 1,
        "denominator": 3,
        "value": 1 / 3,
    }
    assert songs["label_recall"] == {"numerator": 1, "denominator": 2, "value": 0.5}
    assert songs["label_exact"]["value"] == 0
    time = result.aggregate["results"]["overall"]["milliseconds"]
    assert time["counts"]["selected"] == 130_000
    assert time["identity_precision"]["numerator"] == 40_000
    assert time["identity_precision"]["denominator"] == 100_000
    assert time["label_precision"]["numerator"] == 40_000
    assert time["label_precision"]["denominator"] == 140_000
    assert result.aggregate["results"]["overall"]["plays"]["counts"]["selected"] == 3
    assert (
        result.aggregate["results"]["stratum_2"]["songs"]["identity_precision"]["value"]
        == 0
    )
    assert result.aggregate["results"]["stratum_1"]["songs"]["counts"]["selected"] == 1
    style = evaluate_accuracy(records, predictions, reviews, strata, "style")
    assert (
        style.aggregate["results"]["overall"]["songs"]["label_recall"]["value"] == 0.5
    )


def test_explicit_truth_and_ambiguity_are_required():
    with pytest.raises(ValueError, match="explicit user review"):
        ReviewedTruth("id", frozenset(), frozenset(), None, False)
    with pytest.raises(ValueError, match="uncertainty reason"):
        ReviewedTruth(None, frozenset(), frozenset(), None, True)
    with pytest.raises(ValueError, match="frozensets"):
        ReviewedTruth("id", None, [], "uncertain", True)
    records, predictions, reviews, strata = example()
    reviews[("B", "two")] = ReviewedTruth(
        "id2", None, frozenset(), "labels disputed", True
    )
    result = evaluate_accuracy(records, predictions, reviews, strata, "genre")
    counts = result.aggregate["results"]["overall"]["songs"]["counts"]
    assert counts["identity_resolved"] == 2
    assert counts["labels_unresolved"] == 1
    assert counts["labels_resolved"] == 1
    assert "disputed" in repr(result.private["pairing"]["reviews"])


def test_time_draws_preserve_repeats_and_do_not_double_weight():
    records, predictions, reviews, strata = example()
    result = evaluate_accuracy(
        records, predictions, reviews, strata, "genre", sample="time", seed=7, draws=40
    )
    draws = sample_songs(records, 7, 40)["weighted_draws"]
    assert result == evaluate_accuracy(
        list(reversed(records)),
        predictions,
        reviews,
        strata,
        "genre",
        sample="time",
        seed=7,
        draws=40,
    )
    assert result.aggregate["selected_occurrences"] == 40
    assert result.aggregate["selected_distinct_songs"] == len(set(draws))
    assert result.aggregate["zero_time_songs"] == 1
    counts = result.aggregate["results"]["overall"]["draws"]["counts"]
    assert counts["selected"] == 40
    assert counts["identity_correct"] == draws.count(("A", "one"))
    assert counts["unreviewed"] == draws.count(("D", "four"))
    assert "no population inference" in result.aggregate["interpretation"]


def test_paired_samples_retain_frame_and_review_invariants():
    records, predictions, reviews, strata = example()
    old = evaluate_accuracy(
        records,
        predictions,
        reviews,
        strata,
        "genre",
        sample="uniform",
        seed=11,
        draws=4,
    )
    changed = dict(predictions)
    changed[("A", "one")] = Prediction(
        "incorrect", frozenset({"g", "missing"}), frozenset()
    )
    new = evaluate_accuracy(
        records, changed, reviews, strata, "genre", sample="uniform", seed=11, draws=4
    )
    change = compare_accuracy(old, new)["results"]["overall"]["songs"]
    assert change["identity_correct_change"] == {"numerator": -1, "denominator": 2}
    assert change["label_exact_change"] == {"numerator": 1, "denominator": 2}
    assert change["label_error_count_changes"] == {
        "label_false_positive": -1,
        "label_false_negative": -1,
    }
    assert change["improved_and_regressed"] == {
        "identity_improved": 0,
        "identity_regressed": 1,
        "label_exact_improved": 1,
        "label_exact_regressed": 0,
    }
    for other in [
        evaluate_accuracy(
            records,
            changed,
            reviews,
            strata,
            "genre",
            sample="uniform",
            seed=12,
            draws=4,
        ),
        evaluate_accuracy(
            records, changed, {}, strata, "genre", sample="uniform", seed=11, draws=4
        ),
        evaluate_accuracy(
            records,
            changed,
            reviews,
            {**strata, ("A", "one"): "other"},
            "genre",
            sample="uniform",
            seed=11,
            draws=4,
        ),
        evaluate_accuracy(
            records + [Record("D", "four", 1)],
            changed,
            reviews,
            strata,
            "genre",
            sample="uniform",
            seed=11,
            draws=4,
        ),
    ]:
        with pytest.raises(ValueError, match="identical frame"):
            compare_accuracy(old, other)


def test_empty_and_zero_weight_cases_are_explicit():
    empty = evaluate_accuracy([], {}, {}, {}, "genre", sample="time")
    assert (
        empty.aggregate["results"]["overall"]["draws"]["identity_precision"]["value"]
        is None
    )
    records = [Record("A", "T", 0)]
    predictions = {("A", "T"): Prediction(None, frozenset(), frozenset())}
    reviews = {("A", "T"): ReviewedTruth("truth", frozenset(), frozenset(), None, True)}
    strata = {("A", "T"): "miss"}
    result = evaluate_accuracy(records, predictions, reviews, strata, "genre")
    assert (
        result.aggregate["results"]["overall"]["songs"]["identity_recall"]["value"] == 0
    )
    assert result.aggregate["results"]["overall"]["songs"]["label_exact"]["value"] == 1
    assert (
        result.aggregate["results"]["overall"]["milliseconds"]["label_exact"]["value"]
        is None
    )
    assert (
        evaluate_accuracy(
            records, predictions, reviews, strata, "genre", sample="time"
        ).aggregate["selected_occurrences"]
        == 0
    )
    with pytest.raises(ValueError, match="cover the frame"):
        evaluate_accuracy(records, {}, reviews, strata, "genre")


def test_paired_time_draws_show_offsetting_identity_changes():
    records, predictions, reviews, strata = example()
    changed = dict(predictions)
    changed[("A", "one")] = Prediction("wrong-id", frozenset(), frozenset())
    changed[("B", "two")] = Prediction("id2", frozenset(), frozenset())
    options = {"sample": "time", "seed": 7, "draws": 40}
    before = evaluate_accuracy(
        records, predictions, reviews, strata, "genre", **options
    )
    after = evaluate_accuracy(records, changed, reviews, strata, "genre", **options)
    draws = sample_songs(records, 7, 40)["weighted_draws"]
    changes = compare_accuracy(before, after)["results"]["overall"]["draws"]
    assert changes["improved_and_regressed"]["identity_improved"] == draws.count(
        ("B", "two")
    )
    assert changes["improved_and_regressed"]["identity_regressed"] == draws.count(
        ("A", "one")
    )
    assert changes["identity_correct_change"]["denominator"] == draws.count(
        ("A", "one")
    ) + draws.count(("B", "two"))
    style_before = evaluate_accuracy(
        records, predictions, reviews, strata, "style", **options
    )
    style_after = evaluate_accuracy(
        records, changed, reviews, strata, "style", **options
    )
    style_change = compare_accuracy(style_before, style_after)["results"]["overall"][
        "draws"
    ]
    assert style_change["label_exact_change"] == {
        "numerator": -draws.count(("A", "one")),
        "denominator": draws.count(("A", "one")) + draws.count(("B", "two")),
    }


@pytest.mark.parametrize("sample", ["uniform", "time"])
def test_zero_draws_include_assigned_and_empty_declared_strata(sample):
    records, predictions, reviews, strata = example()
    declared = frozenset({*strata.values(), "never present"})
    result = evaluate_accuracy(
        records,
        predictions,
        reviews,
        strata,
        "style",
        sample=sample,
        draws=0,
        declared_strata=declared,
    )
    assert len(result.aggregate["results"]) == 6
    unit = "songs" if sample == "uniform" else "draws"
    for section, metrics in result.aggregate["results"].items():
        assert metrics[unit]["counts"]["selected"] == 0
        assert metrics[unit]["label_precision"]["value"] is None
        assert (
            result.aggregate["frame_and_sample_totals"][section]["selected_occurrences"]
            == 0
        )
    ids = {name: key for key, name in result.private["stratum_names"].items()}
    assert result.aggregate["frame_and_sample_totals"][ids["match"]]["population"] == {
        "songs": 1,
        "plays": 1,
        "milliseconds": 40_000,
    }
    assert result.aggregate["frame_and_sample_totals"][ids["never present"]][
        "population"
    ] == {
        "songs": 0,
        "plays": 0,
        "milliseconds": 0,
    }
    assert compare_accuracy(result, result)["results"][ids["never present"]][unit][
        "label_exact_change"
    ] == {
        "numerator": 0,
        "denominator": 0,
    }
    with pytest.raises(ValueError, match="must be declared"):
        evaluate_accuracy(
            records, predictions, reviews, strata, "style", declared_strata=frozenset()
        )


def test_non_census_style_comparison_uses_selected_not_population_weights():
    records, predictions, reviews, strata = example()
    selected = sample_songs(records, 7, 2)["uniform_draws"]
    assert selected == [("D", "four"), ("A", "one")]
    changed = {
        key: Prediction(value.recording, value.genres, frozenset({"different"}))
        for key, value in predictions.items()
    }
    kwargs = {"sample": "uniform", "seed": 7, "draws": 2}
    before = evaluate_accuracy(records, predictions, reviews, strata, "style", **kwargs)
    after = evaluate_accuracy(records, changed, reviews, strata, "style", **kwargs)
    totals = before.aggregate["frame_and_sample_totals"]["overall"]
    assert totals["population"] == {"songs": 4, "plays": 3, "milliseconds": 130_000}
    assert totals["selected_distinct_song_totals"]["songs"] == 2
    assert totals["selected_distinct_song_totals"]["plays"] == 2
    assert totals["selected_distinct_song_totals"]["milliseconds"] == 70_000
    assert totals["selected_occurrences"] == 2
    changes = compare_accuracy(before, after)["results"]["overall"]["songs"]
    resolved = set(selected) & {("A", "one"), ("B", "two")}
    assert changes["label_exact_change"]["denominator"] == len(resolved)
    assert changes["improved_and_regressed"]["label_exact_regressed"] == int(
        ("A", "one") in resolved
    )
    assert changes["improved_and_regressed"]["label_exact_improved"] == 0
    assert changes["label_exact_change"]["numerator"] == -int(("A", "one") in resolved)
    time_change = compare_accuracy(before, after)["results"]["overall"]["milliseconds"]
    assert time_change["label_exact_change"] == {
        "numerator": -40_000,
        "denominator": 40_000,
    }
    paired = compare_accuracy(before, after)
    assert paired["sample"] == "uniform"
    assert paired["label_type"] == "style"
    assert paired["frame_and_sample_totals"]["overall"] == totals


def test_time_draw_totals_and_private_context_do_not_leak_into_aggregate():
    records, predictions, reviews, strata = example()
    strata[("A", "one")] = "private stratum sentinel"
    result = evaluate_accuracy(
        records, predictions, reviews, strata, "style", sample="time", seed=7, draws=40
    )
    totals = result.aggregate["frame_and_sample_totals"]["overall"]
    assert totals["population"] == {"songs": 4, "plays": 3, "milliseconds": 130_000}
    assert totals["selected_distinct_song_totals"] == {
        "songs": 3,
        "plays": 3,
        "milliseconds": 130_000,
    }
    assert totals["selected_occurrences"] == 40
    assert result.aggregate["results"]["overall"]["draws"]["counts"]["selected"] == 40
    output = json.dumps(result.aggregate)
    for private in (
        "private stratum sentinel",
        "id1",
        "versions cannot be distinguished",
        "one",
        "_pairing",
        "_outcomes",
    ):
        assert private not in output
    assert "private stratum sentinel" not in repr(result)
    assert "private stratum sentinel" in repr(result.private)
    assert "private stratum sentinel" not in json.dumps(
        compare_accuracy(result, result)
    )


def test_aggregate_omits_identifier_and_context_sentinels():
    from prototypes.classification_evaluation import Context

    key = ("private-artist-sentinel", "private-track-sentinel")
    records = [
        Record(
            *key, 30_000, Context("private-context-sentinel"), "private-uri-sentinel"
        )
    ]
    predictions = {
        key: Prediction(
            "private-prediction-sentinel",
            frozenset({"private-label-sentinel"}),
            frozenset(),
        )
    }
    reviews = {key: ReviewedTruth(None, None, None, "private-reason-sentinel", True)}
    strata = {key: "private-stratum-sentinel"}
    result = evaluate_accuracy(records, predictions, reviews, strata, "genre")
    output = (
        json.dumps(result.aggregate)
        + json.dumps(compare_accuracy(result, result))
        + repr(result)
    )
    for token in (
        "private-artist-sentinel",
        "private-track-sentinel",
        "private-context-sentinel",
        "private-uri-sentinel",
        "private-prediction-sentinel",
        "private-label-sentinel",
        "private-reason-sentinel",
        "private-stratum-sentinel",
    ):
        assert token not in output
    assert "private-context-sentinel" in repr(result.private)


@pytest.mark.parametrize("sample", ["census", "uniform", "time"])
def test_seed_stays_private_and_pairing_still_checks_it(sample):
    records, predictions, reviews, strata = example()
    seed = 872_154_231
    result = evaluate_accuracy(
        records,
        predictions,
        reviews,
        strata,
        "style",
        sample=sample,
        seed=seed,
        draws=0,
    )
    paired = compare_accuracy(result, result)
    assert result.private["pairing"]["seed"] == seed
    assert "seed" not in json.dumps(result.aggregate)
    assert "seed" not in json.dumps(paired)
    assert str(seed) not in json.dumps(result.aggregate) + json.dumps(paired) + repr(
        result
    )
    other = evaluate_accuracy(
        records,
        predictions,
        reviews,
        strata,
        "style",
        sample=sample,
        seed=seed + 1,
        draws=0,
    )
    assert result.private["pairing"]["selected"] == other.private["pairing"]["selected"]
    with pytest.raises(ValueError, match="identical frame"):
        compare_accuracy(result, other)


def test_census_enumeration_is_not_reported_as_random_draws():
    records, predictions, reviews, strata = example()
    result = evaluate_accuracy(
        records, predictions, reviews, strata, "style", sample="census", draws=0
    )
    assert result.aggregate["draws_requested"] is None
    assert result.aggregate["selected_occurrences_unit"] == "enumerated songs"
    assert result.aggregate["selected_occurrences"] == 4
    assert (
        result.aggregate["frame_and_sample_totals"]["overall"]["selected_occurrences"]
        == 4
    )
    assert result.aggregate["results"]["overall"]["songs"]["counts"]["selected"] == 4
    paired = compare_accuracy(result, result)
    assert paired["draws_requested"] is None
    assert (
        paired["paired_outcome_units"]
        == "songs, qualifying plays, or milliseconds as indicated"
    )
    assert paired["frame_and_sample_totals"]["overall"]["selected_occurrences"] == 4
    assert "selected_draws" not in json.dumps(result.aggregate) + json.dumps(paired)


def test_paired_censuses_ignore_requested_draw_count():
    records, predictions, reviews, strata = example()
    before = evaluate_accuracy(
        records, predictions, reviews, strata, "style", sample="census", draws=0
    )
    after = evaluate_accuracy(
        records, predictions, reviews, strata, "style", sample="census", draws=100
    )
    assert before.private["pairing"]["draws_requested"] is None
    assert after.private["pairing"]["draws_requested"] is None
    assert compare_accuracy(before, after)["results"]["overall"]["songs"][
        "label_exact_change"
    ] == {"numerator": 0, "denominator": 2}


@pytest.mark.parametrize("sample", ["uniform", "time"])
def test_paired_random_samples_still_require_same_requested_draw_count(sample):
    records, predictions, reviews, strata = example()
    before = evaluate_accuracy(
        records, predictions, reviews, strata, "style", sample=sample, draws=4
    )
    after = evaluate_accuracy(
        records, predictions, reviews, strata, "style", sample=sample, draws=5
    )
    with pytest.raises(ValueError, match="identical frame"):
        compare_accuracy(before, after)


def test_time_paired_outcomes_are_draw_weighted_not_distinct_song_counts():
    records, predictions, reviews, strata = example()
    changed = dict(predictions)
    changed[("A", "one")] = Prediction("incorrect", frozenset(), frozenset())
    options = {"sample": "time", "seed": 7, "draws": 40}
    before = evaluate_accuracy(
        records, predictions, reviews, strata, "style", **options
    )
    after = evaluate_accuracy(records, changed, reviews, strata, "style", **options)
    draws = sample_songs(records, 7, 40)["weighted_draws"]
    repeated = draws.count(("A", "one"))
    assert repeated > 1
    paired = compare_accuracy(before, after)
    assert paired["selected_occurrences_unit"] == "draws including repeats"
    assert paired["paired_outcome_units"] == "draws including repeats"
    counts = paired["results"]["overall"]["draws"]
    assert counts["improved_and_regressed"]["identity_regressed"] == repeated
    assert counts["improved_and_regressed"]["label_exact_regressed"] == repeated
    assert paired["frame_and_sample_totals"]["overall"]["selected_occurrences"] == 40
