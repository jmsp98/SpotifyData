"""Synthetic end-to-end abstention and identity evidence tests."""

from dataclasses import asdict, replace

import pytest

from prototypes.classification_flow import (
    FlowResult,
    HistoricalDecision,
    Measures,
    ReleaseObservation,
    SyntheticRecord,
    run,
)
from prototypes.release_classification import Label, ReleaseCandidate
from src.pipeline.identity_evidence import Identifier, RecordingCandidate
from src.pipeline.identity_review import Observation


def _record() -> SyntheticRecord:
    query = Observation(
        Identifier("history", "one"),
        RecordingCandidate(
            "listen",
            ("Song",),
            credits=("Artist",),
            albums=("First",),
            editions=("original",),
            versions=("studio",),
        ),
    )
    candidate = ReleaseCandidate(
        RecordingCandidate(
            "track",
            ("Song",),
            credits=("Artist",),
            albums=("First",),
            editions=("original",),
            versions=("studio",),
        ),
        "release:first",
        "non_compilation",
        "confirmed",
        "current identity review",
        "confirmed",
        "current version review",
        (Label("genre", "Rock", "supported", "track review"),),
    )
    return SyntheticRecord(
        query,
        (ReleaseObservation(Identifier("release", "one"), candidate),),
        30000,
        "fixture subset",
    )


def _assert_abstains(result: FlowResult) -> None:
    assert all(
        item.genre_state == item.style_state == "unresolved" for item in result.records
    )
    assert all(item.artist_estimate_state == "unresolved" for item in result.records)
    for kind in (result.genre, result.style):
        assert kind.provisional == Measures(0, 0, 0)
        assert kind.labels == {}
        assert kind.unresolved == kind.total


@pytest.mark.parametrize("decision", ["confirmed", "rejected"])
@pytest.mark.parametrize("current", ["confirmed", "unresolved", "rejected"])
def test_historical_and_current_assertions_cannot_authorise_transfer(
    decision: str, current: str
) -> None:
    record = _record()
    observation = record.candidates[0]
    candidate = replace(observation.release, identity=current)
    record = replace(record, candidates=(replace(observation, release=candidate),))
    result = run(
        (record,),
        history=(HistoricalDecision(record.query.key, observation.key, decision),),
    )
    item = result.records[0]
    assert item.review.candidates[0].historical_decision == decision
    assert item.review.candidates[0].decision_status == "needs_reconfirmation"
    assert item.review.candidates[0].evidence.status == "unresolved"
    assert item.caller_asserted_record.candidates[0].release.identity == current
    assert (
        item.caller_asserted_record.candidates[0].release.labels[0].rationale
        == "track review"
    )
    assert (
        item.caller_asserted_record.candidates[0].release.labels[0].support
        == "supported"
    )
    assert not hasattr(item, "record")
    assert not hasattr(item, "classification")
    _assert_abstains(result)


def test_unambiguous_confirmation_without_history_still_abstains() -> None:
    result = run((_record(),))
    assert result.records[0].review.status == "candidates_for_review"
    assert result.records[0].review.candidates[0].historical_decision is None
    _assert_abstains(result)


def test_aggregates_exclude_caller_assertions_and_keep_input_provenance() -> None:
    record = _record()
    result = run((record,))
    item = result.records[0]
    assert item.caller_asserted_record == record
    assert item.caller_asserted_record.candidates[0].release.identity == "confirmed"
    assert (
        item.caller_asserted_record.candidates[0].release.labels[0].support
        == "supported"
    )
    assert item.review.search_scope == "fixture subset"
    assert item.review.candidates[0].evidence.status == "unresolved"
    assert not hasattr(item, "classification")
    expected = {
        "total": {"records": 1, "plays": 1, "milliseconds": 30000},
        "provisional": {"records": 0, "plays": 0, "milliseconds": 0},
        "unresolved": {"records": 1, "plays": 1, "milliseconds": 30000},
        "labels": {},
    }
    assert asdict(result.genre) == asdict(result.style) == expected
    _assert_abstains(result)


