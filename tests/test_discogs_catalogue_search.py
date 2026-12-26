"""Acceptance fixtures for the read-only Discogs catalogue track search.

All names and metadata below are fictional. The schema follows the shared
catalogue contract: releases, tracks and credits, with track-level and
release-level credits and separate artist aliases.
"""

import json
import sqlite3
from collections.abc import Iterator

import pytest

from src.pipeline.discogs_catalogue_search import (
    _CREDIT_SELECT,
    artist_disambiguator,
    artist_key,
    search_tracks,
    song_key,
    song_title,
    title_key,
)
from src.pipeline.discogs_genre_fallback import song_family_genres

_SCHEMA = """
CREATE TABLE releases (
    id INTEGER PRIMARY KEY,
    master_id INTEGER,
    title TEXT NOT NULL,
    year INTEGER,
    country TEXT,
    formats TEXT,
    labels TEXT,
    genres TEXT,
    styles TEXT,
    released TEXT
);
CREATE TABLE tracks (
    id INTEGER PRIMARY KEY,
    release_id INTEGER NOT NULL REFERENCES releases(id),
    title TEXT NOT NULL,
    title_key TEXT NOT NULL,
    position TEXT,
    duration TEXT
);
CREATE INDEX idx_tracks_title_key ON tracks(title_key);
CREATE TABLE credits (
    release_id INTEGER NOT NULL REFERENCES releases(id),
    track_id INTEGER REFERENCES tracks(id),
    artist_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL,
    variation TEXT,
    variation_key TEXT,
    role TEXT,
    kind TEXT NOT NULL CHECK (kind IN ('primary', 'extra'))
);
CREATE INDEX idx_credits_track_id ON credits(track_id);
CREATE INDEX idx_credits_release_id ON credits(release_id);
CREATE TABLE artist_aliases (
    artist_id INTEGER NOT NULL,
    alias_id INTEGER NOT NULL,
    name TEXT NOT NULL
);
"""


def test_release_credit_lookup_uses_matching_release_ids() -> None:
    """The release branch must seek by release ID, not walk all NULL track IDs."""
    with sqlite3.connect(":memory:") as db:
        db.executescript(_SCHEMA)
        plan = db.execute(
            "EXPLAIN QUERY PLAN " + _CREDIT_SELECT, ("mensuro", "mensuro")
        ).fetchall()

    assert any("idx_credits_release_id (release_id=?)" in row[3] for row in plan)


def test_song_family_search_finds_sibling_mix_without_changing_exact_search(
    catalogue: sqlite3.Connection,
) -> None:
    """The original and sibling mix share a search key, not a recording key."""
    catalogue.execute("ALTER TABLE tracks ADD COLUMN song_key TEXT")
    catalogue.execute("CREATE INDEX idx_tracks_song_key ON tracks(song_key)")
    catalogue.execute("UPDATE tracks SET song_key = 'glasshour' WHERE id IN (401, 402)")
    assert not search_tracks(catalogue, "Glass Hour - Radio Edit", "Sol Ardent")
    assert {
        c["track_id"]
        for c in search_tracks(
            catalogue, "Glass Hour - Radio Edit", "Sol Ardent", song_family=True
        )
    } == {401, 402}


def test_family_evidence_does_not_cross_performers(
    catalogue: sqlite3.Connection,
) -> None:
    """An explicit cover performer overrides the original artist's release credit."""
    catalogue.execute("ALTER TABLE tracks ADD COLUMN song_key TEXT")
    catalogue.execute("CREATE INDEX idx_tracks_song_key ON tracks(song_key)")
    catalogue.execute("UPDATE tracks SET song_key = 'glasshour' WHERE id IN (401, 402)")
    catalogue.execute(
        "UPDATE credits SET artist_id = 99, name = 'Cover Band', name_key = 'coverband' "
        "WHERE track_id = 401 AND kind = 'primary'"
    )
    catalogue.execute(
        "INSERT INTO credits VALUES (4, 402, 99, 'Cover Band', 'coverband', NULL, NULL, NULL, 'primary')"
    )
    result, _ = song_family_genres(
        catalogue, "Sol Ardent", "Glass Hour - Radio Edit", {"Glass Hour EP"}, {15}
    )
    assert result == {}


