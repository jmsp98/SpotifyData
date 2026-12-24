"""Synthetic checks for the Song Depth block in the Lookup artist profile.

The block shows the top song's share of an artist's qualifying credits, the
other songs' share, distinct songs and dates. Counts are plays, not listening
time, and come from the same artist_song_year table as Songs × Year.
"""

import json
from pathlib import Path

import pytest
from dash.development.base_component import Component

from src.dashboard.tabs.lookup import LookupTab
from src.pipeline.runner import RunPipeline

DOMINANT = "Dominant Artist"
SPREAD = "Spread Artist"
SOLO = "Solo Artist"


def _record(ts: str, track: str, artist: str, ms: int = 60_000) -> dict:
    return {
        "ts": ts,
        "ms_played": ms,
        "conn_country": "GB",
        "master_metadata_track_name": track,
        "master_metadata_album_artist_name": artist,
        "master_metadata_album_album_name": "Depth Album",
    }


def _records() -> list[dict]:
    records = []
    # Dominant: nine plays of one hit across 2023, one deep cut in 2024 -> 90% top.
    for day in range(1, 10):
        records.append(_record(f"2023-03-{day:02d}T10:00:00Z", "Hit", DOMINANT))
    records.append(_record("2024-06-15T10:00:00Z", "Deep Cut", DOMINANT))
    # Spread: four songs with two plays each across 2022-2024 -> 25% top, no half.
    for track in ("Alpha", "Beta", "Gamma", "Delta"):
        records.append(_record("2022-05-01T10:00:00Z", track, SPREAD))
        records.append(_record("2024-09-01T10:00:00Z", track, SPREAD))
    # Solo: one song only, so the top song takes every play.
    records.append(_record("2023-01-10T10:00:00Z", "Only Song", SOLO))
    records.append(_record("2023-02-10T10:00:00Z", "Only Song", SOLO))
    # A short skip does not count towards plays.
    records.append(_record("2023-04-01T10:00:00Z", "Skip Me", DOMINANT, ms=5_000))
    return records


@pytest.fixture
def depth_data(history_dir: Path) -> dict:
    """Process a synthetic export with contrasting artist song spreads."""
    for file in history_dir.glob("*.json"):
        file.unlink()
    (history_dir / "Streaming_History_Audio_2022-2024.json").write_text(
        json.dumps(_records()), encoding="utf-8"
    )
    pipeline = RunPipeline()
    pipeline.run()
    return pipeline.get_all_data()


def _text(component: object) -> list[str]:
    """Collect every string child in a Dash component tree."""
    if isinstance(component, str):
        return [component]
    if isinstance(component, Component):
        children = getattr(component, "children", None)
    else:
        children = component
    if children is None:
        return []
    if not isinstance(children, (list, tuple)):
        children = [children]
    found: list[str] = []
    for child in children:
        found.extend(_text(child))
    return found


def _profile(tab: LookupTab, artist: str, compare_with: str | None = None) -> str:
    return "\n".join(_text(tab._build_artist_profile(artist, compare_with)))


def _depth_text(tab: LookupTab, artist: str, compare_with: str | None = None) -> str:
    """Text of the Song Depth section only."""
    return "\n".join(_text(tab._build_artist_song_depth_section(artist, compare_with)))


def test_dominant_artist_shows_top_song_share_and_rest(depth_data: dict) -> None:
    text = _depth_text(LookupTab(depth_data), DOMINANT)
    assert "Hit accounts for most of the plays." in text
    assert "Top song: Hit, 9 of 10 plays (90.0%)" in text
    assert "Other songs: 1 play across 1 other song (10.0%)" in text
    assert "Distinct songs: 2" in text
    assert "Top song years: 2023 (1 year with plays)" in text


