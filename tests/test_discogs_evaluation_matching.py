"""Synthetic checks for catalogue candidate retrieval in the evaluation.

Every name, title and release below is fictional. The real listening export
and any Discogs dump are never read. The cases stand in for the acceptance
patterns in ``docs/discogs-catalogue-import-plan.md``: a dash featured credit
backed by a track-scoped vocal credit, a parenthesised featured credit, a
collaboration, a namesake and a version that must not be substituted.
"""

import sqlite3
from collections.abc import Iterator

import pytest

from src.pipeline.discogs_catalogue_search import artist_key, title_key
from src.pipeline.discogs_evaluation_matching import (
    evaluation_candidates,
    split_featured_title,
)

_SCHEMA = """
CREATE TABLE releases (
    id INTEGER PRIMARY KEY, master_id INTEGER, title TEXT NOT NULL,
    year INTEGER, country TEXT, formats TEXT, labels TEXT, genres TEXT,
    styles TEXT, released TEXT
);
CREATE TABLE tracks (
    id INTEGER PRIMARY KEY,
    release_id INTEGER NOT NULL REFERENCES releases(id),
    title TEXT NOT NULL, title_key TEXT NOT NULL,
    position TEXT, duration TEXT
);
CREATE INDEX idx_tracks_title_key ON tracks(title_key);
CREATE TABLE credits (
    release_id INTEGER NOT NULL REFERENCES releases(id),
    track_id INTEGER REFERENCES tracks(id),
    artist_id INTEGER NOT NULL, name TEXT NOT NULL, name_key TEXT NOT NULL,
    variation TEXT, variation_key TEXT, role TEXT,
    kind TEXT NOT NULL CHECK (kind IN ('primary', 'extra'))
);
CREATE INDEX idx_credits_track_id ON credits(track_id);
CREATE INDEX idx_credits_release_id ON credits(release_id);
"""

# Artist IDs: 10 = Sol Ardent (resolved), 11 = Lio Vale, 12 = Mira Tesh,
# 13 = Other Band, 99 = a different artist who shares the name "Sol Ardent".
_RESOLVED = {10}

_RELEASE_TITLES = {
    1: "Dawn Sessions",
    2: "Glass Hour EP",
    3: "Joint Tapes",
    4: "Silent Sea",
    6: "Diana Works",
}

# (id, release_id, title, position)
_TRACKS = [
    (101, 1, "River Lights", "A1"),
    (102, 1, "River Lights - feat. Lio Vale", "A2"),
    (103, 1, "River Lights (Remix)", "A3"),
    (104, 1, "River Lights (Remix) - feat. Lio Vale", "A4"),
    (201, 2, "Glass Hour", "1"),
    (202, 2, "Glass Hour (feat. Mira Tesh)", "2"),
    (301, 3, "Shared Signal", "1"),
    (401, 4, "Night Drive", "1"),
    (501, 6, "Diana", "1"),
    (601, 6, "Diana (Instrumental)", "2"),
]

# (release_id, track_id, artist_id, name, variation, role, kind)
_CREDITS = [
    (1, 101, 10, "Sol Ardent", None, None, "primary"),
    (1, 102, 10, "Sol Ardent", None, None, "primary"),
    (1, 102, 11, "Lio Vale", None, "Vocals", "extra"),
    (1, 103, 10, "Sol Ardent", None, None, "primary"),
    (1, 104, 10, "Sol Ardent", None, None, "primary"),
    (1, 104, 11, "Lio Vale", None, "Vocals", "extra"),
    (1, None, 11, "Lio Vale", None, None, "extra"),
    (2, 201, 10, "Sol Ardent", None, None, "primary"),
    (2, 202, 10, "Sol Ardent", None, None, "primary"),
    (2, 202, 12, "Mira Tesh", None, "Featuring", "extra"),
    (2, None, 99, "Sol Ardent (2)", None, None, "primary"),
    (3, 301, 10, "Sol Ardent", None, None, "primary"),
    (3, 301, 13, "Other Band", None, None, "primary"),
    (4, 401, 99, "Sol Ardent (2)", None, None, "primary"),
    (6, 501, 10, "Sol Ardent", None, None, "primary"),
    (6, 601, 10, "Sol Ardent", None, None, "primary"),
]


@pytest.fixture
def catalogue() -> Iterator[sqlite3.Connection]:
    """Yield an in-memory catalogue of fictional releases and credits.

    :return: An open connection with the schema and synthetic rows.
    """
    db = sqlite3.connect(":memory:")
    db.executescript(_SCHEMA)
    db.executemany(
        "INSERT INTO releases (id, title) VALUES (?, ?)",
        list(_RELEASE_TITLES.items()),
    )
    _insert_tracks(db, _TRACKS)
    db.executemany(
        "INSERT INTO credits (release_id, track_id, artist_id, name, name_key,"
        " variation, variation_key, role, kind) VALUES (?,?,?,?,?,?,?,?,?)",
        [
            (
                rid,
                tid,
                aid,
                name,
                artist_key(name),
                variation,
                artist_key(variation) if variation else None,
                role,
                kind,
            )
            for rid, tid, aid, name, variation, role, kind in _CREDITS
        ],
    )
    db.commit()
    yield db
    db.close()


def _insert_tracks(db: sqlite3.Connection, rows: list[tuple]) -> None:
    """Insert track rows with their title keys.

    :param db: Connection to write to.
    :param rows: ``(id, release_id, title, position)`` tuples.
    """
    db.executemany(
        "INSERT INTO tracks (id, release_id, title, title_key, position)"
        " VALUES (?, ?, ?, ?, ?)",
        [(tid, rid, title, title_key(title), pos) for tid, rid, title, pos in rows],
    )


