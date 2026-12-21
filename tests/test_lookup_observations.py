"""Synthetic checks for observation and play dates in Lookup profiles.

A play is an included record of at least 30 seconds. Records with an unknown
duration, a duration over one hour, or no valid timestamp never count. Bounded
periods report the earliest play in the selected data and, when it differs,
the earliest imported play overall. Dates show the day, so plays in the same
month stay distinct.
"""

import json
from pathlib import Path

import pandas as pd
import pytest
from dash import Dash, html
from dash.development.base_component import Component

from src.dashboard.app import DashboardApp
from src.dashboard.tabs.lookup import LookupTab
from src.pipeline.lookup_analytics import calculate_lookup_data
from src.pipeline.period import select_period
from src.pipeline.runner import RunPipeline

ARTIST = "Artist Q"
EARLY_TRACK = "Early Track"
LATER_TRACK = "Later Track"
SAME_MONTH_ARTIST = "Artist R"
BOUNDARY_ARTIST = "Artist S"
HOST_ARTIST = "Host Artist"
GUEST_ARTIST = "Guest Artist"
REMIX_HOST = "Remix Host"
REMIX_ARTIST = "Phantom"


def _record(ts: str | None, ms: int | None, track: str, artist: str = ARTIST) -> dict:
    return {
        "ts": ts,
        "ms_played": ms,
        "conn_country": "GB",
        "master_metadata_track_name": track,
        "master_metadata_album_artist_name": artist,
        "master_metadata_album_album_name": "Observation Album",
    }


@pytest.fixture
def observation_data(history_dir: Path) -> dict:
    """Process a synthetic export covering each exclusion rule and credit type."""
    records = [
        # Artist Q: a skip and an undated play come before the first qualifying play.
        _record("2023-03-01T10:00:00Z", 10_000, "Quick Skip"),
        _record("2023-05-10T10:00:00Z", 45_000, EARLY_TRACK),
        _record("2023-04-02T10:00:00Z", 1_000, LATER_TRACK),
        _record("2024-02-01T10:00:00Z", 60_000, LATER_TRACK),
        _record("2022-01-01T10:00:00Z", 1_000, LATER_TRACK, "Other Artist"),
        _record(None, 90_000, "Undated Track"),
        # Artist R: two plays in the same month; the period starts after the first.
        _record("2023-05-03T10:00:00Z", 45_000, "Opening Track", SAME_MONTH_ARTIST),
        _record("2023-05-20T10:00:00Z", 60_000, "Follow Up", SAME_MONTH_ARTIST),
        # Artist S: unknown and overlong durations come before the first play.
        _record("2023-01-05T10:00:00Z", None, "Unknown Duration", BOUNDARY_ARTIST),
        _record("2023-01-06T10:00:00Z", 3_600_001, "Overlong", BOUNDARY_ARTIST),
        _record("2023-01-07T10:00:00Z", 29_999, "Just Short", BOUNDARY_ARTIST),
        _record("2023-01-08T10:00:00Z", 30_000, "Exactly Thirty", BOUNDARY_ARTIST),
        # Featured and remix credits create extra artist credits for the same play.
        _record(
            "2023-06-03T10:00:00Z",
            5_000,
            "Duet (feat. Guest Artist)",
            HOST_ARTIST,
        ),
        _record(
            "2023-07-04T10:00:00Z",
            60_000,
            "Duet (feat. Guest Artist)",
            HOST_ARTIST,
        ),
        _record(
            "2023-06-01T10:00:00Z",
            60_000,
            "Night Drive - Phantom Remix",
            REMIX_HOST,
        ),
        # Remix credits resolve only to artists present in the export, so Phantom
        # also has a later record of their own; the earlier remix credit still counts.
        _record("2023-09-01T10:00:00Z", 60_000, "Solo Signal", REMIX_ARTIST),
    ]
    for file in history_dir.glob("*.json"):
        file.unlink()
    (history_dir / "Streaming_History_Audio_2023-2024.json").write_text(
        json.dumps(records), encoding="utf-8"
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


def _profile_text(tab: LookupTab, kind: str, key: str) -> str:
    if kind == "artist":
        content = tab._build_artist_profile(key)
    else:
        content = tab._build_song_profile(key)
    return "\n".join(_text(content))


def _period(data: dict, period: str, **kwargs: str | int) -> LookupTab:
    return LookupTab(data)._get_period_tab(
        period,
        kwargs.get("year"),
        kwargs.get("start_date"),
        kwargs.get("end_date"),
    )


def _lookup(
    client, artist: str, period, year=None, start=None, end=None, kind="artist"
) -> str:
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "lookup-content.children",
            "outputs": {"id": "lookup-content", "property": "children"},
            "inputs": [
                {"id": "lookup-type", "property": "value", "value": kind},
                {"id": "lookup-search", "property": "value", "value": artist},
                {"id": "lookup-compare", "property": "value", "value": None},
                {"id": "genres-period", "property": "value", "value": period},
                {"id": "genres-year", "property": "value", "value": year},
                {"id": "genres-dates", "property": "start_date", "value": start},
                {"id": "genres-dates", "property": "end_date", "value": end},
            ],
            "state": [],
            "changedPropIds": ["genres-period.value"],
        },
    )
    assert response.status_code == 200
    return response.get_data(as_text=True)


