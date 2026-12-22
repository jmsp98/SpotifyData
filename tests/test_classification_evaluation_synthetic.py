"""Synthetic cases only; no history, catalogue or network access."""

import pytest

from prototypes.classification_evaluation import (
    Context,
    Record,
    Reference,
    SongReview,
    calculate_coverage,
    compare_paired,
    compare_uniform_samples,
    evaluate_reviews,
    evaluate_uniform_sample,
    sample_songs,
)


def test_coverage_counts_records_songs_and_contexts_separately() -> None:
    labelled = Context("one", match="matched", genres=frozenset({"a", "b"}))
    blank = Context("two", match="matched")
    records = [
        Record("Artist", "Song", 30_000, labelled, "uri1"),
        Record("Artist", "Song", 29_999, blank, "uri1"),
        Record("Artist", "Short", 1, None),
        Record("Other", "Long", 3_600_000, labelled, "uri2"),
        Record("Other", "Long", 3_600_001, labelled),
        Record(None, "Missing", 1),
        Record("Artist", None, 1),
        Record("Artist", "Invalid", -1),
        Record("Artist", "Unknown", None),
        Record("Artist", "Boolean", True),
        Record("Artist", "Podcast", 1, music=False),
    ]
    result = calculate_coverage(records, "genre")
    assert result["raw_records"] == 11
    assert result["eligible_records"] == 4
    assert result["excluded_by_first_reason"] == {
        "over_one_hour": 1,
        "missing_artist": 1,
        "missing_track": 1,
        "invalid_duration": 3,
        "non_music": 1,
    }
    labelled = result["labelled"]["any"]
    assert labelled["songs"] == {"numerator": 2, "denominator": 3, "value": 2 / 3}
    assert labelled["records"]["numerator"] == 2
    assert labelled["plays"] == {"numerator": 2, "denominator": 2, "value": 1.0}
    assert labelled["milliseconds"]["numerator"] == 3_630_000
    assert labelled["milliseconds"]["denominator"] == 3_660_000
    assert result["short_only_songs"] == 1
    assert result["partly_classified_songs"] == 1
    assert result["missing_album_records"] == 1
    assert result["missing_uri_records"] == 1
    assert result["distinct_available_uris"] == 2
    assert result["context_states"] == {
        "matched_with_labels": 2,
        "matched_without_labels": 1,
    }
    assert result["artists_with_missing_album_records"] == 1
    assert (
        calculate_coverage(records, "style")["labelled"]["any"]["songs"]["numerator"]
        == 0
    )


def test_states_and_abstention_are_distinct() -> None:
    contexts = [
        Context("ineligible", eligible=False),
        Context("unavailable", available=False),
        Context("none", searched_scope="synthetic search"),
        Context("unknown"),
        Context("unresolved", match="unresolved", ambiguous=True),
        Context("blank", match="matched", artist_estimate=True),
        Context(
            "retained",
            available=False,
            retained=True,
            match="matched",
            styles=frozenset({"x"}),
            stale=True,
        ),
    ]
    records = [Record("A", "T", 0, context) for context in contexts]
    result = calculate_coverage(records, "style")
    assert result["context_states"] == {
        "not_eligible": 1,
        "unavailable_or_incomplete": 1,
        "no_candidate_in_searched_scope": 1,
        "search_outcome_unknown": 1,
        "candidates_unresolved": 1,
        "matched_without_labels": 1,
        "matched_with_labels": 1,
    }
    assert result["context_flags_by_state"] == {
        "candidates_unresolved:ambiguous": 1,
        "matched_without_labels:artist_estimate": 1,
        "matched_with_labels:stale": 1,
        "matched_with_labels:retained": 1,
        "matched_with_labels:retained_stale": 1,
        "matched_with_labels:retained_incomplete": 1,
    }
    assert result["labelled"]["any"]["plays"]["value"] is None
    assert result["labelled"]["any"]["milliseconds"]["value"] is None
    assert result["labelled"]["unambiguous"]["songs"]["numerator"] == 1
    assert result["labelled"]["any"]["records"]["numerator"] == 1
    with pytest.raises(ValueError):
        Context("not a match", match="unresolved", genres=frozenset({"x"}))


