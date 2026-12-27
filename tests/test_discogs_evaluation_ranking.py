"""Synthetic checks for the release genre ranking used by the evaluation.

Candidates are hand-built dicts shaped like ``search_tracks`` output. Names are
fictional and no listening history or catalogue is read.
"""

from typing import Any

from src.pipeline.discogs_evaluation_ranking import rank_release_genres

_ARTIST = "Test Band"
_ID = frozenset({1})
_OTHER_ID = frozenset({2})
_COMPILATION = [{"name": "Vinyl", "descriptions": ["LP", "Compilation"]}]
_ALBUM = [{"name": "CD", "descriptions": ["Album"]}]


def _candidate(
    release_id: int,
    title: str,
    genres: list[str],
    *,
    master_id: int | None = None,
    formats: list[Any] | None = None,
    evidence: list[str] | None = None,
    ids: frozenset[int] = _ID,
) -> dict[str, Any]:
    """Build one fake candidate in the ``search_tracks`` shape.

    :param release_id: Fake release ID, used only for readability.
    :param title: Release title.
    :param genres: Genres on the release.
    :param master_id: Fake master ID, or None.
    :param formats: Formats list, defaulting to an album.
    :param evidence: Evidence codes, defaulting to artist_name.
    :param ids: Matched artist IDs.
    :return: Candidate dict.
    """
    return {
        "track_id": release_id,
        "release_id": release_id,
        "master_id": master_id,
        "release": {
            "title": title,
            "formats": formats if formats is not None else _ALBUM,
            "genres": genres,
            "styles": [],
        },
        "matched_artist_ids": sorted(ids),
        "evidence": evidence if evidence is not None else ["artist_name"],
    }


def test_no_candidates_is_no_candidate() -> None:
    """An empty candidate list reports no candidate and no album match."""
    assert rank_release_genres([], "Album", _ARTIST, name_search=False) == (
        "no_candidate",
        frozenset(),
        False,
    )


def test_title_only_evidence_is_not_primary() -> None:
    """Candidates without primary evidence cannot supply genres."""
    candidates = [_candidate(1, "Album", ["Rock"], evidence=["title_key"])]
    assert rank_release_genres(candidates, "Album", _ARTIST, name_search=False) == (
        "no_primary_evidence",
        frozenset(),
        False,
    )


def test_shared_genres_across_masters_are_tagged() -> None:
    """Shared genres from the best evidence are returned."""
    candidates = [
        _candidate(1, "Album", ["Rock", "Pop"], master_id=7),
        _candidate(2, "Album", ["Rock"], master_id=8),
    ]
    assert rank_release_genres(candidates, "Album", _ARTIST, name_search=False) == (
        "tagged",
        frozenset({"Rock"}),
        True,
    )


def test_same_master_counts_once_for_plurality() -> None:
    """Two releases of one master are one family, so they cannot outvote others.

    Without master deduplication Rock would have two votes and tie with Pop.
    """
    candidates = [
        _candidate(1, "Album", ["Rock"], master_id=7),
        _candidate(2, "Album (Remastered)", ["Rock"], master_id=7),
        _candidate(3, "Album", ["Pop"], master_id=8),
        _candidate(4, "Album", ["Pop"], master_id=9),
    ]
    assert rank_release_genres(candidates, "Album", _ARTIST, name_search=False) == (
        "tagged",
        frozenset({"Pop"}),
        True,
    )


def test_unique_plurality_over_enough_families_is_tagged() -> None:
    """Rock on two of three families is a unique plurality."""
    candidates = [
        _candidate(1, "Album", ["Rock"], master_id=1),
        _candidate(2, "Album", ["Rock"], master_id=2),
        _candidate(3, "Album", ["Pop"], master_id=3),
    ]
    assert rank_release_genres(candidates, "Album", _ARTIST, name_search=False) == (
        "tagged",
        frozenset({"Rock"}),
        True,
    )