def test_all_time_first_play_uses_qualifying_plays_only(observation_data: dict) -> None:
    """The all-time artist profile skips the short record and the undated record."""
    text = _profile_text(LookupTab(observation_data), "artist", ARTIST)

    assert "First Play" in text
    assert "10 May 2023" in text
    assert "Earliest play in imported history" in text
    assert "Earlier play in imported history" not in text
    assert "First Observation\n1 March 2023" in text
    assert "First Play\n10 May 2023" in text
    assert "Undated Track" not in text
    assert "First Listen" not in text


def test_all_time_profile_states_record_semantics(observation_data: dict) -> None:
    """The explanatory note names the 30-second threshold and the exclusions."""
    text = _profile_text(LookupTab(observation_data), "artist", ARTIST)

    assert "A play is an included record of at least 30 seconds." in text
    assert "unknown duration, a duration over one hour, or no valid timestamp" in text
    assert "listening before the export is not included." in text
    assert "For artists, plays where they are credited as a featured or remix" in text
    assert "first ever" not in text.lower()
    assert "first-ever" not in text.lower()


def test_undated_play_is_excluded_from_artist_totals(observation_data: dict) -> None:
    """Undated plays never enter the lookup summary used for first observations."""
    summary = LookupTab(observation_data)._precomputed["artist_summary"]
    row = summary.loc[summary["artistName"] == ARTIST].iloc[0]

    assert int(row["total_plays"]) == 2
    assert row["first_listen"].year == 2023
    assert row["first_listen"].month == 5


def test_same_month_bounded_period_shows_distinct_days(
    observation_data: dict,
) -> None:
    """Plays in the same month show their days so the earlier play is distinguishable."""
    tab = _period(
        observation_data,
        "custom",
        start_date="2023-05-10",
        end_date="2023-05-31",
    )
    text = _profile_text(tab, "artist", SAME_MONTH_ARTIST)

    assert "20 May 2023" in text
    assert (
        "First play in selected period. Earlier play in imported history: 3 May 2023"
        in text
    )
    assert "3 May 2023" in text


def test_same_month_all_time_names_the_earliest_day(observation_data: dict) -> None:
    """The all-time view names the exact earliest day rather than the month."""
    text = _profile_text(LookupTab(observation_data), "artist", SAME_MONTH_ARTIST)

    assert "3 May 2023" in text
    assert "20 May 2023" not in text


def test_bounded_period_reports_earlier_imported_play(observation_data: dict) -> None:
    """A 2024 selection starts in February but reports the May 2023 play overall."""
    tab = _period(observation_data, "year", year=2024)
    text = _profile_text(tab, "artist", ARTIST)

    assert "1 February 2024" in text
    assert (
        "First play in selected period. Earlier play in imported history: 10 May 2023"
        in text
    )
    assert "Earliest play in imported history" not in text