def test_ambiguous_candidates_conflicting_labels_and_duplicate_source_keep_provenance() -> (
    None
):
    record = _record()
    first = record.candidates[0]
    other = replace(
        first.release, labels=(Label("genre", "Pop", "supported", "other review"),)
    )
    duplicate_source = ReleaseObservation(Identifier("release", "two"), other)
    candidates = (first, duplicate_source)
    result = run((replace(record, candidates=candidates),))
    item = result.records[0]
    assert item.review.ambiguous
    assert [entry.key for entry in item.review.candidates] == [
        first.key,
        duplicate_source.key,
    ]
    assert [
        entry.release.release_source for entry in item.caller_asserted_record.candidates
    ] == [
        "release:first",
        "release:first",
    ]
    assert [
        entry.release.labels[0].value
        for entry in item.caller_asserted_record.candidates
    ] == [
        "Rock",
        "Pop",
    ]
    assert result.genre.total == run((record,)).genre.total == Measures(1, 1, 30000)
    _assert_abstains(result)


@pytest.mark.parametrize(
    "field,value",
    [
        ("albums", ("Different album",)),
        ("editions", ("different edition",)),
        ("versions", ("live",)),
        ("credits", ("Different artist",)),
    ],
)
def test_conflicting_context_is_preserved_and_never_transfers(
    field: str, value: tuple[str, ...]
) -> None:
    record = _record()
    observation = record.candidates[0]
    recording = replace(observation.release.recording, **{field: value})
    candidate = replace(observation.release, recording=recording)
    record = replace(record, candidates=(replace(observation, release=candidate),))
    result = run((record,))
    evidence = result.records[0].review.candidates[0].evidence.evidence
    assert (
        next(item for item in evidence if item.field == field).relation == "different"
    )
    _assert_abstains(result)


@pytest.mark.parametrize("compilation", ["compilation", "non_compilation", "unknown"])
def test_compilation_states_are_retained_without_preference_or_fallback(
    compilation: str,
) -> None:
    record = _record()
    observation = record.candidates[0]
    candidate = replace(observation.release, compilation=compilation)
    result = run(
        (replace(record, candidates=(replace(observation, release=candidate),)),)
    )
    assert (
        result.records[0].caller_asserted_record.candidates[0].release.compilation
        == compilation
    )
    _assert_abstains(result)


def test_denominators_include_each_record_once_including_short_and_empty() -> None:
    record = _record()
    result = run(
        (
            replace(record, duration_ms=29999),
            replace(record, candidates=(), duration_ms=30000),
            replace(record, duration_ms=0),
            replace(record, duration_ms=3600000),
        )
    )
    assert result.records[1].review.status == "no_candidates"
    assert result.genre.total == result.style.total == Measures(4, 2, 3659999)
    _assert_abstains(result)
    empty = run(())
    assert empty.genre.total == Measures(0, 0, 0)
    _assert_abstains(empty)


@pytest.mark.parametrize("duration", [-1, 3600001, True, None, 1.0])
def test_invalid_or_excluded_durations_are_rejected(duration: object) -> None:
    with pytest.raises(ValueError, match="duration"):
        run((replace(_record(), duration_ms=duration),))


def test_missing_keys_and_empty_scope_do_not_create_identity() -> None:
    record = _record()
    record = replace(
        record,
        query=replace(record.query, key=None),
        candidates=(replace(record.candidates[0], key=None),),
    )
    result = run((record,))
    assert result.records[0].review.missing_keys
    assert result.records[0].review.candidates[0].decision_status == "unavailable"
    _assert_abstains(result)
    with pytest.raises(ValueError, match="scope"):
        run((replace(record, search_scope=" "),))


def test_historical_pair_direction_and_unrelated_pairs_are_isolated() -> None:
    record = _record()
    second = replace(record.candidates[0], key=Identifier("release", "two"))
    history = (
        HistoricalDecision(second.key, record.query.key, "rejected"),
        HistoricalDecision(record.query.key, record.candidates[0].key, "confirmed"),
    )
    result = run(
        (replace(record, candidates=(record.candidates[0], second)),), history=history
    )
    assert [
        item.historical_decision for item in result.records[0].review.candidates
    ] == ["confirmed", "rejected"]
    _assert_abstains(result)
    with pytest.raises(ValueError, match="duplicate"):
        run(
            (),
            history=history
            + (HistoricalDecision(record.query.key, second.key, "confirmed"),),
        )


def test_duplicate_observation_keys_are_rejected() -> None:
    record = _record()
    with pytest.raises(ValueError, match="distinct"):
        run((replace(record, candidates=record.candidates * 2),))
