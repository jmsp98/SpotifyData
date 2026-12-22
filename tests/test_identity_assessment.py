"""Synthetic tests for the standalone, non-authorising identity assessment."""

from dataclasses import replace

import pytest

from src.pipeline.identity_assessment import IdentitySnapshot, assess_identity
from src.pipeline.identity_evidence import (
    ArtistCandidate,
    Identifier,
    RecordingCandidate,
)
from src.pipeline.identity_review import Observation


def artist_snapshot() -> IdentitySnapshot:
    identifier = Identifier("artist", "1")
    return IdentitySnapshot(
        kind="artist",
        query=Observation(
            Identifier("observation", "query"),
            ArtistCandidate("query", ("Echo",), (identifier,), kind="person"),
        ),
        candidates=(
            Observation(
                Identifier("observation", "candidate"),
                ArtistCandidate("candidate", ("Echo",), (identifier,), kind="person"),
            ),
        ),
        selected=Identifier("observation", "candidate"),
        field="genre",
        value="synthetic label",
        search_scope="synthetic subset",
    )


def test_unchanged_snapshot_is_only_unresolved_evidence() -> None:
    snapshot = artist_snapshot()
    assessment = assess_identity(snapshot, snapshot)
    assert assessment.status == "needs_review"
    assert assessment.blockers == ()
    assert assessment.evidence.status == "unresolved"
    assert not hasattr(assessment, "approved")
    assert not hasattr(assessment, "confirmed")


@pytest.mark.parametrize(
    "part", ["query", "candidate", "selection", "field", "value", "scope", "set"]
)
def test_any_binding_change_is_stale(part: str) -> None:
    old = artist_snapshot()
    candidate = old.candidates[0]
    if part == "query":
        current = replace(
            old,
            query=replace(
                old.query, description=replace(old.query.description, names=(" ECHO ",))
            ),
        )
    elif part == "candidate":
        current = replace(
            old,
            candidates=(
                replace(
                    candidate,
                    description=replace(candidate.description, source="changed"),
                ),
            ),
        )
    elif part == "selection":
        current = replace(old, selected=Identifier("observation", "other"))
    elif part == "field":
        current = replace(old, field="style")
    elif part == "value":
        current = replace(old, value="another label")
    elif part == "scope":
        current = replace(old, search_scope="another scope")
    else:
        current = replace(
            old,
            candidates=old.candidates
            + (Observation(Identifier("observation", "other"), candidate.description),),
        )
    assert assess_identity(old, current).status == "stale"
    assert "snapshot_changed" in assess_identity(old, current).blockers


def test_namesake_and_kind_conflicts_are_not_overridden_by_a_shared_identifier() -> (
    None
):
    snapshot = artist_snapshot()
    candidate = snapshot.candidates[0]
    description = replace(
        candidate.description,
        identifiers=(Identifier("artist", "1"), Identifier("artist", "2")),
        kind="group",
    )
    snapshot = replace(
        snapshot, candidates=(replace(candidate, description=description),)
    )
    result = assess_identity(snapshot, snapshot)
    assert result.status == "blocked"
    assert "identifier_conflict" in result.blockers
    assert "artist_kind_conflict" in result.blockers
    assert result.evidence.status == "unresolved"


@pytest.mark.parametrize("versions", [("live",), ("studio", "remix")])
def test_version_and_credit_conflicts_block_even_with_matching_identifier(
    versions,
) -> None:
    identifier = Identifier("recording", "1")
    query = Observation(
        Identifier("local", "q"),
        RecordingCandidate("q", ("Song",), (identifier,), ("A",), versions=("studio",)),
    )
    candidate = Observation(
        Identifier("local", "c"),
        RecordingCandidate("c", ("Song",), (identifier,), ("B",), versions=versions),
    )
    snapshot = IdentitySnapshot(
        "recording", query, (candidate,), candidate.key, "style", "label", "fixture"
    )
    assessment = assess_identity(snapshot, snapshot)
    assert assessment.status == "blocked"
    assert "version_conflict" in assessment.blockers
    assert "credit_conflict" in assessment.blockers


def test_current_ambiguity_and_missing_selected_are_visible_even_when_stale() -> None:
    old = artist_snapshot()
    other = Observation(
        Identifier("observation", "other"), old.candidates[0].description
    )
    current = replace(old, candidates=(old.candidates[0], other))
    assert assess_identity(old, current).status == "stale"
    assert "candidate_ambiguity" in assess_identity(old, current).blockers
    assert assess_identity(current, current).status == "blocked"
    missing = replace(old, candidates=())
    assert assess_identity(old, missing).blockers == (
        "snapshot_changed",
        "selected_candidate_missing",
    )