def test_bounded_period_without_earlier_play_stays_plain(
    observation_data: dict,
) -> None:
    """Early Track is the earliest imported play, so no earlier play is claimed."""
    tab = _period(observation_data, "year", year=2023)
    text = _profile_text(tab, "song", f"{ARTIST}|||{EARLY_TRACK}")

    assert "10 May 2023" in text
    assert "First play in selected period" in text
    assert "Earlier play in imported history" not in text
    assert "Earliest play in imported history" not in text


def test_song_profile_scope_for_all_time_and_bounded(observation_data: dict) -> None:
    """Song labels distinguish the all-time view from a bounded view."""
    key = f"{ARTIST}|||{LATER_TRACK}"

    all_time = _profile_text(LookupTab(observation_data), "song", key)
    assert "1 February 2024" in all_time
    assert "Earliest play in imported history" in all_time

    bounded = _profile_text(_period(observation_data, "year", year=2024), "song", key)
    assert "1 February 2024" in bounded
    assert "First play in selected period" in bounded
    assert "Earlier play in imported history" not in bounded


def test_thirty_second_boundary_and_exclusions(observation_data: dict) -> None:
    """Exactly 30 seconds counts; shorter, unknown and overlong records do not."""
    text = _profile_text(LookupTab(observation_data), "artist", BOUNDARY_ARTIST)

    assert "8 January 2023" in text
    assert "5 January 2023" not in text
    assert "6 January 2023" not in text
    assert "First Observation\n7 January 2023" in text
    assert "First Play\n8 January 2023" in text


def test_featured_credit_counts_for_guest_artist(observation_data: dict) -> None:
    """A featured artist's first play is the host record that credits them."""
    text = _profile_text(LookupTab(observation_data), "artist", GUEST_ARTIST)

    assert "4 July 2023" in text
    assert "Earliest play in imported history" in text


def test_remix_credit_counts_for_remix_artist(observation_data: dict) -> None:
    """A remix artist's first play is the record that credits them."""
    text = _profile_text(LookupTab(observation_data), "artist", REMIX_ARTIST)

    assert "1 June 2023" in text
    assert "Earliest play in imported history" in text


def test_period_with_only_skips_has_no_first_play(observation_data: dict) -> None:
    """A period containing only a short record has no qualifying play to label."""
    tab = _period(
        observation_data,
        "custom",
        start_date="2023-03-01",
        end_date="2023-03-31",
    )
    text = _profile_text(tab, "artist", ARTIST)

    assert "No data found for 'Artist Q'." in text
    assert "First Play" not in text


def test_empty_period_shows_no_included_listening(observation_data: dict) -> None:
    """A selection with no included records shows the empty message, not a profile."""
    client = DashboardApp(observation_data).server.test_client()
    body = _lookup(client, ARTIST, "year", year=2021)

    assert "No included listening in this period." in body
    assert "First Play" not in body
    assert "First Observation" not in body


def test_callback_reports_bounded_scope(observation_data: dict) -> None:
    """The rendered callback output carries the bounded First Play wording."""
    client = DashboardApp(observation_data).server.test_client()
    body = _lookup(client, ARTIST, "year", year=2024)

    assert "Earlier play in imported history: 10 May 2023" in body
    assert "First Play" in body


def test_callback_distinguishes_observation_from_qualifying_play(
    observation_data: dict,
) -> None:
    """An earlier included skip is an observation, but not a play."""
    client = DashboardApp(observation_data).server.test_client()
    body = _lookup(client, ARTIST, "year", year=2024)

    assert "First Observation" in body
    assert "First observation in selected period" in body
    assert "Earlier observation in imported history: 1 March 2023" in body
    assert "Earlier play in imported history: 10 May 2023" in body


def test_custom_period_observation_can_precede_its_first_play(
    observation_data: dict,
) -> None:
    client = DashboardApp(observation_data).server.test_client()
    body = _lookup(client, ARTIST, "custom", start="2023-03-01", end="2023-05-31")

    assert "1 March 2023" in body
    assert "10 May 2023" in body
    assert "First observation in selected period" in body
    assert "Earlier observation in imported history" not in body


