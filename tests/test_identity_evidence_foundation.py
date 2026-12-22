"""Synthetic, isolated cases for the partial identity evidence foundation."""

from collections.abc import Callable
from dataclasses import FrozenInstanceError, replace

import pytest

from src.pipeline.identity_evidence import (
    ArtistCandidate,
    CandidateEvidence,
    CandidateReport,
    Identifier,
    RecordingCandidate,
    compare_artists,
    compare_recordings,
)


def _relations(result: CandidateEvidence) -> dict[str, str]:
    return {item.field: item.relation for item in result.evidence}


def test_title_collision_credits_and_versions_remain_unresolved() -> None:
    query = RecordingCandidate(
        source="history",
        titles=("Shared Title",),
        credits=("Artist A",),
        albums=("First Album",),
        versions=("studio",),
    )
    candidates = (
        RecordingCandidate(
            source="catalogue:cover",
            titles=("Shared Title",),
            credits=("Artist B",),
            albums=("Second Album",),
            versions=("studio",),
        ),
        RecordingCandidate(
            source="catalogue:remix",
            titles=("Shared Title",),
            credits=("Artist A", "Mixer"),
            versions=("remix",),
        ),
    )
    report = compare_recordings(query, candidates, search_scope="synthetic subset")
    assert report.search_scope == "synthetic subset"
    assert report.status == "candidates_unresolved"
    assert len(report.candidates) == 2
    assert all(candidate.status == "unresolved" for candidate in report.candidates)
    cover, remix = report.candidates
    assert _relations(cover)["titles"] == "same"
    assert _relations(cover)["credits"] == "different"
    assert _relations(cover)["albums"] == "different"
    assert _relations(remix)["credits"] == "overlap"
    assert _relations(remix)["versions"] == "different"
    assert _relations(remix)["albums"] == "unknown"
    assert remix.query == query
    assert remix.candidate == candidates[1]


@pytest.mark.parametrize("version", ["live", "acoustic", "instrumental", "remix"])
def test_recording_versions_are_explicit_and_never_merged(version: str) -> None:
    query = RecordingCandidate(source="query", titles=("Song",), versions=("studio",))
    candidate = RecordingCandidate(
        source="candidate", titles=("Song",), versions=(version,)
    )
    result = compare_recordings(query, (candidate,), search_scope="fixture").candidates[
        0
    ]
    assert _relations(result)["versions"] == "different"
    assert result.status == "unresolved"


def test_repeated_recording_across_editions_preserves_identifier_and_context() -> None:
    identifier = Identifier("recording-id", "001")
    query = RecordingCandidate(
        source="first edition",
        titles=("Song",),
        identifiers=(identifier,),
        albums=("Album",),
        editions=("original",),
    )
    candidate = RecordingCandidate(
        source="second edition",
        titles=("Song",),
        identifiers=(identifier,),
        albums=("Compilation",),
        editions=("reissue",),
    )
    result = compare_recordings(query, (candidate,), search_scope="fixture").candidates[
        0
    ]
    assert _relations(result)["identifier:recording-id"] == "same"
    assert _relations(result)["albums"] == "different"
    assert _relations(result)["editions"] == "different"
    assert _relations(result)["versions"] == "unknown"
    assert result.status == "unresolved"


def test_identifier_conflicts_and_namespaces_are_preserved() -> None:
    query = ArtistCandidate(
        source="query", names=("Name",), identifiers=(Identifier("A", "1"),)
    )
    candidate = ArtistCandidate(
        source="candidate",
        names=("Name",),
        identifiers=(Identifier("A", "2"), Identifier("B", "1")),
    )
    result = compare_artists(query, (candidate,), search_scope="fixture").candidates[0]
    assert _relations(result) == {
        "identifier:A": "different",
        "identifier:B": "unknown",
        "names": "same",
        "aliases": "unknown",
        "name_keys": "same",
        "kind": "unknown",
    }
    assert result.status == "unresolved"
    with pytest.raises(ValueError):
        Identifier("A", " ")