def test_missing_and_self_keys_cannot_be_reviewed_as_a_pair() -> None:
    old = artist_snapshot()
    assert (
        "query_key_missing"
        in assess_identity(
            replace(old, query=replace(old.query, key=None)),
            replace(old, query=replace(old.query, key=None)),
        ).blockers
    )
    self_pair = replace(
        old,
        selected=old.query.key,
        candidates=(replace(old.candidates[0], key=old.query.key),),
    )
    assert "self_pair" in assess_identity(self_pair, self_pair).blockers
    missing = replace(old, candidates=(replace(old.candidates[0], key=None),))
    assert "candidate_key_missing" in assess_identity(missing, missing).blockers
    no_keys = replace(missing, query=replace(missing.query, key=None))
    assert "self_pair" not in assess_identity(no_keys, no_keys).blockers


def test_ambiguous_names_alone_never_establish_identity() -> None:
    old = artist_snapshot()
    query = replace(
        old.query, description=replace(old.query.description, identifiers=())
    )
    candidate = old.candidates[0]
    candidate = replace(
        candidate, description=replace(candidate.description, identifiers=())
    )
    snapshot = replace(old, query=query, candidates=(candidate,))
    result = assess_identity(snapshot, snapshot)
    assert result.status == "needs_review"
    assert result.evidence.status == "unresolved"


@pytest.mark.parametrize(
    ("query_versions", "candidate_versions"),
    [
        (("live",), ()),
        ((), ("live",)),
        ((), ()),
        ((" ",), ("live",)),
    ],
)
def test_missing_versions_are_explicit_blockers(
    query_versions: tuple[str, ...], candidate_versions: tuple[str, ...]
) -> None:
    identifier = Identifier("recording", "shared")
    query = Observation(
        Identifier("local", "q"),
        RecordingCandidate("q", ("Song",), (identifier,), versions=query_versions),
    )
    candidate = Observation(
        Identifier("local", "c"),
        RecordingCandidate("c", ("Song",), (identifier,), versions=candidate_versions),
    )
    snapshot = IdentitySnapshot(
        "recording", query, (candidate,), candidate.key, "style", "label", "fixture"
    )
    result = assess_identity(snapshot, snapshot)
    versions = next(e for e in result.evidence.evidence if e.field == "versions")
    assert versions.relation == "unknown"
    assert result.status == "blocked"
    assert "version_unknown" in result.blockers


def test_nonselected_self_pair_remains_visible_and_counts_towards_ambiguity() -> None:
    old = artist_snapshot()
    self_candidate = replace(old.candidates[0], key=old.query.key)
    current = replace(old, candidates=(*old.candidates, self_candidate))
    result = assess_identity(old, current)
    assert result.status == "stale"
    assert result.blockers == ("snapshot_changed", "self_pair", "candidate_ambiguity")
    assert result.evidence.candidate == old.candidates[0].description
    assert assess_identity(current, current).status == "blocked"


def test_stale_snapshot_reports_current_missing_version() -> None:
    query = Observation(
        Identifier("local", "q"),
        RecordingCandidate("q", ("Song",), versions=("studio",)),
    )
    candidate = Observation(
        Identifier("local", "c"),
        RecordingCandidate("c", ("Song",), versions=("studio",)),
    )
    old = IdentitySnapshot(
        "recording", query, (candidate,), candidate.key, "style", "label", "fixture"
    )
    current = replace(
        old,
        candidates=(
            replace(candidate, description=replace(candidate.description, versions=())),
        ),
    )
    result = assess_identity(old, current)
    assert result.status == "stale"
    assert result.blockers == ("snapshot_changed", "version_unknown")


def test_stale_snapshot_reports_current_version_conflict() -> None:
    query = Observation(
        Identifier("local", "q"),
        RecordingCandidate("q", ("Song",), versions=("studio",)),
    )
    candidate = Observation(
        Identifier("local", "c"),
        RecordingCandidate("c", ("Song",), versions=("studio",)),
    )
    old = IdentitySnapshot(
        "recording", query, (candidate,), candidate.key, "style", "label", "fixture"
    )
    changed = replace(
        old,
        candidates=(
            replace(
                candidate,
                description=replace(candidate.description, versions=("live",)),
            ),
        ),
    )
    result = assess_identity(old, changed)
    assert result.status == "stale"
    assert result.blockers == ("snapshot_changed", "version_conflict")


def test_snapshot_and_result_do_not_expose_values_in_repr_or_hash() -> None:
    snapshot = artist_snapshot()
    assessment = assess_identity(snapshot, snapshot)
    for item in (snapshot, assessment):
        assert "synthetic label" not in repr(item)
        assert "Echo" not in repr(item)
        with pytest.raises(TypeError):
            hash(item)


def test_snapshot_validates_structure_without_echoing_values() -> None:
    snapshot = artist_snapshot()
    with pytest.raises(ValueError, match="distinct"):
        replace(snapshot, candidates=(snapshot.candidates[0], snapshot.candidates[0]))
    with pytest.raises(ValueError, match="field"):
        replace(snapshot, field=" ")
    with pytest.raises(ValueError, match="value"):
        replace(snapshot, value="")
    with pytest.raises(TypeError, match="description"):
        replace(
            snapshot, query=Observation(snapshot.query.key, RecordingCandidate("wrong"))
        )
