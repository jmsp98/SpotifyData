"""Synthetic end-to-end cases for standalone local identity review."""

import pytest

from src.pipeline.identity_corrections import (
    DecisionConflict,
    IdentityCorrections,
    Inspection,
)
from src.pipeline.identity_evidence import (
    ArtistCandidate,
    Identifier,
    RecordingCandidate,
)
from src.pipeline.identity_review import IdentityReviewer, Observation


def test_artist_review_decisions_survive_refresh_and_can_be_reversed(tmp_path):
    path = tmp_path / "private.sqlite"
    reviewer = IdentityReviewer(IdentityCorrections(path))
    person = Observation(
        Identifier("history", "1"), ArtistCandidate("history", ("Echo",), kind="person")
    )
    alias = Observation(
        Identifier("catalogue", "1"),
        ArtistCandidate("alias", ("Different Name",), kind="person"),
    )
    namesake = Observation(
        Identifier("catalogue", "2"),
        ArtistCandidate("namesake", ("Echo",), kind="person"),
    )
    group = Observation(
        Identifier("catalogue", "3"), ArtistCandidate("group", ("Echo",), kind="group")
    )
    candidates = (alias, namesake, group)

    report = reviewer.inspect(
        "artist", person, candidates, search_scope="synthetic subset"
    )
    assert report.ambiguous
    assert [item.historical_decision for item in report.candidates] == [
        None,
        None,
        None,
    ]
    assert [item.decision_status for item in report.candidates] == ["undecided"] * 3
    assert {e.field: e.relation for e in report.candidates[2].evidence.evidence}[
        "kind"
    ] == "different"
    reviewer.decide("artist", person.key, alias.key, "confirmed")
    reviewer.decide("artist", person.key, namesake.key, "rejected")

    refreshed = IdentityReviewer(IdentityCorrections(path))
    report = refreshed.inspect(
        "artist", person, candidates, search_scope="synthetic subset"
    )
    assert [item.historical_decision for item in report.candidates] == [
        "confirmed",
        "rejected",
        None,
    ]
    assert [item.decision_status for item in report.candidates] == [
        "needs_reconfirmation",
        "needs_reconfirmation",
        "undecided",
    ]
    assert report.ambiguous
    with pytest.raises(DecisionConflict):
        refreshed.decide("artist", person.key, namesake.key, "confirmed")
    assert refreshed.remove("artist", person.key, namesake.key)
    refreshed.decide("artist", person.key, namesake.key, "confirmed")
    assert (
        IdentityReviewer(IdentityCorrections(path))
        .inspect("artist", person, candidates, search_scope="fixture")
        .candidates[1]
        .historical_decision
        == "confirmed"
    )


@pytest.mark.parametrize("version", ["live", "acoustic", "instrumental", "remix"])
def test_recording_review_keeps_versions_and_collaboration_unresolved(
    tmp_path, version
):
    reviewer = IdentityReviewer(IdentityCorrections(tmp_path / "private.sqlite"))
    track_id = Identifier("track", "same")
    query = Observation(
        Identifier("history", "1"),
        RecordingCandidate(
            "history",
            ("Song",),
            (track_id,),
            ("A & B",),
            ("Album",),
            versions=("studio",),
        ),
    )
    reissue = Observation(
        Identifier("release", "1"),
        RecordingCandidate(
            "reissue",
            ("Song remastered",),
            (track_id,),
            ("A", "B"),
            ("Collection",),
            ("remaster",),
        ),
    )
    other_version = Observation(
        Identifier("release", "2"),
        RecordingCandidate(
            "other", ("Song",), (track_id,), ("A", "Mixer"), versions=(version,)
        ),
    )
    report = reviewer.inspect(
        "recording",
        query,
        (reissue, other_version),
        search_scope="synthetic tracklists",
    )
    assert report.ambiguous
    reissue_fields = {
        e.field: e.relation for e in report.candidates[0].evidence.evidence
    }
    assert reissue_fields["identifier:track"] == "same"
    assert reissue_fields["titles"] == reissue_fields["credits"] == "different"
    fields = {e.field: e.relation for e in report.candidates[1].evidence.evidence}
    assert fields["identifier:track"] == "same"
    assert fields["versions"] == "different"
    assert all(item.historical_decision is None for item in report.candidates)
    reviewer.decide("recording", query.key, reissue.key, "confirmed")
    refreshed = IdentityReviewer(IdentityCorrections(tmp_path / "private.sqlite"))
    report = refreshed.inspect(
        "recording", query, (reissue, other_version), search_scope="fixture"
    )
    assert [item.historical_decision for item in report.candidates] == [
        "confirmed",
        None,
    ]
    assert report.candidates[0].decision_status == "needs_reconfirmation"
    assert report.ambiguous