def test_stale_retained_no_candidate_provenance_is_not_current_search() -> None:
    contexts = [
        Context(
            "scoped",
            available=False,
            retained=True,
            stale=True,
            searched_scope="private sentinel scope",
        ),
        Context("unknown", available=False, retained=True, stale=True),
        Context(
            "available",
            retained=True,
            stale=True,
            searched_scope="private sentinel scope",
        ),
    ]
    report = calculate_coverage(
        [Record("A", "T", 30_000, context) for context in contexts], "genre"
    )
    assert report["context_states"] == {
        "no_candidate_in_searched_scope": 2,
        "search_outcome_unknown": 1,
    }
    assert report["context_flags_by_state"] == {
        "no_candidate_in_searched_scope:retained": 2,
        "no_candidate_in_searched_scope:retained_stale": 2,
        "no_candidate_in_searched_scope:retained_incomplete": 1,
        "no_candidate_in_searched_scope:stale": 2,
        "search_outcome_unknown:retained": 1,
        "search_outcome_unknown:retained_stale": 1,
        "search_outcome_unknown:retained_incomplete": 1,
        "search_outcome_unknown:stale": 1,
    }
    assert "private sentinel scope" not in str(report)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"searched_scope": ""},
        {"searched_scope": "  "},
        {"searched_scope": 42},
        {"searched_scope": "scope", "match": "matched"},
        {"searched_scope": "scope", "match": "unresolved"},
        {"searched_scope": "scope", "available": False},
        {"searched_scope": "scope", "eligible": False},
    ],
)
def test_context_rejects_invalid_searched_scope(kwargs: dict) -> None:
    with pytest.raises(ValueError, match="searched scope"):
        Context("example", **kwargs)


def test_stale_without_retained_is_reported_independently() -> None:
    context = Context("stale", stale=True, searched_scope="earlier search")
    result = calculate_coverage([Record("A", "T", 30_000, context)], "genre")
    assert result["context_states"] == {"no_candidate_in_searched_scope": 1}
    assert result["context_flags_by_state"] == {
        "no_candidate_in_searched_scope:stale": 1
    }


def test_interpretation_cautions_accompany_unchanged_coverage() -> None:
    context = Context(
        "estimated",
        available=False,
        retained=True,
        stale=True,
        match="matched",
        genres=frozenset({"g"}),
        artist_estimate=True,
    )
    result = calculate_coverage([Record("A", "T", 30_000, context)], "genre")
    expected = {"numerator": 1, "denominator": 1, "value": 1.0}
    assert result["labelled"]["unambiguous"]["songs"] == expected
    assert result["labelled"]["artist_estimate"]["songs"] == expected
    assert result["labelled"]["unambiguous"]["plays"] == expected
    assert result["interpretation"] == {
        "unambiguous": "Labelled contexts with ambiguous=false; not verified identity or a confidence level. May include stale, retained or artist-estimated results.",
        "no_candidate_in_searched_scope": "A caller-asserted completed search scope, not independently verified or evidence of source absence; stale or retained results may be historical.",
    }


