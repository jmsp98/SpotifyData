"""Synthetic checks for the experience library backend.

Histories are generated and run through the real preprocessor and aggregator, so
the expanded credit rows match production. No real listening history is used.
"""

from datetime import date

import pandas as pd
import pytest

from src.pipeline.aggregations import Aggregator
from src.pipeline.preprocessor import DataPreprocessor
from src.dashboard.experience_library import MAX_ROWS, Library


def _play(ts: str, ms: int, artist: str, track: str, album: str = "Album", **extra):
    """Build one raw streaming-history record in the Spotify export shape.

    :param ts: UTC end timestamp of the play
    :param ms: Milliseconds played
    :param artist: Album artist name as exported
    :param track: Track name as exported
    :param album: Album name as exported
    :param extra: Additional raw fields such as styles
    :return: Raw record dictionary
    """
    row = {
        "ts": ts,
        "ms_played": ms,
        "platform": "test",
        "conn_country": "GB",
        "master_metadata_album_artist_name": artist,
        "master_metadata_track_name": track,
        "master_metadata_album_album_name": album,
    }
    row.update(extra)
    return row


def _library(rows: list[dict]) -> Library:
    """Run raw records through the pipeline and wrap the expanded credits.

    :param rows: Raw records
    :return: Library over the synthetic history
    """
    prepared = DataPreprocessor().process(pd.DataFrame(rows))
    aggregator = Aggregator(prepared.all_plays, prepared.valid_plays).compute_all()
    return Library({"expanded_records": aggregator.expanded_records_df})


def _artist_row(library: Library, name: str) -> dict:
    """Return the artist search row for an exact name, using a broad search.

    :param library: Library under test
    :param name: Artist name
    :return: The matching row
    """
    rows = library.search({"kind": "artist", "query": name})["rows"]
    matches = [row for row in rows if row["artist"] == name]
    assert matches, f"{name} not found"
    return matches[0]


def test_identical_repeated_plays_count_each_time():
    """Genuinely identical records are separate plays, so they all count."""
    repeated = _play("2024-03-01T10:00:00Z", 120_000, "Solo", "Loop")
    library = _library([dict(repeated), dict(repeated)])

    row = _artist_row(library, "Solo")
    profile = library.profile({"kind": "artist", "artist": "Solo"})

    assert row["plays"] == 2
    assert row["minutes"] == 4.0
    assert profile["plays"] == 2
    assert profile["tracks"][0]["plays"] == 2


def test_featured_and_remix_credits_count_once_per_play():
    """One play with main, featured and remix credits gives each artist one play."""
    library = _library(
        [
            _play(
                "2024-03-01T10:00:00Z",
                200_000,
                "Lead",
                "Tune (feat. Guest) (Mixer Remix)",
            ),
            _play("2024-03-02T10:00:00Z", 200_000, "Mixer", "Own Track"),
        ]
    )

    assert _artist_row(library, "Lead")["plays"] == 1
    assert _artist_row(library, "Guest")["plays"] == 1
    assert _artist_row(library, "Mixer")["plays"] == 2

    guest = library.profile({"kind": "artist", "artist": "Guest"})
    assert guest["tracks"][0]["artist"] == "Lead"
    assert guest["tracks"][0]["roles"] == ["featured"]
    mixer = library.profile({"kind": "artist", "artist": "Mixer"})
    roles = {row["track"]: row["roles"] for row in mixer["tracks"]}
    assert roles["Own Track"] == ["main"]
    remix_track = [track for track in roles if track.startswith("Tune")][0]
    assert roles[remix_track] == ["remix"]


def test_repeated_plays_with_featured_and_remix_keep_their_multiplicity():
    """Two identical featured and remixed plays count twice for every credited artist."""
    repeated = _play(
        "2024-03-01T10:00:00Z", 200_000, "Lead", "Tune (feat. Guest) (Mixer Remix)"
    )
    # A skip makes Mixer a known artist for remix detection without adding plays.
    skip = _play("2024-03-03T10:00:00Z", 5_000, "Mixer", "Skipped")
    library = _library([dict(repeated), dict(repeated), skip])

    assert _artist_row(library, "Lead")["plays"] == 2
    assert _artist_row(library, "Guest")["plays"] == 2
    assert _artist_row(library, "Mixer")["plays"] == 2