def test_exact_named_remix_uses_explicit_remixer_credit(
    catalogue: sqlite3.Connection,
) -> None:
    """A remixer credit verifies that mix, not the remixer as original performer."""
    catalogue.execute(
        "INSERT INTO credits VALUES (4, 402, 99, 'Producer', 'producer', NULL, NULL, 'Remix', 'extra')"
    )
    result, _ = song_family_genres(
        catalogue, "Producer", "Glass Hour (Producer Mix)", {"Glass Hour EP"}, {99}
    )
    assert result == {"Glass Hour EP": ("remix_credit", ["Electronic"])}
    sibling, _ = song_family_genres(
        catalogue, "Producer", "Glass Hour (Radio Edit)", {"Glass Hour EP"}, {99}
    )
    assert sibling == {}


def test_alternate_title_requires_the_same_single_master(
    catalogue: sqlite3.Connection,
) -> None:
    """An album title suggests a spelling, but the lead slots and master verify it."""
    single = json.dumps([{"descriptions": ["Single"]}])
    catalogue.execute(
        "UPDATE releases SET master_id = 80, formats = ? WHERE id = 4", (single,)
    )
    catalogue.execute("UPDATE tracks SET position = 'A1' WHERE id = 401")
    catalogue.execute(
        "INSERT INTO releases VALUES (5,80,'Evening Lights',NULL,NULL,?,'[]','[\"Rock\"]','[]',NULL)",
        (single,),
    )
    catalogue.execute(
        "INSERT INTO tracks VALUES (601,5,'Evening Lights','eveninglights','A1',NULL)"
    )
    catalogue.execute(
        "INSERT INTO credits VALUES (5,601,15,'Sol Ardent (2)','solardent',NULL,NULL,NULL,'primary')"
    )
    args = (catalogue, "Sol Ardent", "Glass Hour", {"Evening Lights"}, {15})
    matches, _ = song_family_genres(*args)
    assert matches == {"Evening Lights": ("title_variant_estimate", ["Rock"])}
    catalogue.execute("UPDATE releases SET master_id = 81 WHERE id = 5")
    matches, _ = song_family_genres(*args)
    assert matches == {"Evening Lights": ("track", ["Electronic"])}


_RELEASES = [
    (
        1,
        900,
        "Dawn Sessions",
        2019,
        "UK",
        '["Vinyl"]',
        '["Lantern Records"]',
        '["Electronic"]',
        '["Downtempo"]',
        "2019-05-03",
    ),
    (
        2,
        None,
        "Harbour Tapes",
        2016,
        "US",
        '["Cassette"]',
        '["Tidewater"]',
        '["Rock"]',
        '["Indie Rock"]',
        "2016",
    ),
    (
        3,
        901,
        "Night Shift",
        2021,
        "DE",
        '["CD"]',
        '["Quiet Hall"]',
        '["Pop"]',
        '["Synthpop"]',
        "2021-02-12",
    ),
    (
        4,
        None,
        "Glass Hour EP",
        2018,
        "UK",
        '["File"]',
        '["Self-released"]',
        '["Electronic"]',
        "[]",
        None,
    ),
]

# (id, release_id, title, position, duration)
_TRACKS = [
    (101, 1, "Mensuro (feat. Lio Vale)", "A1", "3:41"),
    (102, 1, "Diana (Instrumental)", "A2", "4:02"),
    (201, 2, "Men Suro", "B1", "2:58"),
    (301, 3, "Diana", "1", "3:30"),
    (401, 4, "Glass Hour", "1", "5:10"),
    (402, 4, "Glass Hour (Producer Mix)", "2", "4:44"),
    (501, 1, "Shared Light", "B2", "3:15"),
    (701, 4, "Mensuro", "3", "2:20"),
]