def test_missing_keys_empty_candidates_and_same_key_are_visible(tmp_path):
    reviewer = IdentityReviewer(IdentityCorrections(tmp_path / "private.sqlite"))
    key = Identifier("local", "1")
    query = Observation(key, ArtistCandidate("query", ("Name",)))
    missing = Observation(None, ArtistCandidate("missing", ("Name",)))
    same = Observation(key, ArtistCandidate("same", ("Name",)))
    report = reviewer.inspect(
        "artist", query, (missing, same), search_scope="incomplete"
    )
    assert report.ambiguous
    assert [item.decision_available for item in report.candidates] == [False, False]
    assert report.status == "ambiguous"
    assert report.missing_keys
    assert [item.historical_decision for item in report.candidates] == [None, None]
    assert [item.decision_status for item in report.candidates] == ["unavailable"] * 2
    no_key = reviewer.inspect("artist", missing, (query,), search_scope="fixture")
    assert not no_key.ambiguous
    assert no_key.missing_keys
    assert not no_key.candidates[0].decision_available
    empty = reviewer.inspect("artist", query, (), search_scope="fixture")
    assert empty.candidates == ()
    assert empty.status == "no_candidates"
    assert not empty.missing_keys


def test_domains_are_isolated_and_direct_links_do_not_transfer(tmp_path):
    reviewer = IdentityReviewer(IdentityCorrections(tmp_path / "private.sqlite"))
    a, b, c = (Identifier("local", value) for value in ("1", "2", "3"))
    reviewer.decide("artist", a, b, "confirmed")
    reviewer.decide("artist", b, c, "confirmed")
    query = Observation(a, ArtistCandidate("query", ("Name",)))
    candidate = Observation(c, ArtistCandidate("candidate", ("Name",)))
    assert (
        reviewer.inspect("artist", query, (candidate,), search_scope="fixture")
        .candidates[0]
        .historical_decision
        is None
    )
    track_query = Observation(a, RecordingCandidate("query", ("Song",)))
    track_candidate = Observation(b, RecordingCandidate("candidate", ("Song",)))
    assert (
        reviewer.inspect(
            "recording", track_query, (track_candidate,), search_scope="fixture"
        )
        .candidates[0]
        .historical_decision
        is None
    )
    reviewer.decide("recording", a, b, "rejected")
    assert (
        reviewer.inspect(
            "recording", track_query, (track_candidate,), search_scope="fixture"
        )
        .candidates[0]
        .historical_decision
        == "rejected"
    )


