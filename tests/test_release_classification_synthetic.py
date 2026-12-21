"""Fabricated in-memory release-classification examples only."""

from dataclasses import replace

import pytest

from prototypes.classification_evaluation import (
    Context,
    Record,
    Reference,
    SongReview,
    evaluate_reviews,
)
from prototypes.release_classification import Label, ReleaseCandidate, classify
from src.pipeline.identity_evidence import Identifier, RecordingCandidate


def test_reviewed_recording_and_labels_flow_through_to_provisional_result() -> None:
    identifier = Identifier("recording", "one")
    query = RecordingCandidate(
        "listen",
        titles=("Song",),
        credits=("Artist",),
        albums=("First",),
        identifiers=(identifier,),
        versions=("studio",),
    )
    recording = RecordingCandidate(
        "track",
        titles=("Song",),
        credits=("Artist",),
        albums=("Reissue",),
        identifiers=(identifier,),
        versions=("studio",),
    )
    candidate = ReleaseCandidate(
        recording,
        "release:reissue",
        "non_compilation",
        "confirmed",
        "Reviewed recording identifier",
        "confirmed",
        "Reviewed version",
        (
            Label("genre", "Rock", "supported", "Reviewed track context"),
            Label("style", "Indie", "supported", "Reviewed track context"),
        ),
    )
    result = classify(query, (candidate,), search_scope="synthetic subset")
    assert result.genres == frozenset({"Rock"})
    assert result.styles == frozenset({"Indie"})
    assert result.candidates[0].identity.status == "unresolved"
    assert result.candidates[0].candidate == candidate
    assert {item.disposition for item in result.labels} == {"provisional"}
    observations = {item.field: item for item in result.candidates[0].identity.evidence}
    assert observations["albums"].relation == "different"


def _candidate(
    source: str,
    *,
    compilation: str = "non_compilation",
    identity: str = "confirmed",
    version: str = "confirmed",
    versions: tuple[str, ...] = ("studio",),
    identifiers: tuple[Identifier, ...] = (),
    labels: tuple[Label, ...] = (),
) -> ReleaseCandidate:
    return ReleaseCandidate(
        RecordingCandidate(
            source,
            titles=("Song",),
            credits=("Artist",),
            versions=versions,
            identifiers=identifiers,
        ),
        f"release:{source}",
        compilation,
        identity,
        "fixture review",
        version,
        "fixture review",
        labels,
    )


def _query(**fields: object) -> RecordingCandidate:
    return replace(
        RecordingCandidate(
            "listen", titles=("Song",), credits=("Artist",), versions=("studio",)
        ),
        **fields,
    )


def test_names_and_unreviewed_or_conflicting_versions_never_transfer() -> None:
    query = RecordingCandidate(
        "listen",
        titles=("Song",),
        credits=("Artist",),
        versions=("studio",),
        identifiers=(Identifier("recording", "one"),),
    )
    label = Label("genre", "Rock", "supported", "fixture review")
    namesake = _candidate("namesake", identity="unresolved", labels=(label,))
    remix = _candidate(
        "remix",
        versions=("remix",),
        identifiers=(Identifier("recording", "one"),),
        labels=(label,),
    )
    unknown_version = _candidate(
        "unknown version", version="unresolved", labels=(label,)
    )
    conflicting_id = _candidate(
        "different identifier",
        identifiers=(Identifier("recording", "two"),),
        labels=(label,),
    )
    mixed_versions = _candidate(
        "mixed versions", versions=("studio", "remix"), labels=(label,)
    )
    result = classify(
        query,
        (namesake, remix, unknown_version, conflicting_id, mixed_versions),
        search_scope="fixture",
    )
    assert result.genres == frozenset()
    assert all(not candidate.eligible for candidate in result.candidates)
    assert [item.disposition for item in result.labels] == ["unresolved"] * 5
    assert any(
        item.field == "versions" and item.relation == "different"
        for item in result.candidates[1].identity.evidence
    )