def test_fuzzy_title_does_not_cross_numbered_parts(
    catalogue: sqlite3.Connection,
) -> None:
    """The same performer and album do not make two numbered parts the same song."""
    catalogue.execute(
        "UPDATE tracks SET title = 'Chapter 2', title_key = 'chapter2' WHERE id = 401"
    )
    matches, _ = song_family_genres(
        catalogue, "Sol Ardent", "Chapter 1", {"Glass Hour EP"}, {15}
    )
    assert not matches


# (release_id, track_id, artist_id, name, variation, role, kind)
_CREDITS = [
    (1, 101, 10, "Sol Ardent", None, None, "primary"),
    (1, 101, 11, "Lio Vale", None, "Featuring", "extra"),
    (1, 102, 12, "Night Harbour", None, None, "primary"),
    (2, 201, 13, "Other Band", None, None, "primary"),
    (2, None, 10, "Sol Ardent", None, None, "primary"),
    (3, 301, 12, "Night Harbour", "Nite Harbor", None, "primary"),
    (4, 401, 15, "Sol Ardent (2)", None, None, "primary"),
    (4, 402, 14, "Mira Tesh", None, "Producer", "extra"),
    (1, 501, 16, "Ada Quill", None, None, "primary"),
    (1, 501, 17, "Ben Rook", None, None, "primary"),
    (4, None, 18, "Sol Ardent", None, None, "primary"),
]


@pytest.fixture
def catalogue() -> Iterator[sqlite3.Connection]:
    """Yield an in-memory catalogue with synthetic acceptance data.

    :return: An open connection with the shared schema and fictional rows.
    """
    db = sqlite3.connect(":memory:")
    db.executescript(_SCHEMA)
    db.executemany("INSERT INTO releases VALUES (?,?,?,?,?,?,?,?,?,?)", _RELEASES)
    db.executemany(
        "INSERT INTO tracks VALUES (?,?,?,?,?,?)",
        [
            (tid, rid, title, title_key(title), pos, dur)
            for tid, rid, title, pos, dur in _TRACKS
        ],
    )
    db.executemany(
        "INSERT INTO credits VALUES (?,?,?,?,?,?,?,?,?)",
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


def _track_ids(results: list[dict]) -> list[int]:
    """Return the track ids of search results in order.

    :param results: Candidate dicts from ``search_tracks``.
    :return: List of track ids.
    """
    return [row["track_id"] for row in results]


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("Men Suro", "Mensuro"),
        ("MENSURO", "Mensuro"),
        ("Mensuró", "Mensuro"),
        ("Song (feat. Guest)", "Song"),
        ("Song [Featuring Guest]", "Song"),
        ("Diana - Instrumental", "Diana (Instrumental)"),
    ],
)
def test_title_key_treats_spelling_and_spacing_as_equal(left: str, right: str) -> None:
    """Spacing, case, diacritics and featured parentheses do not change the key."""
    assert title_key(left) == title_key(right)


def test_title_key_keeps_bare_featured_text_outside_parentheses() -> None:
    """Only explicit parenthesised or bracketed featured clauses are removed."""
    assert title_key("Song ft. Guest") != title_key("Song")


@pytest.mark.parametrize(
    "qualified",
    [
        "Diana (Instrumental)",
        "Song (Radio Edit)",
        "Song (2011 Remaster)",
        "Song (Live)",
    ],
)
def test_title_key_keeps_mix_edit_version_and_instrumental_qualifiers(
    qualified: str,
) -> None:
    """Qualifiers that change the recording stay in the key."""
    base = qualified.split(" (")[0]
    assert title_key(qualified) != title_key(base)


def test_artist_key_ignores_punctuation_and_disambiguator() -> None:
    """Punctuation is dropped and a terminal disambiguator is a candidate only."""
    assert artist_key("P!nk") == artist_key("Pnk") == "pnk"
    assert artist_key("Sol Ardent (2)") == artist_key("Sol Ardent")
    assert artist_disambiguator("Sol Ardent (2)") == 2
    assert artist_disambiguator("Sol Ardent") is None


