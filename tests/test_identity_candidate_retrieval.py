"""Synthetic cases for in-memory identity candidate retrieval."""

import pytest

from src.pipeline.identity_evidence import (
    ArtistCandidate,
    Identifier,
    RecordingCandidate,
    retrieve_artists,
    retrieve_recordings,
)


def test_artist_retrieval_keeps_namesakes_aliases_and_identifier_conflicts() -> None:
    query = ArtistCandidate(
        source="history", names=("Echo",), identifiers=(Identifier("artist", "1"),)
    )
    namesake = ArtistCandidate(
        source="namesake", names=(" ECHO ",), identifiers=(Identifier("artist", "2"),)
    )
    alias = ArtistCandidate(
        source="alias", names=("Other Name",), identifiers=(Identifier("artist", "1"),)
    )
    unrelated = ArtistCandidate(source="unrelated", names=("Elsewhere",))

    report = retrieve_artists(
        query, (namesake, alias, unrelated), search_scope="synthetic subset"
    )

    assert report.search_scope == "synthetic subset"
    assert report.supplied_count == 3
    assert report.status == "candidates_unresolved"
    assert [result.candidate for result in report.candidates] == [namesake, alias]
    assert all(result.status == "unresolved" for result in report.candidates)
    assert {e.field: e.relation for e in report.candidates[0].evidence} == {
        "identifier:artist": "different",
        "names": "same",
        "kind": "unknown",
    }
    assert {e.field: e.relation for e in report.candidates[1].evidence}[
        "names"
    ] == "different"


def test_recording_retrieval_keeps_editions_collisions_and_version_conflicts() -> None:
    query = RecordingCandidate(
        source="history",
        titles=("A Song",),
        identifiers=(Identifier("track", "1"),),
        credits=("A & B",),
        albums=("Original",),
        versions=("studio",),
    )
    reissue = RecordingCandidate(
        source="release:reissue",
        titles=("A Song - remastered",),
        identifiers=(Identifier("track", "1"),),
        credits=("A", "B"),
        albums=("Compilation",),
        editions=("remaster",),
    )
    remix = RecordingCandidate(
        source="release:remix",
        titles=("a song",),
        identifiers=(Identifier("track", "1"),),
        credits=("A", "Mixer"),
        versions=("remix",),
    )
    cover = RecordingCandidate(
        source="release:cover", titles=("A Song",), credits=("Namesake",)
    )
    report = retrieve_recordings(
        query, (reissue, remix, cover), search_scope="three synthetic tracklists"
    )
    assert [item.candidate for item in report.candidates] == [reissue, remix, cover]
    assert all(item.status == "unresolved" for item in report.candidates)
    fields = {e.field: e.relation for e in report.candidates[0].evidence}
    assert fields["identifier:track"] == "same"
    assert fields["titles"] == "different"
    assert fields["credits"] == "different"
    assert fields["albums"] == "different"
    assert fields["versions"] == "unknown"
    remix_fields = {e.field: e.relation for e in report.candidates[1].evidence}
    assert remix_fields["identifier:track"] == "same"
    assert remix_fields["versions"] == "different"
    assert report.candidates[2].query.credits == ("A & B",)


@pytest.mark.parametrize("version", ["live", "acoustic", "instrumental", "remix"])
def test_version_conflicts_never_hide_a_candidate(version: str) -> None:
    query = RecordingCandidate(source="query", titles=("Song",), versions=("studio",))
    candidate = RecordingCandidate(
        source="candidate", titles=("Song",), versions=(version,)
    )
    result = retrieve_recordings(
        query, (candidate,), search_scope="fixture"
    ).candidates[0]
    assert (
        next(e for e in result.evidence if e.field == "versions").relation
        == "different"
    )
    assert result.status == "unresolved"


def test_group_and_member_name_overlap_does_not_assert_an_alias() -> None:
    query = ArtistCandidate(source="history", names=("Echo",), kind="person")
    group = ArtistCandidate(source="release", names=("Echo",), kind="group")
    report = retrieve_artists(query, (group,), search_scope="fixture")
    assert report.status == "candidates_unresolved"
    assert [item.candidate for item in report.candidates] == [group]
    result = report.candidates[0]
    assert {e.field: e.relation for e in result.evidence}["kind"] == "different"
    assert result.status == "unresolved"


def test_empty_pool_no_key_match_and_missing_keys_are_distinct() -> None:
    query = RecordingCandidate(source="query", titles=("Song",))
    empty = retrieve_recordings(query, (), search_scope="fixture")
    no_match = retrieve_recordings(
        query,
        (RecordingCandidate(source="candidate", credits=("Song",)),),
        search_scope="incomplete fixture",
    )
    missing_query = retrieve_recordings(
        RecordingCandidate(source="query"),
        (RecordingCandidate(source="candidate"),),
        search_scope="fixture",
    )
    assert (empty.status, empty.supplied_count) == ("no_supplied_candidates", 0)
    assert (no_match.status, no_match.supplied_count) == ("no_retrieved_candidates", 1)
    assert (missing_query.status, missing_query.supplied_count) == (
        "no_query_keys",
        1,
    )
    assert no_match.candidates == ()
    assert no_match.search_scope == "incomplete fixture"


