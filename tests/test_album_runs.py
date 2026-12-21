"""Synthetic coverage for observed album runs and their profile view."""

import json

import pandas as pd
import pytest
from dash import Dash
from plotly.utils import PlotlyJSONEncoder

from src.dashboard.tabs.album_profile import render_album_profile
from src.dashboard.tabs.albums import AlbumsTab
from src.pipeline.album_runs import calculate_album_runs
from src.pipeline.period import select_period_records


def _record(end, track, album="Shared", artist="Alpha", duration=60_000):
    return {
        "timestamp": end,
        "trackName": track,
        "albumName": album,
        "artistName": artist,
        "msPlayed": duration,
    }


def test_same_title_interruption_and_return_frequency():
    records = pd.DataFrame(
        [
            _record("2024-01-01T10:01:00Z", "A"),
            _record("2024-01-01T10:02:00Z", "B"),
            _record("2024-01-01T10:03:00Z", "C"),
            _record("2024-01-01T10:04:00Z", "X", artist="Beta"),
            _record("2024-01-01T10:05:00Z", "Y", artist="Beta"),
            _record("2024-01-01T10:06:00Z", "Z", artist="Beta"),
            _record("2024-01-01T10:07:00Z", "D"),
            _record("2024-01-01T10:08:00Z", "E"),
            _record("2024-01-01T10:09:00Z", "F"),
        ]
    )
    runs = calculate_album_runs(records.iloc[::-1])
    assert runs["artistName"].tolist() == ["Alpha", "Beta", "Alpha"]
    assert runs["tracks"].tolist() == [
        ["A", "B", "C"],
        ["X", "Y", "Z"],
        ["D", "E", "F"],
    ]
    result = json.dumps(
        render_album_profile({"records": records}, json.dumps(["Shared", "Alpha"])),
        cls=PlotlyJSONEncoder,
    )
    assert "2 observed runs (1 return after the first in this period)" in result
    assert "D, E, F" in result and "A, B, C" in result
    assert "X, Y, Z" not in result
    assert "not necessarily complete or in-order" in result


@pytest.mark.parametrize("gap_seconds,expected", [(1800, 1), (1800.001, 0)])
def test_gap_is_between_estimated_start_and_previous_end(gap_seconds, expected):
    base = pd.Timestamp("2024-01-01T10:00:00Z")
    records = pd.DataFrame(
        [
            _record(base, "A"),
            _record(base + pd.Timedelta(seconds=60), "B"),
            _record(base + pd.Timedelta(seconds=120 + gap_seconds), "C"),
        ]
    )
    assert len(calculate_album_runs(records)) == expected


def test_short_records_are_ignored_and_repeats_are_not_distinct():
    records = pd.DataFrame(
        [
            _record("2024-01-01T10:01:00Z", "A", duration=30_000),
            _record("2024-01-01T10:02:00Z", "skip", album="Other", duration=29_999),
            _record("2024-01-01T10:03:00Z", "A"),
            _record("2024-01-01T10:04:00Z", "B"),
            _record("2024-01-01T10:05:00Z", "C"),
        ]
    )
    assert calculate_album_runs(records)["tracks"].tolist() == [["A", "B", "C"]]
    assert calculate_album_runs(records.iloc[:-1]).empty


@pytest.mark.parametrize(
    "duration,expected", [(29_999, [["A", "B", "C"]]), (30_000, [])]
)
def test_different_album_interrupts_only_at_qualifying_threshold(duration, expected):
    records = pd.DataFrame(
        [
            _record("2024-01-01T10:01:00Z", "A"),
            _record("2024-01-01T10:02:00Z", "X", album="Other", duration=duration),
            _record("2024-01-01T10:03:00Z", "B"),
            _record("2024-01-01T10:04:00Z", "C"),
        ]
    )
    assert calculate_album_runs(records)["tracks"].tolist() == expected