def test_identifier_values_are_opaque_and_conflicts_do_not_disappear() -> None:
    query = RecordingCandidate(
        source="query",
        identifiers=(Identifier("A", "1  2"), Identifier("B", "same")),
        versions=("live",),
    )
    candidate = RecordingCandidate(
        source="candidate",
        identifiers=(Identifier("A", "1 2"), Identifier("B", "same")),
        versions=("studio",),
    )
    result = compare_recordings(query, (candidate,), search_scope="fixture").candidates[
        0
    ]
    assert _relations(result)["identifier:A"] == "different"
    assert _relations(result)["identifier:B"] == "same"
    assert _relations(result)["versions"] == "different"
    assert result.status == "unresolved"


def test_namesakes_aliases_and_group_members_are_not_linked() -> None:
    query = ArtistCandidate(source="query", names=("  Echo  ",), kind="person")
    namesake = ArtistCandidate(source="namesake", names=("echo",), kind="person")
    alias = ArtistCandidate(source="alias", names=("Other Name",), kind="person")
    group = ArtistCandidate(source="group", names=("Echo",), kind="group")
    report = compare_artists(query, (namesake, alias, group), search_scope="fixture")
    assert [_relations(item)["names"] for item in report.candidates] == [
        "same",
        "different",
        "same",
    ]
    assert _relations(report.candidates[2])["kind"] == "different"
    assert all(item.status == "unresolved" for item in report.candidates)
    assert next(
        e for e in report.candidates[0].evidence if e.field == "names"
    ).left == ("  Echo  ",)


def test_supplied_aliases_and_collaborations_remain_evidence_only() -> None:
    query = ArtistCandidate(source="query", names=("First Name",))
    candidate = ArtistCandidate(source="candidate", names=("First Name", "Alias"))
    result = compare_artists(query, (candidate,), search_scope="fixture").candidates[0]
    assert _relations(result)["names"] == "overlap"
    assert result.status == "unresolved"
    query_recording = RecordingCandidate(source="query", credits=("A & B",))
    candidate_recording = RecordingCandidate(source="candidate", credits=("A", "B"))
    recording = compare_recordings(
        query_recording, (candidate_recording,), search_scope="fixture"
    ).candidates[0]
    assert _relations(recording)["credits"] == "different"
    assert recording.status == "unresolved"


def test_empty_candidate_set_and_missing_fields_are_not_source_absence() -> None:
    query = RecordingCandidate(source="history", titles=("Song",), versions=("live",))
    empty = compare_recordings(query, (), search_scope="incomplete fixture")
    assert empty.status == "no_supplied_candidates"
    assert empty.search_scope == "incomplete fixture"
    result = compare_recordings(
        query,
        (RecordingCandidate(source="candidate", titles=(" ",)),),
        search_scope="fixture",
    ).candidates[0]
    assert _relations(result)["titles"] == "unknown"
    assert _relations(result)["versions"] == "unknown"
    assert _relations(result)["identifier"] == "unknown"


def test_overlap_exposes_identifier_and_version_extras_on_both_sides() -> None:
    query = RecordingCandidate(
        source="query",
        identifiers=(Identifier("A", "shared"), Identifier("A", "left")),
        versions=("live", "acoustic"),
    )
    candidate = RecordingCandidate(
        source="candidate",
        identifiers=(Identifier("A", "shared"), Identifier("A", "right")),
        versions=("LIVE", "remix"),
    )
    result = compare_recordings(query, (candidate,), search_scope="fixture").candidates[
        0
    ]
    fields = {e.field: e for e in result.evidence}
    assert fields["identifier:A"].relation == "overlap"
    assert fields["identifier:A"].shared == ("shared",)
    assert fields["identifier:A"].left_only == ("left",)
    assert fields["identifier:A"].right_only == ("right",)
    assert fields["versions"].relation == "overlap"
    assert fields["versions"].shared == ("live",)
    assert fields["versions"].left_only == ("acoustic",)
    assert fields["versions"].right_only == ("remix",)
    assert fields["versions"].right == ("LIVE", "remix")
    assert result.status == "unresolved"