def test_song_observation_uses_exact_artist_and_song_identity(
    observation_data: dict,
) -> None:
    client = DashboardApp(observation_data).server.test_client()
    body = _lookup(client, f"{ARTIST}|||{LATER_TRACK}", "year", year=2024, kind="song")

    assert "Earlier observation in imported history: 2 April 2023" in body
    assert "1 January 2022" not in body
    assert "Earlier play in imported history" not in body


def test_pipeline_records_do_not_attribute_unknown_durations(
    observation_data: dict,
) -> None:
    assert set(observation_data["unknown_duration_timestamps"].columns) == {"timestamp"}
    assert "Unknown Duration" not in observation_data["records"]["trackName"].tolist()
    assert (
        "Unknown Duration"
        not in observation_data["expanded_records"]["trackName"].tolist()
    )


def test_callback_all_time_explains_observation_scope(observation_data: dict) -> None:
    client = DashboardApp(observation_data).server.test_client()
    body = _lookup(client, BOUNDARY_ARTIST, "all")

    assert "First Observation" in body
    assert "7 January 2023" in body
    assert "8 January 2023" in body
    assert "5 January 2023" not in body
    assert "6 January 2023" not in body
    assert "Earliest observation in included imported history" in body
    assert "earliest dated included record, including skips" in body
    assert "not necessarily a qualifying play" in body
    assert "unknown duration" in body
    assert "first-ever" not in body.lower()


def test_observation_credit_note_is_only_in_artist_profiles(
    observation_data: dict,
) -> None:
    client = DashboardApp(observation_data).server.test_client()
    artist = _lookup(client, ARTIST, "all")
    song = _lookup(client, f"{ARTIST}|||{LATER_TRACK}", "all", kind="song")

    credit_note = "Artist credits include featured and remix artists."
    assert credit_note in artist
    assert credit_note not in song
    assert "earliest dated included record, including skips" in artist
    assert "earliest dated included record, including skips" in song


def test_missing_observation_is_not_formatted_as_a_date(observation_data: dict) -> None:
    data = observation_data.copy()
    data["expanded_records"] = (
        data["expanded_records"]
        .loc[data["expanded_records"]["artistName"] != ARTIST]
        .copy()
    )
    client = DashboardApp(data).server.test_client()
    body = _lookup(client, ARTIST, "all")

    assert "First Observation" in body
    assert "Unavailable" in body
    assert "NaT" not in body


def test_missing_bounded_observation_does_not_claim_an_earlier_date(
    observation_data: dict,
) -> None:
    """Incomplete selected records must not imply a comparison with a missing date."""
    selected = select_period(observation_data, "year", year=2024)
    selected["expanded_records"] = selected["expanded_records"].loc[
        selected["expanded_records"]["artistName"] != ARTIST
    ]
    tab = LookupTab(selected, all_time=LookupTab(observation_data))
    app = Dash(__name__)
    app.layout = html.Div()
    tab.register_callbacks(app)
    body = _lookup(app.server.test_client(), ARTIST, "all")

    assert "First Observation" in body
    assert "Unavailable" in body
    assert "First observation in imported history: 1 March 2023" in body
    assert "Earlier observation in imported history" not in body
    assert "NaT" not in body


def test_observation_includes_featured_credit_on_a_skip(observation_data: dict) -> None:
    client = DashboardApp(observation_data).server.test_client()
    body = _lookup(client, GUEST_ARTIST, "all")

    assert "3 June 2023" in body
    assert "4 July 2023" in body


def test_pipeline_ignores_undated_records_for_observation(
    observation_data: dict,
) -> None:
    data = observation_data.copy()
    for key in ("records", "expanded_records"):
        frame = data[key].copy()
        frame.loc[frame["artistName"] == ARTIST, "timestamp"] = None
        data[key] = frame
    result = calculate_lookup_data(data)

    artist = result["artist_summary"].set_index("artistName").loc[ARTIST]
    song = (
        result["song_summary"]
        .set_index(["artistName", "trackName"])
        .loc[(ARTIST, LATER_TRACK)]
    )
    assert pd.isna(artist["first_observation"])
    assert pd.isna(song["first_observation"])