def test_labelled_flag_coverage_handles_song_and_estimate_overlaps() -> None:
    both = Context(
        "both", match="matched", genres=frozenset({"g"}), styles=frozenset({"s"})
    )
    ambiguous_genre = Context(
        "ambiguous genre", match="matched", ambiguous=True, genres=frozenset({"g"})
    )
    estimate = Context(
        "estimate", match="matched", artist_estimate=True, styles=frozenset({"s"})
    )
    ambiguous_style = Context(
        "ambiguous style",
        match="matched",
        ambiguous=True,
        artist_estimate=True,
        styles=frozenset({"s"}),
    )
    records = [
        Record("A", "T", 30_000, both),
        Record("A", "T", 40_000, ambiguous_genre),
        Record("A", "T", 5_000, estimate),
        Record("B", "T", 30_000, ambiguous_style),
        Record("A", "Other", 30_000, Context("unavailable", available=False)),
        Record("A", "Missing", 1),
        Record("C", "T", 30_000, Context("blank", match="matched", ambiguous=True)),
        Record("D", "T", 30_000, Context("none", searched_scope="invented search")),
    ]
    expected = {
        "genre": {
            "any": (1, 2, 2, 70_000),
            "unambiguous": (1, 1, 1, 30_000),
            "ambiguous": (1, 1, 1, 40_000),
            "artist_estimate": (0, 0, 0, 0),
        },
        "style": {
            "any": (2, 3, 2, 65_000),
            "unambiguous": (1, 2, 1, 35_000),
            "ambiguous": (1, 1, 1, 30_000),
            "artist_estimate": (2, 2, 1, 35_000),
        },
    }
    for kind, categories in expected.items():
        result = calculate_coverage(records, kind)
        for category, (
            song_count,
            record_count,
            play_count,
            milliseconds,
        ) in categories.items():
            measures = result["labelled"][category]
            assert measures["songs"] == {
                "numerator": song_count,
                "denominator": 6,
                "value": song_count / 6,
            }
            assert measures["plays"] == {
                "numerator": play_count,
                "denominator": 6,
                "value": play_count / 6,
            }
            assert measures["records"] == {
                "numerator": record_count,
                "denominator": 8,
                "value": record_count / 8,
            }
            assert measures["milliseconds"] == {
                "numerator": milliseconds,
                "denominator": 195_001,
                "value": milliseconds / 195_001,
            }
        assert result["context_states"]["no_candidate_in_searched_scope"] == 1
        assert result["context_states"]["unavailable_or_incomplete"] == 1
        assert result["missing_album_records"] == 1
    assert (
        calculate_coverage(records, "genre")["labelled"]["any"]["songs"]["numerator"]
        == 1
    )
    assert (
        calculate_coverage(records, "genre")["labelled"]["unambiguous"]["songs"][
            "numerator"
        ]
        + calculate_coverage(records, "genre")["labelled"]["ambiguous"]["songs"][
            "numerator"
        ]
        == 2
    )
    for category in calculate_coverage([], "genre")["labelled"].values():
        assert all(
            measure == {"numerator": 0, "denominator": 0, "value": None}
            for measure in category.values()
        )


def test_sampling_is_reproducible_preserves_multiplicity_and_zero_time() -> None:
    records = [
        Record("A", "First", 100),
        Record("A", "First", 200),
        Record("B", "Second", 100),
        Record("C", "Zero", 0),
    ]
    result = sample_songs(records, 42, draws=100)
    assert result == sample_songs(list(reversed(records)), 42, draws=100)
    assert result["frame_size"] == 3
    assert len(result["uniform_draws"]) == 3
    assert len(set(result["uniform_draws"])) == 3
    assert result["uniform_inclusion_probability"] == 1
    assert len(result["weighted_draws"]) == 100
    assert result["weighted_distinct_songs"] == 2
    assert result["zero_time_songs"] == 1
    assert result["weighted_draw_probabilities"][("A", "First")] == 0.75
    assert ("C", "Zero") not in result["weighted_draws"]
    assert sample_songs([], 42)["uniform_inclusion_probability"] is None
    assert sample_songs([Record("C", "Zero", 0)], 42)["weighted_draws"] == []
    subset = sample_songs(records, 42, draws=2)
    assert len(set(subset["uniform_draws"])) == 2
    assert subset["uniform_inclusion_probability"] == 2 / 3


def test_review_union_and_context_uncertainty_do_not_manufacture_truth() -> None:
    first = Context("first", match="matched", genres=frozenset({"a", "wrong"}))
    second = Context("second", match="unresolved", ambiguous=True)
    other = Context("other", match="matched", genres=frozenset({"z"}))
    records = [
        Record("A", "Song", 30_000, first),
        Record("A", "Song", 5_000, second),
        Record("B", "Song", 30_000, other),
        Record("C", "Unreviewed", 100),
    ]
    reviews = {
        ("A", "Song"): SongReview(
            {
                "first": Reference(
                    "confirmed", frozenset({"a"}), frozenset(), True, True
                ),
                "second": Reference(
                    "rejected", frozenset({"b"}), frozenset(), True, False
                ),
            },
            True,
        ),
        ("B", "Song"): SongReview(
            {"other": Reference("unresolved", None, None, True, None)}, False
        ),
    }
    result = evaluate_reviews(records, reviews, "genre")
    assert result["counts"]["resolved_reference_songs"] == 1
    assert result["counts"]["unresolved_reference_songs"] == 1
    assert result["counts"]["unreviewed_songs"] == 1
    assert result["micro_precision"]["value"] == 0.5
    assert result["micro_recall"]["value"] == 0.5
    assert result["context_match_precision"]["denominator"] == 1
    assert result["counts"]["identity_unresolved_asserted_context_matches"] == 1
    assert result["candidate_recall_in_reviewed_scope"]["value"] == 0.5
    assert result["counts"]["identity_unresolved_relevant_candidates"] == 1
    missing_context = {
        ("A", "Song"): SongReview(
            {"first": reviews[("A", "Song")].contexts["first"]}, True
        )
    }
    assert (
        evaluate_reviews(records, missing_context, "genre")["counts"][
            "unresolved_reference_songs"
        ]
        == 1
    )