def test_unknown_does_not_report_known_values_as_exclusive() -> None:
    query = RecordingCandidate(source="query", versions=("live",))
    result = compare_recordings(
        query, (RecordingCandidate(source="candidate"),), search_scope="fixture"
    ).candidates[0]
    versions = next(e for e in result.evidence if e.field == "versions")
    assert versions.relation == "unknown"
    assert versions.left == ("live",)
    assert versions.shared == versions.left_only == versions.right_only == ()


def test_subset_overlap_exposes_only_the_additional_value() -> None:
    query = RecordingCandidate(source="query", versions=("live",))
    candidate = RecordingCandidate(source="candidate", versions=("live", "remix"))
    result = compare_recordings(query, (candidate,), search_scope="fixture").candidates[
        0
    ]
    versions = next(e for e in result.evidence if e.field == "versions")
    assert versions.relation == "overlap"
    assert versions.shared == ("live",)
    assert versions.left_only == ()
    assert versions.right_only == ("remix",)
    assert result.status == "unresolved"


def test_unicode_nfc_applies_to_text_not_identifiers_or_raw_values() -> None:
    query = ArtistCandidate(
        source="query", names=("Cafe\u0301",), identifiers=(Identifier("A", "\u00e9"),)
    )
    candidate = ArtistCandidate(
        source="candidate",
        names=("CAF\u00c9",),
        identifiers=(Identifier("A", "e\u0301"),),
    )
    result = compare_artists(query, (candidate,), search_scope="fixture").candidates[0]
    fields = {e.field: e for e in result.evidence}
    assert fields["names"].relation == "same"
    assert fields["names"].shared == ("caf\u00e9",)
    assert fields["names"].left == ("Cafe\u0301",)
    assert fields["names"].right == ("CAF\u00c9",)
    assert fields["identifier:A"].relation == "different"
    assert fields["identifier:A"].left_only == ("\u00e9",)
    assert fields["identifier:A"].right_only == ("e\u0301",)
    assert result.status == "unresolved"


def test_free_text_versions_are_not_parsed_or_semantically_classified() -> None:
    query = RecordingCandidate(source="query", versions=("live remix",))
    candidate = RecordingCandidate(source="candidate", versions=("live", "remix"))
    result = compare_recordings(query, (candidate,), search_scope="fixture").candidates[
        0
    ]
    versions = next(e for e in result.evidence if e.field == "versions")
    assert versions.relation == "different"
    assert versions.left_only == ("live remix",)
    assert versions.right_only == ("live", "remix")
    assert result.status == "unresolved"


@pytest.mark.parametrize("scope", ["", "  ", "\n\t"])
def test_search_scope_must_be_nonblank_even_without_candidates(scope: str) -> None:
    with pytest.raises(ValueError):
        compare_artists(ArtistCandidate(source="query"), (), search_scope=scope)
    with pytest.raises(ValueError):
        compare_recordings(RecordingCandidate(source="query"), (), search_scope=scope)
    with pytest.raises(ValueError):
        CandidateReport(search_scope=scope, candidates=())


def test_candidate_status_cannot_be_supplied_replaced_or_assigned() -> None:
    query = ArtistCandidate(source="query")
    result = compare_artists(query, (query,), search_scope="fixture").candidates[0]
    assert result.status == "unresolved"
    with pytest.raises(TypeError):
        CandidateEvidence(query, query, (), status="confirmed")
    with pytest.raises(TypeError):
        replace(result, status="confirmed")
    with pytest.raises((FrozenInstanceError, AttributeError)):
        result.status = "confirmed"


