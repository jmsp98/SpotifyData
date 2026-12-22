"""Synthetic approval boundary and deliberately conservative positive path."""

from dataclasses import replace

import pytest

from prototypes.classification_flow import (
    CurrentIdentityApproval,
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
    recording_id = Identifier("fixture-recording", "one")
    query = Observation(
        Identifier("fixture-listen", "one"),
        RecordingCandidate(
            "listen", ("Song",), (recording_id,), ("Artist",), versions=("studio",)
        ),
    )
    candidate = ReleaseCandidate(
        replace(query.description, source="track"),
        "fixture release",
        "non_compilation",
        "confirmed",
        "identity review",
        "confirmed",
        "version review",
        (Label("genre", "Rock", "supported", "label review"),),
    )
    return SyntheticRecord(
        query,
        (ReleaseObservation(Identifier("fixture-release", "one"), candidate),),
        30_000,
        "fabricated subset",
    )


def _approval(record: SyntheticRecord) -> CurrentIdentityApproval:
    review = run((record,)).records[0].review
    return CurrentIdentityApproval(
        record.query, record.candidates[0], review, "reviewed now"
    )


def _assert_unresolved(result) -> None:
    assert result.genre.provisional == Measures(0, 0, 0)
    assert result.genre.unresolved == result.genre.total
    assert result.genre.labels == {}
    assert all(item.provisional_label is None for item in result.records)


def test_current_approval_allows_one_provisional_label_with_provenance_and_denominator() -> (
    None
):
    record = _record()
    approval = _approval(record)
    other = replace(
        record,
        query=replace(record.query, key=Identifier("fixture-listen", "two")),
        duration_ms=29_999,
        candidates=(),
    )
    result = run((record, other), approvals=(approval,))
    label = result.records[0].provisional_label
    assert label.label == record.candidates[0].release.labels[0]
    assert label.candidate == record.candidates[0]
    assert label.approval == approval
    assert result.records[0].genre_state == "provisional"
    assert (
        result.records[0].style_state
        == result.records[0].artist_estimate_state
        == "unresolved"
    )
    assert result.genre.total == Measures(2, 1, 59_999)
    assert (
        result.genre.provisional
        == result.genre.labels["Rock"]
        == Measures(1, 1, 30_000)
    )
    assert result.genre.unresolved == Measures(1, 0, 29_999)
    assert result.style.total == result.style.unresolved == result.genre.total


def test_approval_is_bound_to_complete_current_observations_and_review() -> None:
    record = _record()
    approval = _approval(record)
    candidate = record.candidates[0]
    changes = (
        replace(
            record,
            query=replace(
                record.query,
                description=replace(record.query.description, albums=("changed",)),
            ),
        ),
        replace(
            record,
            candidates=(
                replace(
                    candidate,
                    release=replace(candidate.release, release_source="changed"),
                ),
            ),
        ),
        replace(record, search_scope="changed scope"),
        replace(
            record,
            candidates=(
                replace(
                    candidate,
                    release=replace(
                        candidate.release,
                        labels=(Label("genre", "Pop", "supported", "changed review"),),
                    ),
                ),
            ),
        ),
        replace(
            record,
            candidates=(replace(candidate, key=Identifier("fixture-release", "two")),),
        ),
    )
    for changed in changes:
        _assert_unresolved(run((changed,), approvals=(approval,)))


def test_duplicate_approvals_abstain_even_when_each_snapshot_matches() -> None:
    record = _record()
    approval = _approval(record)
    _assert_unresolved(run((record,), approvals=(approval, approval)))
    _assert_unresolved(
        run(
            (record,),
            approvals=(approval, replace(approval, rationale="another review")),
        )
    )


@pytest.mark.parametrize("decision", ["confirmed", "rejected"])
def test_historical_decision_and_stale_approval_do_not_authorise(decision: str) -> None:
    record = _record()
    history = (
        HistoricalDecision(record.query.key, record.candidates[0].key, decision),
    )
    stale_approval = _approval(record)
    _assert_unresolved(run((record,), history=history))
    _assert_unresolved(run((record,), history=history, approvals=(stale_approval,)))


def test_historical_rejection_blocks_even_matching_current_approval() -> None:
    record = _record()
    history = (
        HistoricalDecision(record.query.key, record.candidates[0].key, "rejected"),
    )
    current_review = run((record,), history=history).records[0].review
    approval = CurrentIdentityApproval(
        record.query, record.candidates[0], current_review, "reviewed now"
    )
    result = run((record,), history=history, approvals=(approval,))
    assert result.records[0].review == approval.review
    assert result.records[0].review.candidates[0].historical_decision == "rejected"
    _assert_unresolved(result)


def test_current_approval_can_reconfirm_historical_confirmation() -> None:
    record = _record()
    history = (
        HistoricalDecision(record.query.key, record.candidates[0].key, "confirmed"),
    )
    review = run((record,), history=history).records[0].review
    approval = CurrentIdentityApproval(
        record.query, record.candidates[0], review, "reviewed now"
    )
    result = run((record,), history=history, approvals=(approval,))
    assert result.records[0].review == approval.review
    assert (
        result.records[0].review.candidates[0].decision_status == "needs_reconfirmation"
    )
    assert result.genre.labels == {"Rock": Measures(1, 1, 30_000)}


def test_style_can_be_reported_without_a_genre() -> None:
    record = _record()
    candidate = record.candidates[0]
    release = replace(
        candidate.release, labels=(Label("style", "Indie", "supported", "review"),)
    )
    record = replace(record, candidates=(replace(candidate, release=release),))
    result = run((record,), approvals=(_approval(record),))
    assert result.records[0].style_state == "provisional"
    assert result.genre.total == result.genre.unresolved == Measures(1, 1, 30_000)
    assert result.style.labels == {"Indie": Measures(1, 1, 30_000)}


def test_genre_and_style_together_abstain_under_single_label_limit() -> None:
    record = _record()
    candidate = record.candidates[0]
    release = replace(
        candidate.release,
        labels=candidate.release.labels
        + (Label("style", "Indie", "supported", "review"),),
    )
    record = replace(record, candidates=(replace(candidate, release=release),))
    result = run((record,), approvals=(_approval(record),))
    _assert_unresolved(result)
    assert result.style.unresolved == result.style.total
    assert result.style.labels == {}


@pytest.mark.parametrize("side", ["query", "candidate"])
def test_missing_observation_keys_abstain_even_with_matching_approval(
    side: str,
) -> None:
    record = _record()
    if side == "query":
        record = replace(record, query=replace(record.query, key=None))
    else:
        record = replace(record, candidates=(replace(record.candidates[0], key=None),))
    result = run((record,), approvals=(_approval(record),))
    assert result.records[0].review.missing_keys
    _assert_unresolved(result)


@pytest.mark.parametrize("side", ["query", "candidate"])
def test_additional_identifier_without_counterpart_abstains(side: str) -> None:
    record = _record()
    extra = Identifier("other-namespace", "extra")
    if side == "query":
        description = record.query.description
        record = replace(
            record,
            query=replace(
                record.query,
                description=replace(
                    description, identifiers=description.identifiers + (extra,)
                ),
            ),
        )
    else:
        candidate = record.candidates[0]
        release = candidate.release
        recording = replace(
            release.recording, identifiers=release.recording.identifiers + (extra,)
        )
        record = replace(
            record,
            candidates=(
                replace(candidate, release=replace(release, recording=recording)),
            ),
        )
    result = run((record,), approvals=(_approval(record),))
    assert any(
        item.field == "identifier:other-namespace" and item.relation == "unknown"
        for item in result.records[0].review.candidates[0].evidence.evidence
    )
    _assert_unresolved(result)


def test_multiple_matching_identifier_namespaces_are_eligible() -> None:
    record = _record()
    extra = Identifier("other-namespace", "same")
    description = record.query.description
    candidate = record.candidates[0]
    release = candidate.release
    record = replace(
        record,
        query=replace(
            record.query,
            description=replace(
                description, identifiers=description.identifiers + (extra,)
            ),
        ),
        candidates=(
            replace(
                candidate,
                release=replace(
                    release,
                    recording=replace(
                        release.recording,
                        identifiers=release.recording.identifiers + (extra,),
                    ),
                ),
            ),
        ),
    )
    result = run((record,), approvals=(_approval(record),))
    assert result.genre.labels == {"Rock": Measures(1, 1, 30_000)}


@pytest.mark.parametrize("duration", [30_000, 29_999])
def test_repeated_occurrence_key_cannot_reuse_approval(duration: int) -> None:
    record = _record()
    other = replace(record, duration_ms=duration)
    result = run((record, other), approvals=(_approval(record),))
    assert result.genre.total == Measures(
        2, 1 + (duration >= 30_000), 30_000 + duration
    )
    _assert_unresolved(result)


def test_repeated_occurrence_key_abstains_even_with_distinct_approvals() -> None:
    record = _record()
    candidate = record.candidates[0]
    other = replace(
        record,
        candidates=(replace(candidate, key=Identifier("fixture-release", "two")),),
    )
    result = run((record, other), approvals=(_approval(record), _approval(other)))
    _assert_unresolved(result)


def test_distinct_occurrence_keys_require_separate_approvals() -> None:
    record = _record()
    other = replace(
        record, query=replace(record.query, key=Identifier("fixture-listen", "two"))
    )
    result = run((record, other), approvals=(_approval(record),))
    assert result.records[0].genre_state == "provisional"
    assert result.records[1].genre_state == "unresolved"
    result = run((record, other), approvals=(_approval(record), _approval(other)))
    assert result.genre.labels == {"Rock": Measures(2, 2, 60_000)}


@pytest.mark.parametrize("side", ["query", "candidate"])
def test_approval_pair_must_match_even_when_review_is_current(side: str) -> None:
    record = _record()
    approval = _approval(record)
    if side == "query":
        approval = replace(
            approval, query=replace(record.query, key=Identifier("other", "query"))
        )
    else:
        approval = replace(
            approval,
            candidate=replace(
                record.candidates[0], key=Identifier("other", "candidate")
            ),
        )
    _assert_unresolved(run((record,), approvals=(approval,)))


@pytest.mark.parametrize(
    "case",
    [
        "ambiguous",
        "duplicates",
        "namesake",
        "remix",
        "unknown",
        "conflict",
        "rejected",
        "version",
        "unreviewed_label",
        "unsupported_label",
        "compilation",
        "identifier_conflict",
        "self_pair",
    ],
)
def test_hard_negatives_abstain_even_with_current_approval(case: str) -> None:
    record = _record()
    candidate = record.candidates[0]
    release = candidate.release
    if case in ("ambiguous", "duplicates"):
        second = replace(candidate, key=Identifier("fixture-release", "two"))
        record = replace(record, candidates=(candidate, second))
    elif case == "namesake":
        recording = replace(release.recording, identifiers=())
        record = replace(
            record,
            candidates=(
                replace(candidate, release=replace(release, recording=recording)),
            ),
        )
    elif case == "remix":
        recording = replace(release.recording, versions=("remix",))
        record = replace(
            record,
            candidates=(
                replace(candidate, release=replace(release, recording=recording)),
            ),
        )
    elif case == "identifier_conflict":
        recording = replace(
            release.recording,
            identifiers=(
                Identifier("fixture-recording", "one"),
                Identifier("fixture-recording", "two"),
            ),
        )
        record = replace(
            record,
            candidates=(
                replace(candidate, release=replace(release, recording=recording)),
            ),
        )
    elif case == "self_pair":
        record = replace(record, candidates=(replace(candidate, key=record.query.key),))
    else:
        fields = {
            "unknown": {"compilation": "unknown"},
            "compilation": {"compilation": "compilation"},
            "conflict": {
                "labels": release.labels
                + (Label("genre", "Pop", "supported", "different review"),)
            },
            "rejected": {"identity": "rejected"},
            "version": {"version": "unresolved"},
            "unreviewed_label": {
                "labels": (Label("genre", "Rock", "unresolved", "not reviewed"),)
            },
            "unsupported_label": {
                "labels": (Label("genre", "Rock", "unsupported", "not supported"),)
            },
        }
        record = replace(
            record,
            candidates=(replace(candidate, release=replace(release, **fields[case])),),
        )
    _assert_unresolved(run((record,), approvals=(_approval(record),)))