def test_song_rows_display_the_real_original_artist():
    """A song reached through a featured credit keeps its original artist."""
    library = _library(
        [_play("2024-03-01T10:00:00Z", 200_000, "Lead", "Tune (feat. Guest)")]
    )

    rows = library.search({"kind": "song", "query": "Tune"})["rows"]

    assert len(rows) == 1
    assert rows[0]["artist"] == "Lead"
    assert rows[0]["track"].startswith("Tune")
    assert "songs" not in rows[0]


def test_search_ranks_by_time_and_caps_at_ten_rows():
    """Only the ten strongest matches are returned, so rank eleven is dropped."""
    library = _library(
        [
            _play(f"2024-03-01T1{i % 10}:00:00Z", 60_000 * i, f"Artist {i:02d}", "Song")
            for i in range(1, 12)
        ]
    )

    result = library.search({"measure": "time"})

    assert len(result["rows"]) == MAX_ROWS == 10
    assert result["rows"][0]["artist"] == "Artist 11"
    assert result["rows"][-1]["artist"] == "Artist 02"
    assert all(row["artist"] != "Artist 01" for row in result["rows"])


def test_skips_set_first_observation_but_not_totals():
    """A skip is the first observation but adds no plays or minutes."""
    library = _library(
        [
            _play("2019-05-01T10:00:00Z", 5_000, "Skipper", "Quick"),
            _play("2021-06-01T10:00:00Z", 60_000, "Skipper", "Full"),
        ]
    )

    row = _artist_row(library, "Skipper")
    profile = library.profile({"kind": "artist", "artist": "Skipper"})
    years = library.search({"kind": "artist", "first_year": "2019"})

    assert row["plays"] == 1
    assert row["minutes"] == 1.0
    assert profile["firstHeard"] == "2019-05-01"
    assert 2019 in library.search({"kind": "artist"})["firstYears"]
    assert [item["artist"] for item in years["rows"]] == ["Skipper"]


def test_profile_reports_utc_peaks_months_and_tracks():
    """Peak hour, peak day, months and the peak-day track list come from UTC history."""
    library = _library(
        [
            _play("2024-01-15T23:30:00Z", 600_000, "Night", "Long"),
            _play("2024-01-16T09:10:00Z", 120_000, "Night", "Short"),
            _play("2024-02-01T09:05:00Z", 60_000, "Night", "Later"),
        ]
    )

    profile = library.profile({"kind": "artist", "artist": "Night"})

    assert profile["minutes"] == 13.0
    assert profile["plays"] == 3
    assert profile["peakHour"] == 23
    assert profile["peakDay"] == "2024-01-15"
    assert profile["peakDayPlays"] == 1
    assert profile["months"] == [
        {"month": "2024-01", "minutes": 12.0, "plays": 2},
        {"month": "2024-02", "minutes": 1.0, "plays": 1},
    ]
    assert [row["track"] for row in profile["peakDayTracks"]] == ["Long"]
    assert len(profile["tracks"]) == 3
    assert len(profile["albums"]) == 1


def test_year_limits_listening_but_not_first_heard():
    """A year filter narrows totals and rows, while firstHeard uses all history."""
    library = _library(
        [
            _play("2020-02-01T10:00:00Z", 60_000, "Veteran", "Old"),
            _play("2024-02-01T10:00:00Z", 60_000, "Veteran", "New"),
        ]
    )

    profile = library.profile({"kind": "artist", "artist": "Veteran", "year": "2024"})
    search = library.search({"kind": "artist", "year": "2020"})

    assert profile["plays"] == 1
    assert profile["firstHeard"] == "2020-02-01"
    assert [row["track"] for row in profile["peakDayTracks"]] == ["New"]
    assert [row["artist"] for row in search["rows"]] == ["Veteran"]
    assert search["rows"][0]["plays"] == 1


def test_label_filter_and_minimum_songs_narrow_results():
    """Label filters use credited styles; minimum songs counts album tracks."""
    library = _library(
        [
            _play(
                "2024-03-01T10:00:00Z", 120_000, "Tagged", "Song A", styles=["House"]
            ),
            _play("2024-03-02T10:00:00Z", 120_000, "Plain", "Song B"),
            _play("2024-03-03T10:00:00Z", 120_000, "Band", "One", album="Wide"),
            _play("2024-03-04T10:00:00Z", 120_000, "Band", "Two", album="Wide"),
            _play("2024-03-05T10:00:00Z", 120_000, "Band", "Solo", album="Narrow"),
        ]
    )

    by_label = library.search({"kind": "artist", "label": "House"})
    none = library.search({"kind": "artist", "label": "Techno"})
    albums = library.search({"kind": "album", "minimum_songs": "2"})

    assert [row["artist"] for row in by_label["rows"]] == ["Tagged"]
    assert "House" in by_label["labels"]
    assert none["rows"] == []
    assert [row["album"] for row in albums["rows"]] == ["Wide"]
    assert albums["rows"][0]["songs"] == 2


