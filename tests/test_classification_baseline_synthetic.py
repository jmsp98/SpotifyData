"""Synthetic inputs only; no project history or catalogue access."""

import json
import subprocess
import sys

import pandas as pd
import pytest

from prototypes.classification_baseline import adapt_records, baseline_report
from prototypes.classification_evaluation import (
    Reference,
    SongReview,
    compare_uniform_samples,
    evaluate_uniform_sample,
    sample_songs,
)


def test_pipeline_rows_produce_separate_denominators_and_evidence_states() -> None:
    rows = pd.DataFrame(
        [
            ["A", "Song", "one", 30000.0, "uri:a"],
            ["A", "Song", "two", 5000.0, "uri:a"],
            ["A", "Other", "three", 30000.0, None],
            ["B", "Other", "missing", 0.0, None],
            ["C", "Short", None, 1.0, None],
        ],
        columns=["artistName", "trackName", "albumName", "msPlayed", "spotifyTrackURI"],
    )
    lookup = [
        {
            "artistName": "A",
            "albumName": "one",
            "matched": True,
            "ambiguous": True,
            "genres": ["g"],
            "styles": [],
        },
        {
            "artistName": "A",
            "albumName": "two",
            "matched": True,
            "ambiguous": False,
            "genres": [],
            "styles": ["s"],
        },
        {
            "artistName": "A",
            "albumName": "three",
            "matched": False,
            "ambiguous": False,
            "genres": [],
            "styles": [],
        },
    ]
    records = adapt_records(rows, lookup)
    report = baseline_report(records, seed=37, draws=2)
    genre = report["coverage"]["genre"]
    style = report["coverage"]["style"]
    assert "not verified identity" in genre["interpretation"]["unambiguous"]
    assert (
        "caller-asserted" in style["interpretation"]["no_candidate_in_searched_scope"]
    )
    assert genre["labelled"]["any"]["songs"] == {
        "numerator": 1,
        "denominator": 4,
        "value": 0.25,
    }
    assert genre["labelled"]["any"]["plays"] == {
        "numerator": 1,
        "denominator": 2,
        "value": 0.5,
    }
    assert genre["labelled"]["any"]["milliseconds"] == {
        "numerator": 30000,
        "denominator": 65001,
        "value": 30000 / 65001,
    }
    assert style["labelled"]["any"]["plays"]["numerator"] == 0
    assert style["labelled"]["any"]["milliseconds"]["numerator"] == 5000
    assert genre["labelled"]["ambiguous"]["plays"]["numerator"] == 1
    assert genre["labelled"]["unambiguous"]["plays"]["numerator"] == 0
    assert genre["context_states"] == {
        "matched_with_labels": 1,
        "matched_without_labels": 1,
        "search_outcome_unknown": 1,
        "unavailable_or_incomplete": 1,
    }
    assert genre["missing_album_records"] == 1
    assert genre["artists_with_missing_album_records"] == 1
    assert genre["context_flags_by_state"] == {"matched_with_labels:ambiguous": 1}
    assert report["sampling"]["uniform_draws"] == 2
    assert sample_songs(records, 37, 2) == sample_songs(list(reversed(records)), 37, 2)
    assert "sample_keys" not in json.dumps(report)
    assert "uri:a" not in json.dumps(report)


def test_invalid_or_evidence_incomplete_inputs_fail_closed() -> None:
    rows = pd.DataFrame(
        [{"artistName": "A", "trackName": "T", "albumName": "X", "msPlayed": 1.0}]
    )
    incomplete = [
        {
            "artistName": "A",
            "albumName": "X",
            "matched": True,
            "ambiguous": False,
            "genres": [],
        }
    ]
    with pytest.raises(ValueError):
        adapt_records(rows, incomplete)
    with pytest.raises(ValueError):
        adapt_records(rows.assign(msPlayed=1.5), [])
    with pytest.raises(ValueError):
        adapt_records(rows.assign(artist_role="main"), [])
    duplicate = {
        "artistName": "A",
        "albumName": "X",
        "matched": False,
        "ambiguous": False,
        "genres": [],
        "styles": [],
    }
    with pytest.raises(ValueError):
        adapt_records(rows, [duplicate, duplicate])
    with pytest.raises(ValueError):
        adapt_records(rows, [{**duplicate, "matched": True, "ambiguous": None}])
    with pytest.raises(ValueError):
        adapt_records(rows, [{**duplicate, "genres": ["unsupported"]}])