def test_pairing_requires_identical_inputs_and_retains_regressions() -> None:
    review = {
        ("A", "T"): SongReview(
            {"c": Reference("confirmed", frozenset({"x"}), frozenset())}, True
        )
    }
    before_records = [
        Record("A", "T", 30_000, Context("c", match="matched", genres=frozenset({"x"})))
    ]
    after_records = [
        Record("A", "T", 30_000, Context("c", match="matched", genres=frozenset({"y"})))
    ]
    before = evaluate_reviews(before_records, review, "genre")
    after = evaluate_reviews(after_records, review, "genre")
    result = compare_paired(before, after)
    assert result["paired_songs"] == 1
    assert result["net_changes"] == {
        "true_positive": -1,
        "false_positive": 1,
        "false_negative": 1,
    }
    assert result["songs_with_increased_false_positive_count"] == 1
    assert result["songs_with_increased_false_negative_count"] == 1
    different_frame = evaluate_reviews(
        [Record("A", "T", 1, after_records[0].context)], review, "genre"
    )
    with pytest.raises(ValueError):
        compare_paired(before, different_frame)


def test_conflicting_contexts_and_unresolved_song_identity() -> None:
    records = [
        Record("A", "T", 5, Context("c1", match="matched", genres=frozenset({"x"}))),
        Record("A", "T", 5, Context("c2", match="matched", genres=frozenset({"y"}))),
    ]
    assert calculate_coverage(records, "genre")["conflicting_label_songs"] == 1
    review = SongReview(
        {
            name: Reference("confirmed", frozenset({label}), frozenset())
            for name, label in [("c1", "x"), ("c2", "y")]
        },
        False,
    )
    result = evaluate_reviews(records, {("A", "T"): review}, "genre")
    assert result["counts"]["unresolved_reference_songs"] == 1
    assert result["micro_precision"]["value"] is None


def test_unresolved_reviewer_match_abstains_even_with_reference_labels() -> None:
    records = [
        Record(
            "A", "T", 30_000, Context("one", match="matched", genres=frozenset({"x"}))
        ),
        Record(
            "A", "T", 30_000, Context("two", match="matched", genres=frozenset({"y"}))
        ),
    ]
    references = {
        "one": Reference("confirmed", frozenset({"x"}), frozenset()),
        "two": Reference("unresolved", frozenset({"y"}), frozenset(), True, None),
    }
    unresolved = evaluate_reviews(
        records, {("A", "T"): SongReview(references, True)}, "genre"
    )
    assert unresolved["counts"]["unresolved_reference_songs"] == 1
    assert unresolved["per_song"] == {}
    assert unresolved["micro_precision"]["denominator"] == 0
    assert unresolved["micro_recall"]["denominator"] == 0
    assert unresolved["counts"]["unresolved_asserted_context_matches"] == 1
    assert unresolved["counts"]["candidate_search_unresolved"] == 1
    assert unresolved["context_match_precision"]["denominator"] == 1

    references["two"] = Reference("rejected", frozenset({"y"}), frozenset())
    resolved = evaluate_reviews(
        records, {("A", "T"): SongReview(references, True)}, "genre"
    )
    assert resolved["counts"]["resolved_reference_songs"] == 1
    assert resolved["micro_recall"]["value"] == 1
    assert resolved["context_match_precision"]["value"] == 0.5