def test_manual_alignment_keeps_repeats_and_merges_same_play_roles():
    """Identical credit rows repeat per genuine play; main and featured merge per play."""
    expanded = pd.DataFrame(
        [
            # Two genuine identical plays of X's track featuring Y.
            {
                "timestamp": "2024-04-01T12:00:00Z",
                "msPlayed": 60_000.0,
                "artistName": "X",
                "originalArtistName": "X",
                "trackName": "T",
                "featuredArtist": "Y",
                "artist_role": "main",
            },
            {
                "timestamp": "2024-04-01T12:00:00Z",
                "msPlayed": 60_000.0,
                "artistName": "X",
                "originalArtistName": "X",
                "trackName": "T",
                "featuredArtist": "Y",
                "artist_role": "main",
            },
            {
                "timestamp": "2024-04-01T12:00:00Z",
                "msPlayed": 60_000.0,
                "artistName": "Y",
                "originalArtistName": "X",
                "trackName": "T",
                "featuredArtist": "Y",
                "artist_role": "featured",
            },
            {
                "timestamp": "2024-04-01T12:00:00Z",
                "msPlayed": 60_000.0,
                "artistName": "Y",
                "originalArtistName": "X",
                "trackName": "T",
                "featuredArtist": "Y",
                "artist_role": "featured",
            },
            # One play where X is both main and featured: counts once for X.
            {
                "timestamp": "2024-04-02T12:00:00Z",
                "msPlayed": 60_000.0,
                "artistName": "X",
                "originalArtistName": "X",
                "trackName": "U",
                "featuredArtist": "X",
                "artist_role": "main",
            },
            {
                "timestamp": "2024-04-02T12:00:00Z",
                "msPlayed": 60_000.0,
                "artistName": "X",
                "originalArtistName": "X",
                "trackName": "U",
                "featuredArtist": "X",
                "artist_role": "featured",
            },
        ]
    )
    library = Library({"expanded_records": expanded})

    result = library.search({"kind": "artist"})
    plays = {row["artist"]: row["plays"] for row in result["rows"]}

    assert plays == {"X": 3, "Y": 2}


def test_profile_lists_are_capped_at_top_ten_and_keep_totals():
    """Track and album lists keep the strongest ten; totals and months use every row."""
    rows = []
    for i in range(1, 13):
        rows.append(
            _play(
                f"2024-05-{i:02d}T10:00:00Z",
                60_000 * i,
                "Prolific",
                f"Track {i:02d}",
                album=f"Album {i:02d}",
            )
        )
    library = _library(rows)

    profile = library.profile({"kind": "artist", "artist": "Prolific"})

    assert len(profile["tracks"]) == MAX_ROWS == 10
    assert len(profile["albums"]) == MAX_ROWS
    assert profile["tracks"][0]["track"] == "Track 12"
    assert profile["tracks"][-1]["track"] == "Track 03"
    assert profile["albums"][0]["album"] == "Album 12"
    assert profile["plays"] == 12
    assert profile["minutes"] == round(sum(range(1, 13)), 2)
    assert profile["months"] == [{"month": "2024-05", "minutes": 78.0, "plays": 12}]
    assert profile["peakDay"] == "2024-05-01"
    assert profile["peakDayTracks"][0]["track"] == "Track 01"
    assert len(profile["peakDayTracks"]) == 1


def test_song_and_album_search_query_is_literal_and_case_insensitive():
    """Query text with regex characters matches literally, ignoring case."""
    library = _library(
        [
            _play("2024-03-01T10:00:00Z", 120_000, "Dot", "A.B Remix", album="Dots"),
            _play("2024-03-02T10:00:00Z", 120_000, "Plus", "AxB", album="Plus Album"),
            _play("2024-03-03T10:00:00Z", 120_000, "Brackets", "Live (Take)"),
        ]
    )

    songs = library.search({"kind": "song", "query": "a.b"})
    brackets = library.search({"kind": "song", "query": "(TAKE"})
    open_bracket = library.search({"kind": "song", "query": "("})
    albums = library.search({"kind": "album", "query": "PLUS ALB"})

    assert [row["track"] for row in songs["rows"]] == ["A.B Remix"]
    assert [row["track"] for row in brackets["rows"]] == ["Live (Take)"]
    assert [row["track"] for row in open_bracket["rows"]] == ["Live (Take)"]
    assert [row["album"] for row in albums["rows"]] == ["Plus Album"]


