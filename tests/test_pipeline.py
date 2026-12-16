"""Characterise observable pipeline results with synthetic history."""

from datetime import date

import pandas as pd


def test_play_threshold_and_album_identity(pipeline_data: dict) -> None:
    """A 30-second record counts, while a shorter record is excluded from rankings."""
    plays = pipeline_data["valid_plays"]
    assert set(plays["trackName"]) == {
        "Duet (feat. Guest)",
        "Dance (Mixer Remix)",
        "Solo",
    }
    assert set(plays["msPlayed"]) == {30000, 60000, 120000}

    albums = pipeline_data["plays_per_album"]
    assert set(
        zip(albums["albumName"], albums["artistName"], albums["play_count"])
    ) == {
        ("Shared", "Artist A", 1),
        ("Shared", "Artist B", 1),
        ("Other", "Mixer", 1),
    }
    assert pipeline_data["play_summary"].iloc[0]["total_time_minutes"] == 4.0


def test_featured_and_remix_artists_are_expanded(pipeline_data: dict) -> None:
    """Artist rankings credit the main, featured and remix roles."""
    expanded = pipeline_data["expanded_valid_plays"]
    roles = set(
        zip(expanded["artistName"], expanded["artist_role"], expanded["trackName"])
    )
    assert ("Artist A", "main", "Duet (feat. Guest)") in roles
    assert ("Guest", "featured", "Duet (feat. Guest)") in roles
    assert ("Artist B", "main", "Dance (Mixer Remix)") in roles
    assert ("Mixer", "remix", "Dance (Mixer Remix)") in roles


def test_offset_timestamp_is_normalised_to_utc(pipeline_data: dict) -> None:
    """An offset timestamp near midnight belongs to the previous UTC year."""
    play = pipeline_data["valid_plays"].set_index("trackName").loc["Duet (feat. Guest)"]
    assert play["timestamp"] == pd.Timestamp("2023-12-31 23:15:00")
    assert play["date"] == date(2023, 12, 31)
    assert play["year"] == 2023
    years = pipeline_data["plays_per_year"].set_index("trackName")
    assert years.loc["Duet (feat. Guest)", "year"] == 2023


def test_daily_listening_uses_country_timezone(pipeline_data: dict) -> None:
    """A summer GB record near midnight contributes to the next local date."""
    daily = pipeline_data["listeningpattern_daily"].set_index("date")
    assert daily.loc[date(2024, 7, 1), "hours_listened"] == 0
    assert daily.loc[date(2024, 7, 2), "hours_listened"] == 120000 / 3600000
    assert daily.loc[date(2024, 1, 1), "hours_listened"] == 60000 / 3600000