def test_rejecting_candidates_never_confirms_the_remainder_and_validates_keys(tmp_path):
    reviewer = IdentityReviewer(IdentityCorrections(tmp_path / "private.sqlite"))
    query = Observation(Identifier("local", "1"), ArtistCandidate("query", ("Name",)))
    one = Observation(Identifier("local", "2"), ArtistCandidate("one", ("Name",)))
    two = Observation(Identifier("local", "3"), ArtistCandidate("two", ("Name",)))
    reviewer.decide("artist", query.key, one.key, "rejected")
    report = reviewer.inspect("artist", query, (one, two), search_scope="fixture")
    assert report.ambiguous
    assert report.status == "ambiguous"
    assert report.candidates[0].decision_status == "needs_reconfirmation"
    assert report.candidates[1].historical_decision is None
    reviewer.decide("artist", query.key, two.key, "rejected")
    assert (
        reviewer.inspect("artist", query, (one, two), search_scope="fixture").status
        == "ambiguous"
    )
    with pytest.raises(ValueError, match="distinct"):
        reviewer.inspect("artist", query, (one, one), search_scope="fixture")
    with pytest.raises(TypeError, match="observation key"):
        reviewer.inspect(
            "artist", Observation("Name", query.description), (), search_scope="fixture"
        )
    with pytest.raises(ValueError, match="kind"):
        reviewer.decide("other", query.key, one.key, "confirmed")


def test_store_does_not_persist_supplied_evidence(tmp_path):
    path = tmp_path / "private.sqlite"
    reviewer = IdentityReviewer(IdentityCorrections(path))
    query = Observation(
        Identifier("local", "1"), ArtistCandidate("source", ("private synthetic name",))
    )
    candidate = Observation(
        Identifier("local", "2"), ArtistCandidate("source", ("private synthetic name",))
    )
    reviewer.inspect(
        "artist", query, (candidate,), search_scope="private synthetic scope"
    )
    reviewer.decide("artist", query.key, candidate.key, "confirmed")
    assert b"private synthetic" not in path.read_bytes()


def test_refresh_displays_changed_evidence_alongside_existing_decision(tmp_path):
    path = tmp_path / "private.sqlite"
    reviewer = IdentityReviewer(IdentityCorrections(path))
    left, right = Identifier("source", "1"), Identifier("source", "2")
    query = Observation(
        left, RecordingCandidate("history", ("Song",), versions=("studio",))
    )
    original = Observation(
        right, RecordingCandidate("release", ("Song",), versions=("studio",))
    )
    reviewer.inspect("recording", query, (original,), search_scope="fixture")
    reviewer.decide("recording", left, right, "confirmed")
    changed = Observation(
        right, RecordingCandidate("release", ("Song",), versions=("live",))
    )
    result = (
        IdentityReviewer(IdentityCorrections(path))
        .inspect("recording", query, (changed,), search_scope="fixture")
        .candidates[0]
    )
    assert result.historical_decision == "confirmed"
    assert result.decision_status == "needs_reconfirmation"
    assert {e.field: e.relation for e in result.evidence.evidence}[
        "versions"
    ] == "different"


@pytest.mark.parametrize("decision", ["confirmed", "rejected"])
def test_unchanged_evidence_and_repeated_decision_still_need_reconfirmation(
    tmp_path, decision
):
    path = tmp_path / "private.sqlite"
    reviewer = IdentityReviewer(IdentityCorrections(path))
    query = Observation(Identifier("source", "1"), ArtistCandidate("query", ("Echo",)))
    candidate = Observation(
        Identifier("source", "2"), ArtistCandidate("candidate", ("Echo",))
    )
    reviewer.inspect("artist", query, (candidate,), search_scope="fixture")
    reviewer.decide("artist", query.key, candidate.key, decision)
    reviewer.decide("artist", query.key, candidate.key, decision)
    result = (
        IdentityReviewer(IdentityCorrections(path))
        .inspect("artist", query, (candidate,), search_scope="fixture")
        .candidates[0]
    )
    assert result.historical_decision == decision
    assert result.decision_status == "needs_reconfirmation"
    assert not hasattr(result, "decision")