def test_track_credit_match_is_primary_and_not_a_release_override(
    catalogue: sqlite3.Connection,
) -> None:
    """A primary track credit is returned with artist evidence and no match claim."""
    results = search_tracks(catalogue, "Mensuro", "Sol Ardent")

    first = results[0]
    assert first["track_id"] == 101
    assert "release_credit_overridden" not in first["evidence"]
    assert "artist_name" in first["evidence"]
    assert first["version"] == "Mensuro (feat. Lio Vale)"
    assert first["release"]["formats"] == ["Vinyl"]
    assert first["release"]["year"] == 2019
    assert {
        "artist_id": 10,
        "name": "Sol Ardent",
        "variation": None,
        "scope": "track",
        "kind": "primary",
        "role": None,
    } in first["artist_credits"]


def test_track_primary_beats_release_only_candidate(
    catalogue: sqlite3.Connection,
) -> None:
    """Track 101 (track-level credit) ranks above track 701 (release-level credit only)."""
    results = search_tracks(catalogue, "Mensuro", "Sol Ardent")

    assert _track_ids(results) == [101, 701]
    assert "release_credit_overridden" not in results[0]["evidence"]


def test_explicit_track_credit_blocks_release_override(
    catalogue: sqlite3.Connection,
) -> None:
    """Release-level Sol Ardent must not match Men Suro, whose track credit is Other Band."""
    assert 201 not in _track_ids(search_tracks(catalogue, "Men Suro", "Sol Ardent"))
    results = search_tracks(catalogue, "Men Suro", "Other Band")
    assert _track_ids(results) == [201]
    assert "release_credit_overridden" in results[0]["evidence"]


def test_featured_only_for_approved_extra_roles(catalogue: sqlite3.Connection) -> None:
    """Lio Vale is featured through an approved role; Mira Tesh as producer is not."""
    featured = search_tracks(catalogue, "Mensuro", "Lio Vale")
    assert _track_ids(featured) == [101]
    assert "featured_credit" in featured[0]["evidence"]
    assert "approved_featured_role" in featured[0]["evidence"]
    assert featured[0]["matched_artist_ids"] == [11]

    assert search_tracks(catalogue, "Glass Hour (Producer Mix)", "Mira Tesh") == []


def test_diana_instrumental_has_no_exact_replacement(
    catalogue: sqlite3.Connection,
) -> None:
    """The instrumental is never returned for the plain title, nor vice versa."""
    plain = search_tracks(catalogue, "Diana", "Night Harbour")
    assert _track_ids(plain) == [301]

    instrumental = search_tracks(catalogue, "Diana (Instrumental)", "Night Harbour")
    assert _track_ids(instrumental) == [102]
    assert search_tracks(catalogue, "Diana (Instrumental)", "Nite Harbor") == []


def test_anv_variation_matches_as_variation(catalogue: sqlite3.Connection) -> None:
    """The Discogs ANV matches the query but is labelled as a variation match."""
    results = search_tracks(catalogue, "Diana", "Nite Harbor")

    assert _track_ids(results) == [301]
    assert "variation_match" in results[0]["evidence"]


def test_disambiguator_is_candidate_evidence_only(
    catalogue: sqlite3.Connection,
) -> None:
    """A disambiguated stored name is returned as a candidate with its flag."""
    results = search_tracks(catalogue, "Glass Hour", "Sol Ardent")

    assert _track_ids(results) == [401]
    assert "artist_disambiguator_candidate" in results[0]["evidence"]
    assert results[0]["matched_artist_ids"] == [15]


def test_joint_credit_requires_every_part_on_the_track(
    catalogue: sqlite3.Connection,
) -> None:
    """Ada Quill & Ben Rook matches only when both primary credits are present."""
    results = search_tracks(catalogue, "Shared Light", "Ada Quill & Ben Rook")
    assert _track_ids(results) == [501]
    assert "joint_credit" in results[0]["evidence"]

    assert search_tracks(catalogue, "Shared Light", "Ada Quill & Other Band") == []