def test_unresolved_song_identity_excludes_context_metrics() -> None:
    records = [
        Record("A", "T", 30_000, Context("one", match="matched")),
        Record("A", "T", 30_000, Context("two", match="matched")),
    ]
    reviews = {
        ("A", "T"): SongReview(
            {
                "one": Reference("confirmed", frozenset(), frozenset(), True, True),
                "two": Reference("rejected", frozenset(), frozenset(), True, False),
            },
            False,
        )
    }
    result = evaluate_reviews(records, reviews, "genre")
    assert result["counts"]["identity_unresolved_asserted_context_matches"] == 2
    assert result["counts"]["identity_unresolved_relevant_candidates"] == 2
    assert result["context_match_precision"]["denominator"] == 0
    assert result["candidate_recall_in_reviewed_scope"]["denominator"] == 0
    assert result["counts"]["unresolved_reference_songs"] == 1


def test_missing_album_and_lookup_ineligible_are_distinct_context_states() -> None:
    records = [
        Record("A", "First", 1),
        Record("A", "Second", 1),
        Record("B", "Fourth", 1),
        Record("B", "Excluded", None),
        Record("A", "Third", 1, Context("known", eligible=False)),
    ]
    result = calculate_coverage(records, "genre")
    assert result["missing_album_records"] == 3
    assert result["artists_with_missing_album_records"] == 2
    assert result["context_states"] == {"not_eligible": 1}


def test_paired_error_counts_describe_count_increases_not_changed_labels() -> None:
    records = [
        Record(
            "A", "T", 30_000, Context("c", match="matched", genres=frozenset({"old"}))
        )
    ]
    changed = [
        Record(
            "A", "T", 30_000, Context("c", match="matched", genres=frozenset({"new"}))
        )
    ]
    reviews = {
        ("A", "T"): SongReview(
            {"c": Reference("confirmed", frozenset(), frozenset())}, True
        )
    }
    result = compare_paired(
        evaluate_reviews(records, reviews, "genre"),
        evaluate_reviews(changed, reviews, "genre"),
    )
    assert result["net_changes"]["false_positive"] == 0
    assert result["songs_with_increased_false_positive_count"] == 0


def test_uniform_sample_accuracy_census_and_missing_reviews() -> None:
    records = [
        Record(
            "A", "T", 30_000, Context("one", match="matched", genres=frozenset({"x"}))
        ),
        Record("B", "T", 1, Context("two", match="matched", genres=frozenset({"y"}))),
    ]
    reviews = {
        ("A", "T"): SongReview(
            {"one": Reference("confirmed", frozenset({"x"}), frozenset())}, True
        ),
        ("B", "T"): SongReview(
            {"two": Reference("confirmed", frozenset({"z"}), frozenset())}, True
        ),
    }
    complete = evaluate_uniform_sample(records, reviews, "genre", seed=7, draws=2)
    assert complete["exact_label_set_accuracy"] == {
        "numerator": 1,
        "denominator": 2,
        "value": 0.5,
        "interval_95": [0.5, 0.5],
    }
    incomplete = evaluate_uniform_sample(
        records, {("A", "T"): reviews[("A", "T")]}, "genre", seed=7, draws=2
    )
    assert incomplete["sampled_songs"] == 2
    assert incomplete["exact_label_set_accuracy"]["denominator"] == 1
    assert incomplete["exact_label_set_accuracy"]["interval_95"] is None
    with pytest.raises(ValueError, match="outside the uniform sample"):
        evaluate_uniform_sample(records, reviews, "genre", seed=7, draws=0)


def test_uniform_paired_comparison_keeps_errors_and_requires_same_sample() -> None:
    records = [
        Record("A", "T", 30_000, Context("c", match="matched", genres=frozenset({"x"})))
    ]
    changed = [
        Record(
            "A", "T", 30_000, Context("c", match="matched", genres=frozenset({"wrong"}))
        )
    ]
    reviews = {
        ("A", "T"): SongReview(
            {"c": Reference("confirmed", frozenset({"x"}), frozenset())}, True
        )
    }
    before = evaluate_uniform_sample(records, reviews, "genre", seed=8, draws=1)
    after = evaluate_uniform_sample(changed, reviews, "genre", seed=8, draws=1)
    comparison = compare_uniform_samples(before, after)
    assert comparison["paired_songs"] == 1
    assert comparison["exact_label_set_accuracy_change"] == {
        "value": -1.0,
        "interval_95": [-1.0, -1.0],
    }
    assert comparison["songs_with_increased_false_positive_count"] == 1
    different_sample = evaluate_uniform_sample(
        changed, reviews, "genre", seed=9, draws=1
    )
    with pytest.raises(ValueError, match="same uniform sample"):
        compare_uniform_samples(before, different_sample)