@pytest.mark.parametrize(
    "params",
    [
        {"kind": "podcast"},
        {"measure": "loud"},
        {"year": "20x4"},
        {"year": "0"},
        {"first_year": "abc"},
        {"minimum_songs": "-1"},
        {"query": 5},
    ],
)
def test_invalid_search_parameters_raise_value_error(params):
    """Malformed search values are rejected rather than silently ignored."""
    library = _library([_play("2024-03-01T10:00:00Z", 60_000, "A", "B")])

    with pytest.raises(ValueError):
        library.search(params)


def test_invalid_profile_requests_raise_value_error():
    """Profiles need a kind, an artist, and the identity field for that kind."""
    library = _library([_play("2024-03-01T10:00:00Z", 60_000, "A", "B")])

    with pytest.raises(ValueError):
        library.profile({"artist": "A"})
    with pytest.raises(ValueError):
        library.profile({"kind": "song", "artist": "A"})
    with pytest.raises(ValueError):
        library.profile({"kind": "album", "artist": "A"})
    with pytest.raises(ValueError):
        library.search(["not", "a", "mapping"])  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Library({"records": pd.DataFrame()})


def test_missing_entities_raise_lookup_error():
    """Entities absent from the loaded history raise LookupError."""
    library = _library([_play("2024-03-01T10:00:00Z", 60_000, "A", "B", album="C")])

    with pytest.raises(LookupError):
        library.profile({"kind": "artist", "artist": "Nobody"})
    with pytest.raises(LookupError):
        library.profile({"kind": "song", "artist": "A", "track": "Missing"})
    with pytest.raises(LookupError):
        library.profile({"kind": "album", "artist": "A", "album": "Missing"})


def _library_with_master_years(
    rows: list[dict], years_by_track: dict[str, int | None]
) -> Library:
    """Run synthetic rows through the pipeline and attach discogsMasterYear per track.

    The column is added here so these tests do not depend on the enrichment step.

    :param rows: Raw records
    :param years_by_track: Track name to master year, or None for a missing value
    :return: Library whose expanded credits carry the nullable master-year column
    """
    prepared = DataPreprocessor().process(pd.DataFrame(rows))
    expanded = Aggregator(prepared.all_plays, prepared.valid_plays).compute_all()
    frame = expanded.expanded_records_df.copy()
    frame["discogsMasterYear"] = pd.array(
        [years_by_track.get(track) for track in frame["trackName"]], dtype="Int64"
    )
    return Library({"expanded_records": frame})


def test_release_era_is_known_when_all_valid_master_years_agree():
    """One distinct master year gives the year and decade, ignoring missing rows."""
    library = _library_with_master_years(
        [
            _play("2024-03-01T10:00:00Z", 120_000, "Band", "One", album="Record"),
            _play("2024-03-02T10:00:00Z", 120_000, "Band", "Two", album="Record"),
        ],
        {"One": 1994, "Two": None},
    )

    era = library.profile({"kind": "album", "artist": "Band", "album": "Record"})[
        "releaseEra"
    ]

    assert era == {"year": 1994, "decade": "1990s", "status": "known"}


def test_release_era_is_conflicting_when_master_years_differ():
    """Distinct valid master years for one album are not merged or guessed."""
    library = _library_with_master_years(
        [
            _play("2024-03-01T10:00:00Z", 120_000, "Band", "One", album="Record"),
            _play("2024-03-02T10:00:00Z", 120_000, "Band", "Two", album="Record"),
        ],
        {"One": 1994, "Two": 1999},
    )

    era = library.profile({"kind": "album", "artist": "Band", "album": "Record"})[
        "releaseEra"
    ]

    assert era == {"year": None, "decade": None, "status": "conflicting"}