def test_unknown_lookup_and_empty_frame_do_not_imply_a_search() -> None:
    rows = pd.DataFrame(
        [{"artistName": "A", "trackName": "T", "albumName": "X", "msPlayed": None}]
    )
    unknown = {
        "artistName": "A",
        "albumName": "X",
        "matched": None,
        "ambiguous": None,
        "genres": [],
        "styles": [],
    }
    with pytest.raises(ValueError, match="lookup rows require"):
        adapt_records(
            rows, [{key: value for key, value in unknown.items() if key != "matched"}]
        )
    rows.loc[0, "msPlayed"] = 0
    result = baseline_report(adapt_records(rows, [unknown]))
    assert result["coverage"]["genre"]["context_states"] == {
        "unavailable_or_incomplete": 1
    }
    assert (
        result["coverage"]["genre"]["labelled"]["any"]["milliseconds"]["value"] is None
    )
    assert (
        baseline_report(adapt_records(rows.iloc[:0], []))["coverage"]["style"][
            "labelled"
        ]["any"]["songs"]["value"]
        is None
    )


def test_no_candidate_requires_explicit_completed_search_scope() -> None:
    rows = pd.DataFrame(
        [{"artistName": "A", "trackName": "T", "albumName": "X", "msPlayed": 1}]
    )
    entry = {
        "artistName": "A",
        "albumName": "X",
        "matched": False,
        "ambiguous": False,
        "genres": [],
        "styles": [],
    }
    for snapshot, state in [
        ([entry], "search_outcome_unknown"),
        (
            [{**entry, "searched_scope": "completed synthetic search"}],
            "no_candidate_in_searched_scope",
        ),
        ([], "unavailable_or_incomplete"),
    ]:
        assert baseline_report(adapt_records(rows, snapshot))["coverage"]["genre"][
            "context_states"
        ] == {state: 1}
    scope = "private sentinel scope"
    local_report = baseline_report(
        adapt_records(rows, [{**entry, "searched_scope": scope}])
    )
    assert scope not in json.dumps(local_report)
    assert "searched_scope" not in json.dumps(local_report).replace(
        "no_candidate_in_searched_scope", ""
    )
    for invalid in ["", " ", 42]:
        with pytest.raises(ValueError, match="searched_scope"):
            adapt_records(rows, [{**entry, "searched_scope": invalid}])
    with pytest.raises(ValueError, match="searched_scope"):
        adapt_records(rows, [{**entry, "matched": True, "searched_scope": "search"}])
    for estimate in [True, False, None]:
        with pytest.raises(ValueError, match="artist_estimate"):
            adapt_records(rows, [{**entry, "artist_estimate": estimate}])


def test_adapted_snapshots_support_paired_independent_reviews() -> None:
    rows = pd.DataFrame(
        [{"artistName": "A", "trackName": "T", "albumName": "X", "msPlayed": 30000}]
    )
    entry = {
        "artistName": "A",
        "albumName": "X",
        "matched": True,
        "ambiguous": False,
        "genres": ["right"],
        "styles": [],
    }
    before = adapt_records(rows, [entry])
    after = adapt_records(rows, [{**entry, "genres": ["wrong"]}])
    reviews = {
        ("A", "T"): SongReview(
            {"X": Reference("confirmed", frozenset({"right"}), frozenset())}, True
        )
    }
    old = evaluate_uniform_sample(before, reviews, "genre", seed=37, draws=1)
    new = evaluate_uniform_sample(after, reviews, "genre", seed=37, draws=1)
    result = compare_uniform_samples(old, new)
    assert result["paired_songs"] == 1
    assert result["net_changes"] == {
        "true_positive": -1,
        "false_positive": 1,
        "false_negative": 1,
    }
    assert result["exact_label_set_accuracy_change"]["interval_95"] == [-1.0, -1.0]