def test_compilation_preference_is_per_kind_and_unknown_is_not_non_compilation() -> (
    None
):
    query = _query()
    originals = _candidate(
        "original", labels=(Label("genre", "Rock", "supported", "review"),)
    )
    compilation = _candidate(
        "compilation",
        compilation="compilation",
        labels=(
            Label("genre", "Pop", "supported", "review"),
            Label("style", "Indie", "supported", "review"),
        ),
    )
    unknown = _candidate(
        "unknown",
        compilation="unknown",
        labels=(Label("style", "Alternative", "supported", "review"),),
    )
    result = classify(query, (originals, compilation, unknown), search_scope="fixture")
    assert result.genres == frozenset({"Rock"})
    assert result.styles == frozenset({"Indie"})
    assert [label.disposition for label in result.labels] == [
        "provisional",
        "alternative",
        "provisional",
        "unresolved",
    ]
    fallback = classify(query, (compilation, unknown), search_scope="fixture")
    assert fallback.genres == frozenset({"Pop"})
    assert fallback.styles == frozenset({"Indie"})


@pytest.mark.parametrize("field", ["titles", "credits"])
def test_confirmed_caller_assessment_cannot_override_clear_disagreement(
    field: str,
) -> None:
    query = RecordingCandidate(
        "listen", titles=("Song",), credits=("Artist A",), versions=("studio",)
    )
    candidate = _candidate(
        "candidate", labels=(Label("genre", "Rock", "supported", "review"),)
    )
    recording = replace(candidate.recording, titles=("Song",), credits=("Artist A",))
    recording = replace(recording, **{field: ("Different",)})
    candidate = replace(candidate, recording=recording)
    result = classify(query, (candidate,), search_scope="fixture")
    assert result.genres == frozenset()
    assert result.labels[0].disposition == "unresolved"
    assert not result.candidates[0].eligible
    assert (
        next(
            item
            for item in result.candidates[0].identity.evidence
            if item.field == field
        ).relation
        == "different"
    )


@pytest.mark.parametrize("field", ["titles", "credits"])
def test_partially_overlapping_title_or_credit_sets_remain_unresolved(
    field: str,
) -> None:
    query = RecordingCandidate(
        "listen", titles=("Song",), credits=("Artist",), versions=("studio",)
    )
    label = Label("genre", "Rock", "supported", "review")
    candidate = _candidate("candidate", labels=(label,))
    original = getattr(candidate.recording, field)[0]
    candidate = replace(
        candidate,
        recording=replace(candidate.recording, **{field: (original, "Additional")}),
    )
    result = classify(query, (candidate,), search_scope="fixture")
    assert result.genres == frozenset()
    assert result.labels[0].disposition == "unresolved"


@pytest.mark.parametrize("field", ["titles", "credits"])
@pytest.mark.parametrize("missing_side", ["query", "candidate", "both"])
@pytest.mark.parametrize("missing", [(), (" ",)])
def test_missing_title_or_credit_never_transfers_labels(
    field: str, missing_side: str, missing: tuple[str, ...]
) -> None:
    query = RecordingCandidate(
        "listen", titles=("Song",), credits=("Artist",), versions=("studio",)
    )
    candidate = _candidate(
        "candidate", labels=(Label("genre", "Rock", "supported", "review"),)
    )
    if missing_side in ("query", "both"):
        query = replace(query, **{field: missing})
    if missing_side in ("candidate", "both"):
        candidate = replace(
            candidate, recording=replace(candidate.recording, **{field: missing})
        )
    result = classify(query, (candidate,), search_scope="fixture")
    assert result.genres == frozenset()
    assert result.labels[0].disposition == "unresolved"
    assert not result.candidates[0].eligible
    assert (
        next(
            item
            for item in result.candidates[0].identity.evidence
            if item.field == field
        ).relation
        == "unknown"
    )


def test_partially_overlapping_collaboration_credits_remain_unresolved() -> None:
    query = RecordingCandidate(
        "listen", titles=("Song",), credits=("Artist A",), versions=("studio",)
    )
    candidate = _candidate(
        "collaboration", labels=(Label("genre", "Rock", "supported", "review"),)
    )
    candidate = replace(
        candidate,
        recording=replace(candidate.recording, credits=("Artist A", "Artist B")),
    )
    result = classify(query, (candidate,), search_scope="fixture")
    assert result.genres == frozenset()
    assert result.labels[0].disposition == "unresolved"
    assert (
        next(
            item
            for item in result.candidates[0].identity.evidence
            if item.field == "credits"
        ).relation
        == "overlap"
    )