def test_release_era_is_missing_without_a_valid_master_year():
    """Absent, null or implausible master years report missing, not a guess."""
    library = _library_with_master_years(
        [_play("2024-03-01T10:00:00Z", 120_000, "Band", "One", album="Record")],
        {"One": None},
    )
    absent = _library(
        [_play("2024-03-01T10:00:00Z", 120_000, "Band", "One", album="Record")]
    )
    implausible = _library_with_master_years(
        [_play("2024-03-01T10:00:00Z", 120_000, "Band", "One", album="Record")],
        {"One": 999},
    )

    expected = {"year": None, "decade": None, "status": "missing"}
    assert (
        library.profile({"kind": "album", "artist": "Band", "album": "Record"})[
            "releaseEra"
        ]
        == expected
    )
    assert (
        absent.profile({"kind": "album", "artist": "Band", "album": "Record"})[
            "releaseEra"
        ]
        == expected
    )
    assert (
        implausible.profile({"kind": "album", "artist": "Band", "album": "Record"})[
            "releaseEra"
        ]
        == expected
    )


def test_release_era_ignores_the_period_filter_and_first_heard():
    """Master year is metadata: a year filter changes listening, never the era."""
    library = _library_with_master_years(
        [
            _play("2023-05-01T10:00:00Z", 120_000, "Band", "One", album="Record"),
            _play("2024-03-02T10:00:00Z", 120_000, "Band", "One", album="Record"),
        ],
        {"One": 1994},
    )

    profile = library.profile(
        {"kind": "album", "artist": "Band", "album": "Record", "year": "2024"}
    )

    assert profile["plays"] == 1
    assert profile["firstHeard"] == "2023-05-01"
    assert profile["releaseEra"]["year"] == 1994


def test_release_era_matches_exact_album_and_artist_names():
    """Another artist's album with the same title never contributes a master year."""
    library = _library_with_master_years(
        [
            _play("2024-03-01T10:00:00Z", 120_000, "Band", "One", album="Record"),
            _play("2024-03-02T10:00:00Z", 120_000, "Other", "Two", album="Record"),
        ],
        {"One": 1994, "Two": 2011},
    )

    era = library.profile({"kind": "album", "artist": "Band", "album": "Record"})[
        "releaseEra"
    ]

    assert era == {"year": 1994, "decade": "1990s", "status": "known"}


def test_release_era_is_only_on_album_profiles():
    """Artist and song profiles carry no release-era key."""
    library = _library_with_master_years(
        [_play("2024-03-01T10:00:00Z", 120_000, "Band", "One", album="Record")],
        {"One": 1994},
    )

    assert "releaseEra" not in library.profile({"kind": "artist", "artist": "Band"})
    assert "releaseEra" not in library.profile(
        {"kind": "song", "artist": "Band", "track": "One"}
    )


def _library_with_enrichment(
    rows: list[dict], enrichment: dict[tuple, dict]
) -> Library:
    """Attach synthetic Discogs enrichment columns per (artist, album) pair.

    Columns mirror discogs_enrichment output (matched, ambiguous, genres, styles,
    discogsMasterYear). Pairs absent from enrichment get unavailable flags.

    :param rows: Raw records
    :param enrichment: (original artist, album) to enrichment values
    :return: Library whose expanded credits carry the enrichment columns
    """
    prepared = DataPreprocessor().process(pd.DataFrame(rows))
    frame = Aggregator(prepared.all_plays, prepared.valid_plays).compute_all()
    frame = frame.expanded_records_df.copy()
    pairs = list(zip(frame["originalArtistName"], frame["albumName"]))
    defaults = {"matched": None, "ambiguous": None, "genres": [], "styles": []}
    values = [enrichment.get(pair, {}) for pair in pairs]
    frame["matched"] = [item.get("matched", defaults["matched"]) for item in values]
    frame["ambiguous"] = [
        item.get("ambiguous", defaults["ambiguous"]) for item in values
    ]
    frame["genres"] = [item.get("genres", defaults["genres"]) for item in values]
    frame["styles"] = [item.get("styles", defaults["styles"]) for item in values]
    frame["discogsMasterYear"] = pd.array(
        [item.get("year") for item in values], dtype="Int64"
    )
    return Library({"expanded_records": frame})