def test_genuine_three_way_tie_is_conflict() -> None:
    """Three families with different genres are unresolved."""
    candidates = [
        _candidate(1, "Album", ["Rock"], master_id=1),
        _candidate(2, "Album", ["Pop"], master_id=2),
        _candidate(3, "Album", ["Jazz"], master_id=3),
    ]
    assert rank_release_genres(candidates, "Album", _ARTIST, name_search=False) == (
        "conflict",
        frozenset(),
        True,
    )


def test_two_families_without_shared_genre_is_conflict() -> None:
    """Too few families for a plurality leave the result unresolved."""
    candidates = [
        _candidate(1, "Album", ["Rock"], master_id=1),
        _candidate(2, "Album", ["Pop"], master_id=2),
    ]
    assert rank_release_genres(candidates, "Album", _ARTIST, name_search=False)[0] == (
        "conflict"
    )


def test_no_genres_is_no_genre_evidence() -> None:
    """Primary candidates with no genres report no genre evidence."""
    candidates = [_candidate(1, "Album", [], master_id=1)]
    assert rank_release_genres(candidates, "Album", _ARTIST, name_search=False) == (
        "no_genre_evidence",
        frozenset(),
        True,
    )


def test_edition_suffix_matches_album() -> None:
    """A safe edition suffix on the release still matches the album."""
    candidates = [_candidate(1, "Album (Deluxe Edition)", ["Rock"], master_id=1)]
    assert rank_release_genres(candidates, "Album", _ARTIST, name_search=False) == (
        "tagged",
        frozenset({"Rock"}),
        True,
    )


def test_unsafe_bracket_suffix_does_not_match_album() -> None:
    """A live or other non-edition bracket is kept, so it does not match."""
    candidates = [_candidate(1, "Album (Live)", ["Rock"], master_id=1)]
    assert rank_release_genres(candidates, "Album", _ARTIST, name_search=False)[2] is (
        False
    )


def test_artist_prefix_variant_matches_album() -> None:
    """ "D:Ream On Vol. 1" matches the history album "On Vol.1"."""
    candidates = [_candidate(1, "D:Ream On Vol. 1", ["Dance"], master_id=1)]
    assert rank_release_genres(candidates, "On Vol.1", "D:Ream", name_search=False) == (
        "tagged",
        frozenset({"Dance"}),
        True,
    )


def test_album_match_beats_unrelated_release() -> None:
    """A matching album wins over a non-matching release with other genres."""
    candidates = [
        _candidate(1, "Other", ["Pop"], master_id=1),
        _candidate(2, "Album", ["Rock"], master_id=2),
    ]
    assert rank_release_genres(candidates, "Album", _ARTIST, name_search=False) == (
        "tagged",
        frozenset({"Rock"}),
        True,
    )


def test_dedicated_release_beats_compilation() -> None:
    """Without an album match, a dedicated release beats a compilation."""
    candidates = [
        _candidate(1, "Hits", ["Pop"], master_id=1, formats=_COMPILATION),
        _candidate(2, "Other", ["Rock"], master_id=2),
    ]
    assert rank_release_genres(candidates, None, _ARTIST, name_search=False) == (
        "tagged",
        frozenset({"Rock"}),
        False,
    )


def test_distinct_identities_are_ambiguous_only_for_name_search() -> None:
    """Name-search candidates with different artist IDs stay ambiguous."""
    candidates = [
        _candidate(1, "Album", ["Rock"], master_id=1, ids=_ID),
        _candidate(2, "Album", ["Rock"], master_id=2, ids=_OTHER_ID),
    ]
    assert rank_release_genres(candidates, "Album", _ARTIST, name_search=True) == (
        "ambiguous_identity",
        frozenset(),
        True,
    )
    assert rank_release_genres(candidates, "Album", _ARTIST, name_search=False) == (
        "tagged",
        frozenset({"Rock"}),
        True,
    )


def test_fallback_family_without_master_counts_once() -> None:
    """Same normalised title and identity without a master is one family."""
    candidates = [
        _candidate(1, "Album", ["Rock"]),
        _candidate(2, "Album (Deluxe Edition)", ["Pop"]),
        _candidate(3, "Album", ["Jazz"], master_id=9),
    ]
    status, _genres, _matched = rank_release_genres(
        candidates, "Album", _ARTIST, name_search=False
    )
    assert status == "conflict"