def test_empty_and_limited_queries(catalogue: sqlite3.Connection) -> None:
    """Blank input returns nothing and the limit caps the result length."""
    assert search_tracks(catalogue, "", "Sol Ardent") == []
    assert search_tracks(catalogue, "Mensuro", "  ") == []
    assert len(search_tracks(catalogue, "Mensuro", "Sol Ardent", limit=1)) == 1


def test_search_is_read_only(catalogue: sqlite3.Connection) -> None:
    """Searching issues no writes."""
    before = catalogue.total_changes
    search_tracks(catalogue, "Mensuro", "Sol Ardent")
    assert catalogue.total_changes == before


def _add_track(
    db: sqlite3.Connection,
    track_id: int,
    release_id: int,
    title: str,
    artist_id: int,
    name: str,
) -> None:
    """Insert one synthetic track with a single primary track-level credit.

    :param db: Catalogue connection from the fixture.
    :param track_id: New track id.
    :param release_id: Existing release id the track belongs to.
    :param title: Track title as stored.
    :param artist_id: Primary artist id.
    :param name: Primary artist name as stored.
    """
    db.execute(
        "INSERT INTO tracks VALUES (?,?,?,?,?,?)",
        (track_id, release_id, title, title_key(title), "B9", None),
    )
    db.execute(
        "INSERT INTO credits VALUES (?,?,?,?,?,?,?,?,?)",
        (
            release_id,
            track_id,
            artist_id,
            name,
            artist_key(name),
            None,
            None,
            None,
            "primary",
        ),
    )


def test_numbered_part_survives_trailing_live_qualifier() -> None:
    """A live qualifier after a numbered part must not erase the part number."""
    assert song_title("Chapter - Part 1 - Live") == "Chapter - Part 1"
    assert song_key("Chapter - Part 1 - Live") == song_key("Chapter - Part 1")
    assert song_key("Chapter - Part 1 - Live") != song_key("Chapter - Part 2")


def test_live_part_one_does_not_match_part_two(catalogue: sqlite3.Connection) -> None:
    """A live Part 1 is not evidence for Part 2, even with the same artist and album."""
    _add_track(catalogue, 901, 4, "Chapter - Part 1 - Live", 15, "Sol Ardent (2)")
    catalogue.execute("ALTER TABLE tracks ADD COLUMN song_key TEXT")
    catalogue.execute("CREATE INDEX idx_tracks_song_key ON tracks(song_key)")
    catalogue.execute("UPDATE tracks SET song_key = 'chapterpart1' WHERE id = 901")
    matches, _ = song_family_genres(
        catalogue, "Sol Ardent", "Chapter - Part 2", {"Glass Hour EP"}, {15}
    )
    assert matches == {}


def test_fuzzy_title_does_not_match_distinct_plural(
    catalogue: sqlite3.Connection,
) -> None:
    """Night Drives is a different song from Night Drive, not a spelling variant."""
    _add_track(catalogue, 902, 4, "Night Drives", 15, "Sol Ardent (2)")
    matches, _ = song_family_genres(
        catalogue, "Sol Ardent", "Night Drive", {"Glass Hour EP"}, {15}
    )
    assert matches == {}


def test_verified_live_variant_still_matches_its_base_song(
    catalogue: sqlite3.Connection,
) -> None:
    """Dropping a trailing live qualifier keeps a verified variant of the same song."""
    _add_track(catalogue, 903, 4, "Night Drive (Live)", 15, "Sol Ardent (2)")
    matches, _ = song_family_genres(
        catalogue, "Sol Ardent", "Night Drive", {"Glass Hour EP"}, {15}
    )
    assert matches == {"Glass Hour EP": ("related_version_estimate", ["Electronic"])}


def test_conflicting_namesake_does_not_supply_genres(
    catalogue: sqlite3.Connection,
) -> None:
    """A different artist with a disambiguated name does not verify this artist's song."""
    matches, _ = song_family_genres(
        catalogue, "Sol Ardent", "Glass Hour", {"Glass Hour EP"}, {10}
    )
    assert matches == {}