def test_song_evidence_lists_every_album_carrying_the_track_separately():
    """A track on two albums gives two rows with their own classifications."""
    library = _library_with_enrichment(
        [
            _play("2024-03-01T10:00:00Z", 120_000, "Band", "Shared", album="Zed"),
            _play("2024-03-02T10:00:00Z", 120_000, "Band", "Shared", album="Alpha"),
        ],
        {
            ("Band", "Zed"): {
                "matched": True,
                "ambiguous": False,
                "genres": ["Rock"],
                "styles": ["Indie"],
                "year": 1990,
            },
            ("Band", "Alpha"): {
                "matched": True,
                "ambiguous": False,
                "genres": [],
                "styles": [],
                "year": 2001,
            },
        },
    )

    evidence = library.profile({"kind": "song", "artist": "Band", "track": "Shared"})[
        "evidence"
    ]

    assert evidence == {
        "albums": [
            {
                "album": "Alpha",
                "artist": "Band",
                "status": "no-tags",
                "genres": [],
                "styles": [],
                "masterYear": 2001,
            },
            {
                "album": "Zed",
                "artist": "Band",
                "status": "tagged",
                "genres": ["Rock"],
                "styles": ["Indie"],
                "masterYear": 1990,
            },
        ],
        "omittedAlbums": 0,
    }


def test_same_title_by_another_artist_is_not_evidence_for_this_artist():
    """Songs and albums match the exact original artist, never the title alone."""
    library = _library_with_enrichment(
        [
            _play("2024-03-01T10:00:00Z", 120_000, "Band", "Shared", album="Record"),
            _play("2024-03-02T10:00:00Z", 120_000, "Other", "Shared", album="Record"),
        ],
        {
            ("Band", "Record"): {
                "matched": True,
                "ambiguous": False,
                "genres": ["Rock"],
                "year": 1994,
            },
            ("Other", "Record"): {"matched": False, "ambiguous": False, "year": 2011},
        },
    )

    song = library.profile({"kind": "song", "artist": "Band", "track": "Shared"})
    album = library.profile({"kind": "album", "artist": "Band", "album": "Record"})

    assert [row["artist"] for row in song["evidence"]["albums"]] == ["Band"]
    assert song["evidence"]["albums"][0]["status"] == "tagged"
    assert album["evidence"]["albums"] == [
        {
            "album": "Record",
            "artist": "Band",
            "status": "tagged",
            "genres": ["Rock"],
            "styles": [],
            "masterYear": 1994,
        }
    ]


def test_featured_credit_does_not_add_the_featured_artists_albums():
    """A featured guest's album never appears in the lead artist's song evidence."""
    library = _library_with_enrichment(
        [
            _play(
                "2024-03-01T10:00:00Z",
                120_000,
                "Lead",
                "Tune (feat. Guest)",
                album="LeadAlbum",
            ),
            _play("2024-03-02T10:00:00Z", 120_000, "Guest", "Solo", album="GuestAlbum"),
        ],
        {("Lead", "LeadAlbum"): {"matched": False, "year": None}},
    )

    guest = library.profile({"kind": "artist", "artist": "Guest"})
    song = library.profile(
        {"kind": "song", "artist": "Lead", "track": "Tune (feat. Guest)"}
    )

    assert "evidence" not in guest
    assert [row["album"] for row in song["evidence"]["albums"]] == ["LeadAlbum"]
    assert song["evidence"]["albums"][0]["status"] == "no-match"


def test_ambiguous_albums_are_reported_even_when_they_have_tags():
    """Several matching masters give ambiguous, keeping the union of labels."""
    library = _library_with_enrichment(
        [_play("2024-03-01T10:00:00Z", 120_000, "Band", "One", album="Record")],
        {
            ("Band", "Record"): {
                "matched": True,
                "ambiguous": True,
                "genres": ["Jazz", "Rock"],
                "styles": ["Fusion"],
                "year": None,
            }
        },
    )

    album = library.profile({"kind": "album", "artist": "Band", "album": "Record"})

    assert album["evidence"] == {
        "albums": [
            {
                "album": "Record",
                "artist": "Band",
                "status": "ambiguous",
                "genres": ["Jazz", "Rock"],
                "styles": ["Fusion"],
                "masterYear": None,
            }
        ],
        "omittedAlbums": 0,
    }


def test_unknown_enrichment_is_reported_as_unavailable_not_as_no_match():
    """Without enrichment flags the status is unavailable, never a guessed match."""
    library = _library(
        [_play("2024-03-01T10:00:00Z", 120_000, "Band", "One", album="Record")]
    )

    album = library.profile({"kind": "album", "artist": "Band", "album": "Record"})

    assert album["evidence"]["albums"][0]["status"] == "unavailable"
    assert album["evidence"]["albums"][0]["masterYear"] is None