@pytest.mark.parametrize(
    ("candidate_type", "field"),
    [
        (ArtistCandidate, "names"),
        (RecordingCandidate, "titles"),
        (RecordingCandidate, "credits"),
        (RecordingCandidate, "albums"),
        (RecordingCandidate, "editions"),
        (RecordingCandidate, "versions"),
    ],
)
def test_text_fields_reject_bare_strings_lists_and_invalid_elements(
    candidate_type: type, field: str
) -> None:
    for invalid in ("Echo", ["Echo"], None, 7):
        with pytest.raises(
            TypeError,
            match=rf"{candidate_type.__name__}\.{field} must be a tuple of str",
        ):
            candidate_type(source="fixture", **{field: invalid})
    with pytest.raises(
        TypeError, match=rf"{candidate_type.__name__}\.{field}\[1\] must be str"
    ):
        candidate_type(source="fixture", **{field: ("valid", None)})
    candidate = candidate_type(source="fixture", **{field: ("Echo",)})
    assert getattr(candidate, field) == ("Echo",)


@pytest.mark.parametrize("candidate_type", [ArtistCandidate, RecordingCandidate])
def test_candidate_identifier_fields_require_identifier_tuples(
    candidate_type: type,
) -> None:
    for invalid in ("id", [Identifier("A", "1")], None):
        with pytest.raises(
            TypeError,
            match=rf"{candidate_type.__name__}\.identifiers must be a tuple of Identifier",
        ):
            candidate_type(source="fixture", identifiers=invalid)
    with pytest.raises(
        TypeError,
        match=rf"{candidate_type.__name__}\.identifiers\[1\] must be Identifier",
    ):
        candidate_type(source="fixture", identifiers=(Identifier("A", "1"), "bad"))
    assert candidate_type(source="fixture", identifiers=()).identifiers == ()


@pytest.mark.parametrize("field", ["namespace", "value"])
@pytest.mark.parametrize("invalid", [None, 42, ["text"]])
def test_identifier_components_reject_non_strings(field: str, invalid: object) -> None:
    fields = {"namespace": "A", "value": "1", field: invalid}
    with pytest.raises(TypeError, match=rf"Identifier\.{field} must be str"):
        Identifier(**fields)


@pytest.mark.parametrize("candidate_type", [ArtistCandidate, RecordingCandidate])
def test_candidate_source_requires_string(candidate_type: type) -> None:
    with pytest.raises(
        TypeError, match=rf"{candidate_type.__name__}\.source must be str"
    ):
        candidate_type(source=None)


def test_artist_kind_requires_string_or_none() -> None:
    with pytest.raises(TypeError, match=r"ArtistCandidate\.kind must be str or None"):
        ArtistCandidate(source="fixture", kind=3)
    assert ArtistCandidate(source="fixture", kind=None).kind is None


@pytest.mark.parametrize(
    ("compare", "candidate_type", "wrong_type"),
    [
        (compare_artists, ArtistCandidate, RecordingCandidate),
        (compare_recordings, RecordingCandidate, ArtistCandidate),
    ],
)
def test_comparison_requires_matching_query_and_candidate_tuple(
    compare: Callable[..., CandidateReport], candidate_type: type, wrong_type: type
) -> None:
    candidate = candidate_type(source="fixture")
    with pytest.raises(TypeError, match=rf"query must be {candidate_type.__name__}"):
        compare(wrong_type(source="fixture"), (), search_scope="fixture")
    with pytest.raises(
        TypeError, match=rf"candidates must be a tuple of {candidate_type.__name__}"
    ):
        compare(candidate, [candidate], search_scope="fixture")
    with pytest.raises(
        TypeError, match=rf"candidates\[1\] must be {candidate_type.__name__}"
    ):
        compare(
            candidate, (candidate, wrong_type(source="fixture")), search_scope="fixture"
        )