@pytest.mark.parametrize(
    "query_versions,candidate_versions", [((), ("remix",)), (("studio",), ()), ((), ())]
)
def test_confirmed_version_with_missing_observation_remains_unresolved(
    query_versions: tuple[str, ...], candidate_versions: tuple[str, ...]
) -> None:
    query = _query(versions=query_versions)
    candidate = _candidate(
        "release",
        versions=candidate_versions,
        labels=(Label("genre", "Rock", "supported", "review"),),
    )
    result = classify(query, (candidate,), search_scope="fixture")
    assert result.genres == frozenset()
    assert result.labels[0].disposition == "unresolved"


def test_overlapping_identifiers_are_ambiguous_even_with_a_shared_identifier() -> None:
    one = Identifier("recording", "one")
    two = Identifier("recording", "two")
    query = _query(identifiers=(one,))
    candidate = _candidate(
        "ambiguous",
        identifiers=(one, two),
        labels=(Label("genre", "Rock", "supported", "review"),),
    )
    result = classify(query, (candidate,), search_scope="fixture")
    assert not result.candidates[0].eligible
    assert result.genres == frozenset()
    assert result.labels[0].disposition == "unresolved"
    assert (
        next(
            item
            for item in result.candidates[0].identity.evidence
            if item.field == "identifier:recording"
        ).relation
        == "overlap"
    )


def test_identical_multiple_identifiers_remain_ambiguous() -> None:
    identifiers = (Identifier("recording", "one"), Identifier("recording", "two"))
    query = _query(identifiers=identifiers)
    candidate = _candidate(
        "ambiguous",
        identifiers=identifiers,
        labels=(Label("genre", "Rock", "supported", "review"),),
    )
    result = classify(query, (candidate,), search_scope="fixture")
    assert result.genres == frozenset()
    assert result.labels[0].disposition == "unresolved"


def test_multiple_identifiers_on_only_one_side_remain_ambiguous() -> None:
    identifiers = (Identifier("recording", "one"), Identifier("recording", "two"))
    query = _query()
    candidate = _candidate(
        "ambiguous",
        identifiers=identifiers,
        labels=(Label("genre", "Rock", "supported", "review"),),
    )
    result = classify(query, (candidate,), search_scope="fixture")
    assert result.genres == frozenset()
    assert result.labels[0].disposition == "unresolved"


def test_identical_multi_version_sets_remain_ambiguous() -> None:
    query = _query(versions=("studio", "remix"))
    candidate = _candidate(
        "ambiguous",
        versions=("studio", "remix"),
        labels=(Label("genre", "Rock", "supported", "review"),),
    )
    result = classify(query, (candidate,), search_scope="fixture")
    assert result.genres == frozenset()
    assert result.labels[0].disposition == "unresolved"


def test_unknown_compilation_evidence_is_not_preferred_or_fallback() -> None:
    query = _query()
    unknown = _candidate(
        "unknown",
        compilation="unknown",
        labels=(Label("genre", "Rock", "supported", "review"),),
    )
    result = classify(query, (unknown,), search_scope="fixture")
    assert result.genres == frozenset()
    assert result.labels[0].disposition == "unresolved"


def test_unknown_compilation_stays_unresolved_even_with_non_compilation() -> None:
    query = _query()
    original = _candidate(
        "original", labels=(Label("genre", "Rock", "supported", "review"),)
    )
    unknown = _candidate(
        "unknown",
        compilation="unknown",
        labels=(Label("genre", "Pop", "supported", "review"),),
    )
    result = classify(query, (original, unknown), search_scope="fixture")
    assert result.genres == frozenset({"Rock"})
    assert [item.disposition for item in result.labels] == ["provisional", "unresolved"]


def test_unresolved_non_compilation_does_not_suppress_compilation_fallback() -> None:
    query = _query()
    label = Label("genre", "Rock", "supported", "review")
    uncertain = _candidate("uncertain", identity="unresolved", labels=(label,))
    fallback = _candidate("fallback", compilation="compilation", labels=(label,))
    result = classify(query, (uncertain, fallback), search_scope="fixture")
    assert result.genres == frozenset({"Rock"})
    assert [item.disposition for item in result.labels] == ["unresolved", "provisional"]