def _ids(results: list[dict]) -> list[int]:
    """Return the track ids of candidates in order.

    :param results: Candidate dicts.
    :return: Track ids.
    """
    return [row["track_id"] for row in results]


def test_split_keeps_qualifiers_and_removes_featured_clauses() -> None:
    """Dash and bracket featured clauses are removed; remix qualifiers stay."""
    assert split_featured_title("River Lights - feat. Lio Vale") == (
        "River Lights",
        ["Lio Vale"],
    )
    assert split_featured_title("River Lights (Remix) - feat. Lio Vale") == (
        "River Lights (Remix)",
        ["Lio Vale"],
    )
    assert split_featured_title("Glass Hour (feat. Mira Tesh & Lio Vale)") == (
        "Glass Hour",
        ["Mira Tesh", "Lio Vale"],
    )


def test_dash_featured_title_recovers_track_with_vocal_guest(
    catalogue: sqlite3.Connection,
) -> None:
    """A dash featured title recovers the track whose guest has a track vocal credit."""
    results = evaluation_candidates(
        catalogue, "River Lights - feat. Lio Vale", "Sol Ardent", _RESOLVED, []
    )

    assert _ids(results) == [102]
    assert "guest_credit_verified" in results[0]["evidence"]
    assert results[0]["guest_names"] == ["Lio Vale"]


def test_paren_featured_title_requires_track_scoped_guest(
    catalogue: sqlite3.Connection,
) -> None:
    """A parenthesised featured credit recovers only the track naming that guest."""
    results = evaluation_candidates(
        catalogue,
        "Glass Hour (feat. Mira Tesh)",
        "Sol Ardent",
        _RESOLVED,
        ["Glass Hour EP"],
    )

    assert _ids(results) == [202]
    assert "featured_title_base" in results[0]["evidence"]


def test_release_scope_guest_does_not_verify_featured_title(
    catalogue: sqlite3.Connection,
) -> None:
    """A release-level guest credit is not explicit track evidence."""
    results = evaluation_candidates(
        catalogue, "Glass Hour (feat. Lio Vale)", "Sol Ardent", _RESOLVED, []
    )

    assert results == []


def test_unknown_guest_drops_candidate(catalogue: sqlite3.Connection) -> None:
    """A guest with no track-scoped credit on the candidate blocks recovery."""
    results = evaluation_candidates(
        catalogue, "River Lights - feat. Mira Tesh", "Sol Ardent", _RESOLVED, []
    )

    assert results == []


def test_remix_qualifier_is_kept_when_featured_clause_removed(
    catalogue: sqlite3.Connection,
) -> None:
    """A featured remix title returns only the guest-backed remix, not the plain remix."""
    results = evaluation_candidates(
        catalogue,
        "River Lights (Remix) - feat. Lio Vale",
        "Sol Ardent",
        _RESOLVED,
        [],
    )

    assert _ids(results) == [104]


def test_instrumental_version_is_not_substituted(catalogue: sqlite3.Connection) -> None:
    """An instrumental query never returns the plain title, or the reverse."""
    instrumental = evaluation_candidates(
        catalogue, "Diana (Instrumental)", "Sol Ardent", _RESOLVED, []
    )
    plain = evaluation_candidates(catalogue, "Diana", "Sol Ardent", _RESOLVED, [])

    assert _ids(instrumental) == [601]
    assert _ids(plain) == [501]


def test_no_arbitrary_cap_returns_all_candidates(catalogue: sqlite3.Connection) -> None:
    """Every matching track is returned, beyond the default search limit of 20."""
    rows = [(9000 + n, 1, "Echo Shared", str(n)) for n in range(25)]
    _insert_tracks(catalogue, rows)
    catalogue.executemany(
        "INSERT INTO credits (release_id, track_id, artist_id, name, name_key,"
        " kind) VALUES (1, ?, 10, 'Sol Ardent', 'solardent', 'primary')",
        [(tid,) for tid, *_ in rows],
    )

    results = evaluation_candidates(
        catalogue, "Echo Shared", "Sol Ardent", _RESOLVED, []
    )

    assert len(results) == 25


def test_unrelated_namesake_is_rejected_without_matching_album(
    catalogue: sqlite3.Connection,
) -> None:
    """A namesake whose release title is not a listened album is not accepted."""
    results = evaluation_candidates(
        catalogue, "Night Drive", "Sol Ardent", _RESOLVED, ["Something Else"]
    )

    assert results == []


def test_out_of_set_match_needs_exact_title_album_and_dedicated_credit(
    catalogue: sqlite3.Connection,
) -> None:
    """With the ID search empty, the name fallback accepts the strongly evidenced track."""
    results = evaluation_candidates(
        catalogue, "Glass Hour", "Sol Ardent", {77}, ["Glass Hour"]
    )

    # 202 is the same title with a featured clause, which the title key ignores.
    assert _ids(results) == [201, 202]
    evidence = results[0]["evidence"]
    assert "out_of_set_name_match" in evidence
    assert "album_title_match" in evidence
    assert "dedicated_primary_credit" in evidence


def test_fallback_is_skipped_without_albums(catalogue: sqlite3.Connection) -> None:
    """Without listening album context the namesake is never recovered."""
    results = evaluation_candidates(
        catalogue, "Night Drive", "Sol Ardent", _RESOLVED, [None]
    )

    assert results == []


def test_joint_release_is_not_accepted_by_fallback(
    catalogue: sqlite3.Connection,
) -> None:
    """A joint release is not dedicated to one artist, so the fallback declines it.

    Limitation: SHY FX style joint credits are only found by the ID-scoped
    search. Canonical collaboration names are not in the schema, so they are
    not recovered here.
    """
    results = evaluation_candidates(
        catalogue, "Shared Signal", "Sol Ardent", {99}, ["Joint Tapes"]
    )

    assert results == []