@pytest.mark.parametrize(
    ("retrieve", "candidate_type", "text_field"),
    [
        (retrieve_artists, ArtistCandidate, "names"),
        (retrieve_recordings, RecordingCandidate, "titles"),
    ],
)
@pytest.mark.parametrize("values", [(), ("", " \t\n")])
@pytest.mark.parametrize("pool_size", [0, 1])
def test_missing_query_keys_are_distinct_even_with_an_empty_pool(
    retrieve, candidate_type, text_field, values, pool_size
) -> None:
    query = candidate_type(source="query", **{text_field: values})
    pool = (candidate_type(source="candidate", **{text_field: ("Song",)}),) * pool_size
    result = retrieve(query, pool, search_scope="fixture")
    assert result.status == "no_query_keys"
    assert result.supplied_count == pool_size
    assert result.candidates == ()


@pytest.mark.parametrize(
    ("retrieve", "candidate_type", "text_field"),
    [
        (retrieve_artists, ArtistCandidate, "names"),
        (retrieve_recordings, RecordingCandidate, "titles"),
    ],
)
def test_shared_identifier_retrieves_differently_named_candidate(
    retrieve, candidate_type, text_field
) -> None:
    identifier = Identifier("fixture-id", "1")
    query = candidate_type(
        source="query", identifiers=(identifier,), **{text_field: ("Original",)}
    )
    candidate = candidate_type(
        source="candidate", identifiers=(identifier,), **{text_field: ("Variant",)}
    )
    result = retrieve(query, (candidate,), search_scope="fixture").candidates[0]
    fields = {e.field: e for e in result.evidence}
    assert fields["identifier:fixture-id"].relation == "same"
    assert fields[text_field].relation == "different"
    assert result.status == "unresolved"


@pytest.mark.parametrize(
    ("retrieve", "candidate_type"),
    [(retrieve_artists, ArtistCandidate), (retrieve_recordings, RecordingCandidate)],
)
def test_identifier_without_text_is_a_query_key(retrieve, candidate_type) -> None:
    identifier = Identifier("fixture-id", "1")
    query = candidate_type(source="query", identifiers=(identifier,))
    candidate = candidate_type(source="candidate", identifiers=(identifier,))
    report = retrieve(query, (candidate,), search_scope="fixture")
    assert report.status == "candidates_unresolved"
    assert report.candidates[0].status == "unresolved"
    no_match = retrieve(
        query, (candidate_type(source="other"),), search_scope="fixture"
    )
    assert no_match.status == "no_retrieved_candidates"
    empty = retrieve(query, (), search_scope="fixture")
    assert empty.status == "no_supplied_candidates"


def test_text_normalisation_and_identifiers_keep_foundation_semantics() -> None:
    query = ArtistCandidate(
        source="query", names=("Cafe\u0301",), identifiers=(Identifier("id", "A"),)
    )
    text_match = ArtistCandidate(source="text", names=(" CAF\u00c9 ",))
    other_namespace = ArtistCandidate(
        source="namespace", identifiers=(Identifier("ID", "A"),)
    )
    other_case = ArtistCandidate(source="case", identifiers=(Identifier("id", "a"),))
    result = retrieve_artists(
        query, (text_match, other_namespace, other_case), search_scope="fixture"
    )
    assert [item.candidate for item in result.candidates] == [text_match]


def test_title_variant_without_shared_key_is_not_retrieved() -> None:
    query = RecordingCandidate(source="query", titles=("Song",))
    variant = RecordingCandidate(source="reissue", titles=("Song - Remastered",))
    report = retrieve_recordings(query, (variant,), search_scope="fixture")
    assert report.status == "no_retrieved_candidates"
    assert report.supplied_count == 1


def test_duplicate_candidates_remain_visible_in_input_order() -> None:
    query = ArtistCandidate(source="query", names=("Echo",))
    candidate = ArtistCandidate(source="candidate", names=("Echo",))
    report = retrieve_artists(query, (candidate, candidate), search_scope="fixture")
    assert [item.candidate for item in report.candidates] == [candidate, candidate]


@pytest.mark.parametrize(
    ("retrieve", "candidate_type", "wrong_type"),
    [
        (retrieve_artists, ArtistCandidate, RecordingCandidate),
        (retrieve_recordings, RecordingCandidate, ArtistCandidate),
    ],
)
def test_retrieval_validates_all_candidates_even_those_without_matching_keys(
    retrieve, candidate_type, wrong_type
) -> None:
    query = candidate_type(source="query")
    with pytest.raises(TypeError, match="query must be"):
        retrieve(wrong_type(source="query"), (), search_scope="fixture")
    with pytest.raises(TypeError, match="candidates must be a tuple"):
        retrieve(query, [query], search_scope="fixture")
    with pytest.raises(TypeError, match=r"candidates\[1\] must be"):
        retrieve(query, (query, wrong_type(source="wrong")), search_scope="fixture")
    with pytest.raises(ValueError, match="Search scope"):
        retrieve(query, (), search_scope=" ")