def test_spread_artist_has_no_dominant_song(depth_data: dict) -> None:
    text = _depth_text(LookupTab(depth_data), SPREAD)
    assert "No single song accounts for half of the plays." in text
    assert "Top song: Alpha, 2 of 8 plays (25.0%)" in text
    assert "Other songs: 6 plays across 3 other songs (75.0%)" in text
    assert "Distinct songs: 4" in text
    assert "Top song years: 2022, 2024 (2 years with plays)" in text


def test_contrasting_artists_do_not_share_numbers(depth_data: dict) -> None:
    tab = LookupTab(depth_data)
    dominant = _depth_text(tab, DOMINANT)
    spread = _depth_text(tab, SPREAD)
    assert "90.0%" in dominant and "90.0%" not in spread
    assert "25.0%" in spread and "25.0%" not in dominant


def test_single_song_artist_states_every_play_is_one_song(depth_data: dict) -> None:
    text = _depth_text(LookupTab(depth_data), SOLO)
    assert "All 2 plays are of one song: Only Song." in text
    assert "Other songs: None; every play is of the top song" in text
    assert "Distinct songs: 1" in text


def test_song_depth_bar_is_hidden_and_values_are_labelled(depth_data: dict) -> None:
    tab = LookupTab(depth_data)
    content = tab._build_artist_song_depth(DOMINANT, label=None)
    bar = content.children[2]
    assert getattr(bar, "aria-hidden") == "true"
    assert bar.children[0].style["width"] == "90.0000%"
    assert bar.children[1].style["width"] == "10.0000%"
    assert "Top song: Hit, 9 of 10 plays (90.0%)" in "\n".join(_text(content))


def test_comparison_renders_each_artist_with_its_own_numbers(depth_data: dict) -> None:
    tab = LookupTab(depth_data)
    text = _depth_text(tab, DOMINANT, compare_with=SPREAD)
    assert SPREAD in text
    assert "Top song: Hit, 9 of 10 plays (90.0%)" in text
    assert "Top song: Alpha, 2 of 8 plays (25.0%)" in text


def test_song_depth_points_to_existing_charts(depth_data: dict) -> None:
    text = _depth_text(LookupTab(depth_data), DOMINANT)
    assert "see Monthly Plays" in text
    assert "see Songs × Year" in text


def test_song_depth_dates_are_month_level(depth_data: dict) -> None:
    text = _depth_text(LookupTab(depth_data), DOMINANT)
    assert "Plays run from March 2023 to June 2024" in text
    assert "June 2024" in text and "15 June 2024" not in text


def test_song_depth_states_play_and_credit_scope(depth_data: dict) -> None:
    text = _depth_text(LookupTab(depth_data), DOMINANT)
    assert "at least 30 seconds" in text
    assert "counts separately" in text
    assert "not listening time" in text


def test_short_skip_is_not_counted_in_song_depth(depth_data: dict) -> None:
    text = _depth_text(LookupTab(depth_data), DOMINANT)
    assert "Skip Me" not in text
    assert "of 10 plays" in text  # the skip is not in the denominator


def test_unknown_artist_has_no_song_depth_numbers(depth_data: dict) -> None:
    tab = LookupTab(depth_data)
    text = _profile(tab, "Nobody Here")
    assert "No data found for 'Nobody Here'." in text
    assert "Top song:" not in text


def test_bounded_period_scopes_song_depth(depth_data: dict) -> None:
    tab = LookupTab(depth_data)._get_period_tab("year", 2023, None, None)
    text = _depth_text(tab, DOMINANT)
    assert "All 9 plays are of one song: Hit." in text
    assert "Top song: Hit, 9 of 9 plays (100.0%)" in text
    assert "Top song years: 2023 (1 year with plays)" in text
    assert "Other songs: None; every play is of the top song" in text


def test_empty_period_for_artist_shows_no_song_plays(depth_data: dict) -> None:
    tab = LookupTab(depth_data)._get_period_tab("year", 2021, None, None)
    text = _depth_text(tab, DOMINANT)
    assert "No song-level plays for 'Dominant Artist' in this period." in text
    assert "Top song:" not in text