def test_evidence_includes_short_listening_in_the_active_year():
    """Taste counts short listening, so its possible album evidence does too."""
    library = _library_with_enrichment(
        [
            _play("2020-03-01T10:00:00Z", 120_000, "Band", "One", album="Old"),
            _play("2024-03-01T10:00:00Z", 120_000, "Band", "One", album="New"),
            _play("2024-03-02T10:00:00Z", 5_000, "Band", "One", album="Skipped"),
        ],
        {
            ("Band", "Old"): {"matched": True, "ambiguous": False, "genres": ["A"]},
            ("Band", "New"): {"matched": True, "ambiguous": False, "genres": ["B"]},
        },
    )

    profile = library.profile(
        {"kind": "song", "artist": "Band", "track": "One", "year": "2024"}
    )

    assert [row["album"] for row in profile["evidence"]["albums"]] == ["New", "Skipped"]
    assert profile["evidence"]["omittedAlbums"] == 0


def test_evidence_rows_are_bounded_with_an_overflow_count_in_stable_order():
    """Twelve albums keep the first ten in stable order and count two omitted."""
    rows = [
        _play(
            f"2024-03-{day:02d}T10:00:00Z",
            120_000,
            "Band",
            "Song",
            album=f"Album {day:02d}",
        )
        for day in range(1, 13)
    ]
    library = _library_with_enrichment(rows, {})

    evidence = library.profile({"kind": "song", "artist": "Band", "track": "Song"})[
        "evidence"
    ]

    assert len(evidence["albums"]) == MAX_ROWS == 10
    assert evidence["omittedAlbums"] == 2
    assert [row["album"] for row in evidence["albums"]][:2] == [
        "Album 01",
        "Album 02",
    ]


def test_evidence_has_no_raw_identifiers_or_revisions():
    """Output carries only the documented fields, never raw enrichment metadata."""
    library = _library_with_enrichment(
        [_play("2024-03-01T10:00:00Z", 120_000, "Band", "One", album="Record")],
        {
            ("Band", "Record"): {
                "matched": True,
                "ambiguous": False,
                "genres": ["Rock"],
                "year": 1994,
            }
        },
    )

    evidence = library.profile({"kind": "album", "artist": "Band", "album": "Record"})[
        "evidence"
    ]

    assert set(evidence) == {"albums", "omittedAlbums"}
    assert set(evidence["albums"][0]) == {
        "album",
        "artist",
        "status",
        "genres",
        "styles",
        "masterYear",
    }


def test_song_profile_reports_observed_dates_including_a_final_short_listen():
    """Year-scoped song profile keeps first and monthly scope, but last observed spans all history."""
    library = _library(
        [
            _play("2019-05-01T10:00:00Z", 60_000, "Band", "Song"),
            _play("2021-06-01T10:00:00Z", 60_000, "Band", "Song"),
            _play("2022-06-01T10:00:00Z", 60_000, "Band", "Other"),
            _play("2024-03-10T10:00:00Z", 5_000, "Band", "Song"),
        ]
    )

    profile = library.profile(
        {"kind": "song", "artist": "Band", "track": "Song", "year": "2021"}
    )

    assert profile["minutes"] == 1.0
    assert profile["plays"] == 1
    assert profile["firstHeard"] == "2019-05-01"
    assert profile["lastHeard"] == "2024-03-10"
    assert profile["months"] == [{"month": "2021-06", "minutes": 1.0, "plays": 1}]
    expected_gap = max(
        (date(2021, 6, 1) - date(2019, 5, 1)).days,
        (date(2024, 3, 10) - date(2021, 6, 1)).days,
    )
    assert profile["longestGapDays"] == expected_gap


def test_longest_gap_is_none_when_fewer_than_two_dates_are_observed():
    """Several observations on one UTC day count as a single observed date."""
    library = _library(
        [
            _play("2020-01-01T08:00:00Z", 60_000, "Solo", "Once"),
            _play("2020-01-01T20:00:00Z", 5_000, "Solo", "Once"),
        ]
    )

    profile = library.profile({"kind": "artist", "artist": "Solo"})

    assert profile["firstHeard"] == "2020-01-01"
    assert profile["lastHeard"] == "2020-01-01"
    assert profile["longestGapDays"] is None