def test_rejected_candidate_with_changed_evidence_remains_possible(tmp_path):
    path = tmp_path / "private.sqlite"
    reviewer = IdentityReviewer(IdentityCorrections(path))
    left, right = Identifier("source", "1"), Identifier("source", "2")
    query = Observation(left, ArtistCandidate("query", ("Echo",), kind="person"))
    old = Observation(right, ArtistCandidate("candidate", ("Echo",), kind="group"))
    reviewer.inspect("artist", query, (old,), search_scope="fixture")
    reviewer.decide("artist", left, right, "rejected")
    changed = Observation(right, ArtistCandidate("candidate", ("Echo",), kind="person"))
    second = Observation(Identifier("source", "3"), ArtistCandidate("other", ("Echo",)))
    report = IdentityReviewer(IdentityCorrections(path)).inspect(
        "artist", query, (changed, second), search_scope="fixture"
    )
    assert report.ambiguous
    assert report.candidates[0].historical_decision == "rejected"
    assert report.candidates[0].decision_status == "needs_reconfirmation"
    assert {e.field: e.relation for e in report.candidates[0].evidence.evidence}[
        "kind"
    ] == "same"


def test_shared_and_duplicate_provider_identifiers_do_not_create_identity(tmp_path):
    reviewer = IdentityReviewer(IdentityCorrections(tmp_path / "private.sqlite"))
    provider_id = Identifier("track", "duplicate")
    query = Observation(
        Identifier("source", "1"),
        RecordingCandidate(
            "query", ("Song",), (provider_id, provider_id), versions=("studio",)
        ),
    )
    candidate = Observation(
        Identifier("source", "2"),
        RecordingCandidate(
            "candidate", ("Song",), (provider_id, provider_id), versions=("live",)
        ),
    )
    result = reviewer.inspect(
        "recording", query, (candidate,), search_scope="fixture"
    ).candidates[0]
    fields = {e.field: e.relation for e in result.evidence.evidence}
    assert fields["identifier:track"] == "same"
    assert fields["versions"] == "different"
    assert result.decision_status == "undecided"
    assert result.historical_decision is None
    reviewer.decide("recording", query.key, candidate.key, "confirmed")
    result = reviewer.inspect(
        "recording", query, (candidate,), search_scope="fixture"
    ).candidates[0]
    assert result.decision_status == "needs_reconfirmation"
    assert not hasattr(result, "decision")


@pytest.mark.parametrize("mode", ["reverse", "missing", "unexpected", "duplicate"])
def test_inspection_maps_returned_keys_or_rejects_mismatches(tmp_path, mode):
    class AlteredInspectionStore(IdentityCorrections):
        def inspect(self, query, candidates):
            result = super().inspect(query, candidates)
            decisions = result.decisions
            if mode == "reverse":
                decisions = tuple(reversed(decisions))
            elif mode == "missing":
                decisions = decisions[:1]
            elif mode == "unexpected":
                decisions = (
                    decisions[0],
                    (Identifier("unexpected", "key"), "rejected"),
                )
            else:
                decisions = (decisions[0], decisions[0])
            return Inspection(decisions, result.ambiguous)

    reviewer = IdentityReviewer(AlteredInspectionStore(tmp_path / "private.sqlite"))
    query = Observation(Identifier("source", "q"), ArtistCandidate("query", ("Echo",)))
    first = Observation(Identifier("source", "1"), ArtistCandidate("first", ("Echo",)))
    second = Observation(
        Identifier("source", "2"), ArtistCandidate("second", ("Echo",))
    )
    reviewer.decide("artist", query.key, first.key, "confirmed")
    reviewer.decide("artist", query.key, second.key, "rejected")
    if mode != "reverse":
        with pytest.raises(ValueError, match="mismatched keys"):
            reviewer.inspect("artist", query, (first, second), search_scope="fixture")
        return
    result = reviewer.inspect("artist", query, (first, second), search_scope="fixture")
    assert [item.historical_decision for item in result.candidates] == [
        "confirmed",
        "rejected",
    ]
    assert [item.decision_status for item in result.candidates] == [
        "needs_reconfirmation",
        "needs_reconfirmation",
    ]
    assert result.ambiguous