def test_missing_identity_breaks_runs_and_unnamed_tracks_do_not_count():
    records = pd.DataFrame(
        [
            _record("2024-01-01T10:01:00Z", "A"),
            _record("2024-01-01T10:02:00Z", "B"),
            _record("2024-01-01T10:03:00Z", "unknown", album=None),
            _record("2024-01-01T10:04:00Z", "C"),
            _record("2024-01-01T10:05:00Z", None),
            _record("2024-01-01T10:06:00Z", " "),
            _record("2024-01-01T10:07:00Z", "D"),
        ]
    )
    assert calculate_album_runs(records).empty
    records.loc[len(records)] = _record("2024-01-01T10:08:00Z", "E")
    assert calculate_album_runs(records)["tracks"].tolist() == [["C", "D", "E"]]


def test_invalid_records_are_excluded_and_missing_columns_are_safe():
    records = pd.DataFrame(
        [
            _record("2024-01-01T10:01:00Z", "A"),
            _record("invalid", "X", album="Other"),
            _record(None, "Y", album="Other"),
            _record("2024-01-01T10:02:00Z", "Z", album="Other", duration=None),
            _record("2024-01-01T10:02:00Z", "Z", album="Other", duration=True),
            _record("2024-01-01T10:02:00Z", "Z", album="Other", duration=3_600_001),
            _record("1970-01-01T00:00:01Z", "Z", album="Other"),
            _record("2024-01-01T10:03:00Z", "B"),
            _record("2024-01-01T10:04:00Z", "C"),
        ]
    )
    assert calculate_album_runs(records)["tracks"].tolist() == [["A", "B", "C"]]
    assert calculate_album_runs(pd.DataFrame()).empty
    assert calculate_album_runs(records.drop(columns="timestamp")).empty


def test_ties_use_input_order_and_overlaps_remain_eligible():
    records = pd.DataFrame(
        [
            _record("2024-01-01T10:00:00Z", "A"),
            _record("2024-01-01T10:00:00Z", "B"),
            _record("2024-01-01T10:00:00Z", "C"),
            _record("2024-01-01T10:00:00Z", "X", album="Other"),
        ]
    )
    assert calculate_album_runs(records)["tracks"].tolist() == [["A", "B", "C"]]
    assert calculate_album_runs(records.iloc[[0, 3, 1, 2]]).empty


def test_period_rebuilds_runs_at_utc_end_date_boundaries():
    records = pd.DataFrame(
        [
            _record("2023-12-31T23:59:00Z", "A"),
            _record("2024-01-01T00:00:00Z", "B"),
            _record("2024-01-01T00:01:00Z", "C"),
        ]
    )
    assert len(calculate_album_runs(records)) == 1
    selected = select_period_records(records, "year", year=2024)
    assert calculate_album_runs(selected).empty
    result = json.dumps(
        render_album_profile({"records": selected}, json.dumps(["Shared", "Alpha"])),
        cls=PlotlyJSONEncoder,
    )
    assert "0 observed runs" in result
    assert "truncated at its edges" in result
    assert "No observed album runs in this period" in result


def test_album_profile_callback_includes_runs():
    records = pd.DataFrame(
        [
            _record("2024-01-01T10:01:00Z", "A"),
            _record("2024-01-01T10:02:00Z", "B"),
            _record("2024-01-01T10:03:00Z", "C"),
        ]
    )
    data = {"records": records, "valid_plays": records}
    tab = AlbumsTab(data)
    app = Dash(__name__)
    app.layout = tab.get_layout()
    tab.register_callbacks(app)
    response = app.server.test_client().post(
        "/_dash-update-component",
        json={
            "output": "album-profile-data.data",
            "outputs": {"id": "album-profile-data", "property": "data"},
            "inputs": [
                {
                    "id": "album-search",
                    "property": "value",
                    "value": json.dumps(["Shared", "Alpha"]),
                },
                {"id": "genres-period", "property": "value", "value": "all"},
                {"id": "genres-year", "property": "value", "value": None},
                {"id": "genres-dates", "property": "start_date", "value": None},
                {"id": "genres-dates", "property": "end_date", "value": None},
                {"id": "albums-render-request", "property": "data", "value": "test"},
            ],
            "state": [],
            "changedPropIds": ["album-search.value"],
        },
    )
    assert response.status_code == 200
    result = json.dumps(response.get_json())
    assert "1 observed run" in result
    assert "A, B, C" in result