def test_cli_uses_only_explicit_synthetic_files(tmp_path) -> None:
    records = tmp_path / "records.json"
    lookup = tmp_path / "lookup.json"
    records.write_text(
        json.dumps(
            [
                {
                    "artistName": "A",
                    "trackName": "T",
                    "albumName": "X",
                    "msPlayed": 30000,
                },
                {
                    "artistName": "B",
                    "trackName": "T",
                    "albumName": "Y",
                    "msPlayed": 30000,
                },
            ]
        )
    )
    lookup.write_text(
        json.dumps(
            [
                {
                    "artistName": "A",
                    "albumName": "X",
                    "matched": True,
                    "ambiguous": False,
                    "genres": ["g"],
                    "styles": [],
                },
                {
                    "artistName": "B",
                    "albumName": "Y",
                    "matched": False,
                    "ambiguous": False,
                    "genres": [],
                    "styles": [],
                    "searched_scope": "private sentinel scope",
                },
            ]
        )
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "prototypes.classification_baseline",
            "--records",
            str(records),
            "--lookup",
            str(lookup),
            "--seed",
            "37",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    report = json.loads(result.stdout)
    assert report["coverage"]["genre"]["labelled"]["any"]["plays"]["numerator"] == 1
    assert report["coverage"]["style"]["labelled"]["any"]["plays"]["numerator"] == 0
    assert (
        "not verified identity"
        in report["coverage"]["genre"]["interpretation"]["unambiguous"]
    )
    assert (
        "caller-asserted"
        in report["coverage"]["genre"]["interpretation"][
            "no_candidate_in_searched_scope"
        ]
    )
    assert "sample_keys" not in result.stdout
    assert (
        report["coverage"]["genre"]["context_states"]["no_candidate_in_searched_scope"]
        == 1
    )
    assert "private sentinel scope" not in result.stdout
    assert "private sentinel scope" not in result.stderr


@pytest.mark.parametrize(
    "missing", ["artistName", "trackName", "albumName", "msPlayed"]
)
def test_cli_rejects_each_missing_record_key_even_if_another_row_has_it(
    tmp_path, missing
) -> None:
    row = {"artistName": "A", "trackName": "T", "albumName": "X", "msPlayed": 30000}
    incomplete = {key: value for key, value in row.items() if key != missing}
    records, lookup = tmp_path / "records.json", tmp_path / "lookup.json"
    records.write_text(json.dumps([row, incomplete]))
    lookup.write_text("[]")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "prototypes.classification_baseline",
            "--records",
            str(records),
            "--lookup",
            str(lookup),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "every record must contain" in result.stderr


def test_cli_accepts_explicit_null_keys_and_counts_exclusions(tmp_path) -> None:
    rows = [
        {"artistName": None, "trackName": "T", "albumName": "X", "msPlayed": 1},
        {"artistName": "A", "trackName": None, "albumName": "X", "msPlayed": 1},
        {"artistName": "A", "trackName": "T", "albumName": "X", "msPlayed": None},
        {"artistName": "A", "trackName": "T", "albumName": None, "msPlayed": 1},
    ]
    records, lookup = tmp_path / "records.json", tmp_path / "lookup.json"
    records.write_text(json.dumps(rows))
    lookup.write_text("[]")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "prototypes.classification_baseline",
            "--records",
            str(records),
            "--lookup",
            str(lookup),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    coverage = json.loads(result.stdout)["coverage"]["genre"]
    assert coverage["excluded_by_first_reason"] == {
        "missing_artist": 1,
        "missing_track": 1,
        "invalid_duration": 1,
    }
    assert coverage["missing_album_records"] == 1
    assert coverage["context_states"] == {}


@pytest.mark.parametrize("duration", [float("inf"), float("-inf")])
def test_infinite_durations_rejected_but_nan_is_missing(duration) -> None:
    row = {"artistName": "A", "trackName": "T", "albumName": "X", "msPlayed": duration}
    with pytest.raises(ValueError, match="infinite durations"):
        adapt_records(pd.DataFrame([row]), [])
    row["msPlayed"] = float("nan")
    result = baseline_report(adapt_records(pd.DataFrame([row]), []))
    assert result["coverage"]["genre"]["excluded_by_first_reason"] == {
        "invalid_duration": 1
    }


@pytest.mark.parametrize("field", ["artist_role", "originalArtistName"])
def test_expanded_role_fields_rejected_even_when_null(field) -> None:
    row = {
        "artistName": "A",
        "trackName": "T",
        "albumName": "X",
        "msPlayed": 1,
        field: None,
    }
    with pytest.raises(ValueError, match="expanded artist"):
        adapt_records(pd.DataFrame([row]), [])


@pytest.mark.parametrize("field", ["genres", "styles"])
def test_unmatched_rows_cannot_supply_labels(field) -> None:
    rows = pd.DataFrame(
        [{"artistName": "A", "trackName": "T", "albumName": "X", "msPlayed": 1}]
    )
    entry = {
        "artistName": "A",
        "albumName": "X",
        "matched": False,
        "ambiguous": False,
        "genres": [],
        "styles": [],
        field: ["label"],
    }
    with pytest.raises(ValueError, match="labels or ambiguity"):
        adapt_records(rows, [entry])


@pytest.mark.parametrize("field", ["artistName", "albumName"])
def test_lookup_identity_keys_must_not_be_null(field) -> None:
    rows = pd.DataFrame(
        [{"artistName": "A", "trackName": "T", "albumName": "X", "msPlayed": 1}]
    )
    entry = {
        "artistName": "A",
        "albumName": "X",
        "matched": False,
        "ambiguous": False,
        "genres": [],
        "styles": [],
        field: None,
    }
    with pytest.raises(ValueError, match="lookup keys"):
        adapt_records(rows, [entry])