def test_shared_title_with_different_credits_remains_visible_and_unresolved() -> None:
    query = RecordingCandidate(
        "listen", titles=("Song",), credits=("Artist A",), versions=("studio",)
    )
    label = Label("genre", "Pop", "supported", "release review")
    cover = replace(
        _candidate("cover", identity="rejected", labels=(label,)),
        recording=RecordingCandidate(
            "cover track",
            titles=("Song",),
            credits=("Artist B",),
            versions=("studio",),
        ),
    )
    result = classify(query, (cover,), search_scope="fixture")
    assert result.genres == frozenset()
    assert result.labels[0].disposition == "unresolved"
    assert result.candidates[0].candidate.identity == "rejected"
    assert any(
        item.field == "credits" and item.relation == "different"
        for item in result.candidates[0].identity.evidence
    )


def test_duplicate_editions_do_not_vote_and_all_observations_are_retained() -> None:
    query = _query()
    rock = Label("genre", "Rock", "supported", "review")
    pop = Label("genre", "Pop", "supported", "review")
    uncertain = Label("style", "Folk", "unresolved", "insufficient evidence")
    unsupported = Label("style", "Metal", "unsupported", "review")
    first = _candidate("first", labels=(rock, uncertain, unsupported))
    second = _candidate("second", labels=(pop,))
    duplicate = replace(first, release_source="release:second-edition")
    baseline = classify(query, (first, second), search_scope="fixture")
    result = classify(query, (first, second, duplicate), search_scope="fixture")
    assert result.genres == baseline.genres
    assert result.styles == baseline.styles
    assert result.labels[:4] == baseline.labels
    assert result.genres == frozenset({"Rock", "Pop"})
    assert result.styles == frozenset()
    assert len(result.labels) == 7
    assert [item.disposition for item in result.labels[:3]] == [
        "provisional",
        "unresolved",
        "unsupported",
    ]
    assert result.candidates[2].candidate.release_source == "release:second-edition"


def test_duplicate_compilations_do_not_overrule_non_compilation_preference() -> None:
    query = _query()
    original = _candidate(
        "original", labels=(Label("genre", "Rock", "supported", "review"),)
    )
    compilation = _candidate(
        "compilation",
        compilation="compilation",
        labels=(
            Label("genre", "Pop", "supported", "review"),
            Label("style", "Indie", "supported", "review"),
        ),
    )
    baseline = classify(query, (original, compilation), search_scope="fixture")
    editions = tuple(
        replace(compilation, release_source=f"release:edition-{index}")
        for index in range(5)
    )
    result = classify(query, (original, compilation, *editions), search_scope="fixture")
    assert result.genres == baseline.genres == frozenset({"Rock"})
    assert result.styles == baseline.styles == frozenset({"Indie"})
    assert result.labels[:3] == baseline.labels
    assert len(result.labels) == 13
    assert [item.disposition for item in result.labels[3:]] == [
        "alternative",
        "provisional",
    ] * 5


def test_provisional_result_can_be_evaluated_against_independent_synthetic_review() -> (
    None
):
    query = _query()
    release = _candidate(
        "release",
        labels=(
            Label("genre", "Rock", "supported", "review"),
            Label("genre", "Wrong", "supported", "review"),
            Label("style", "Indie", "supported", "review"),
        ),
    )
    result = classify(query, (release,), search_scope="fixture")
    context = Context(
        "fixture", match="matched", genres=result.genres, styles=result.styles
    )
    records = [Record("Artist", "Song", 30_000, context)]
    reviews = {
        ("Artist", "Song"): SongReview(
            {
                "fixture": Reference(
                    "confirmed", frozenset({"Rock"}), frozenset({"Indie"})
                )
            },
            True,
        )
    }
    genre = evaluate_reviews(records, reviews, "genre")
    style = evaluate_reviews(records, reviews, "style")
    assert genre["micro_precision"]["value"] == 0.5
    assert genre["micro_recall"]["value"] == 1
    assert style["micro_precision"]["value"] == 1


def test_empty_scope_and_invalid_inputs_do_not_imply_source_absence() -> None:
    query = RecordingCandidate("listen")
    empty = classify(query, (), search_scope="incomplete synthetic subset")
    assert empty.candidates == ()
    assert empty.genres == empty.styles == frozenset()
    assert empty.search_scope == "incomplete synthetic subset"
    with pytest.raises(ValueError):
        classify(query, (), search_scope=" ")
    with pytest.raises(ValueError):
        _candidate("invalid", compilation="not tagged")
    with pytest.raises(ValueError):
        Label("genre", "Rock", "supported", " ")