def test_uniform_non_census_bound_and_unresolved_identity() -> None:
    records = [
        Record("A", str(i), 30_000, Context(str(i), match="matched")) for i in range(10)
    ]
    selected = sample_songs(records, 3, draws=5)["uniform_draws"]
    reviews = {
        key: SongReview(
            {key[1]: Reference("confirmed", frozenset(), frozenset())}, True
        )
        for key in selected
    }
    result = evaluate_uniform_sample(records, reviews, "genre", 3, draws=5)
    interval = result["exact_label_set_accuracy"]["interval_95"]
    assert interval[0] == pytest.approx(0.52954, abs=0.0001)
    assert interval[1] == 1
    unsampled = next(
        record for record in records if (record.artist, record.track) not in selected
    )
    changed_frame = [
        (
            Record(record.artist, record.track, 30_001, record.context)
            if record == unsampled
            else record
        )
        for record in records
    ]
    other = evaluate_uniform_sample(changed_frame, reviews, "genre", 3, draws=5)
    with pytest.raises(ValueError, match="same uniform sample"):
        compare_uniform_samples(result, other)
    reviews[selected[0]] = SongReview(reviews[selected[0]].contexts, False)
    incomplete = evaluate_uniform_sample(records, reviews, "genre", 3, draws=5)
    assert incomplete["evaluation"]["counts"]["unresolved_reference_songs"] == 1
    assert incomplete["exact_label_set_accuracy"]["interval_95"] is None
    assert (
        evaluate_uniform_sample([], {}, "genre", 3)["exact_label_set_accuracy"][
            "interval_95"
        ]
        is None
    )


def test_paired_non_census_bound_and_unresolved_review() -> None:
    before = [
        Record(
            "A",
            str(i),
            30_000,
            Context(str(i), match="matched", genres=frozenset({"x"})),
        )
        for i in range(10)
    ]
    after = [
        Record(
            "A",
            str(i),
            30_000,
            Context(str(i), match="matched", genres=frozenset({"y"})),
        )
        for i in range(10)
    ]
    selected = sample_songs(before, 3, draws=5)["uniform_draws"]
    reviews = {
        key: SongReview(
            {key[1]: Reference("confirmed", frozenset({"x"}), frozenset())}, True
        )
        for key in selected
    }
    old = evaluate_uniform_sample(before, reviews, "genre", 3, draws=5)
    new = evaluate_uniform_sample(after, reviews, "genre", 3, draws=5)
    comparison = compare_uniform_samples(old, new)
    assert comparison["paired_songs"] == 5
    assert comparison["exact_label_set_accuracy_change"]["value"] == -1
    assert comparison["exact_label_set_accuracy_change"][
        "interval_95"
    ] == pytest.approx([-1, -0.05908], abs=0.0001)

    reviews[selected[0]] = SongReview(reviews[selected[0]].contexts, False)
    old = evaluate_uniform_sample(before, reviews, "genre", 3, draws=5)
    new = evaluate_uniform_sample(after, reviews, "genre", 3, draws=5)
    comparison = compare_uniform_samples(old, new)
    assert comparison["paired_songs"] == 4
    assert comparison["exact_label_set_accuracy_change"] == {
        "value": -1,
        "interval_95": None,
    }


def test_synthetic_report_is_executable_and_aggregate_only() -> None:
    import json
    import subprocess
    import sys

    output = subprocess.check_output(
        [sys.executable, "-m", "prototypes.classification_report"], text=True
    )
    report = json.loads(output)
    assert report["scope"] == "fabricated demonstration only"
    assert report["coverage"]["genre"]["labelled"]["any"]["songs"]["denominator"] == 4
    assert report["coverage"]["style"]["labelled"]["any"]["plays"]["denominator"] == 3
    assert report["coverage"]["genre"]["context_states"]["candidates_unresolved"] == 1
    assert report["accuracy"]["genre"]["exact_label_set_accuracy"]["denominator"] == 3
    assert (
        report["accuracy"]["genre"]["exact_label_set_accuracy"]["interval_95"] is None
    )
    assert "sample_keys" not in output
    assert "comparison_frame" not in output
