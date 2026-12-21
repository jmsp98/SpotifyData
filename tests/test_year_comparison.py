"""Synthetic tests for the independent year-on-year comparison panel."""

import json

import pandas as pd
import pytest
from dash import Dash, html
from dash.development.base_component import Component

from src.dashboard.tabs.music_in_full import YourMusicInFullTab
from src.dashboard.year_comparison import YearComparison


def _record(date: str, artist: str, track: str, duration: int = 30000) -> dict:
    return {
        "timestamp": date,
        "artistName": artist,
        "trackName": track,
        "msPlayed": duration,
    }


@pytest.fixture
def comparison() -> YearComparison:
    records = pd.DataFrame(
        [
            _record("2022-01-01T00:00:00Z", "Boundary", "Start", 1),
            _record("2022-12-31T23:59:59Z", "A", "Shared"),
            _record("2023-01-01T00:00:00Z", "A", "Shared"),
            _record("2023-01-02T00:00:00Z", "B", "Shared"),
            _record("2023-02-01T00:00:00Z", "A", "New", 1),
            _record("2024-01-01T00:00:00Z", "A", "Shared"),
            _record("2024-01-02T00:00:00Z", "A", "Shared"),
            _record("2024-01-03T00:00:00Z", "B", "Shared"),
            _record("2024-01-04T00:00:00Z", "B", "Shared"),
            _record("2024-01-05T00:00:00Z", "A", "New"),
            _record("2024-12-31T23:59:59Z", "Boundary", "End", 1),
        ]
    )
    expanded = pd.concat(
        [records, pd.DataFrame([_record("2024-01-01T00:00:00Z", "Guest", "Shared")])],
        ignore_index=True,
    )
    return YearComparison(
        {
            "records": records,
            "valid_plays": records.loc[records.msPlayed >= 30000],
            "expanded_records": expanded,
            "expanded_valid_plays": expanded.loc[expanded.msPlayed >= 30000],
        }
    )


def _text(component: object) -> str:
    if isinstance(component, str):
        return component
    if isinstance(component, Component):
        return _text(getattr(component, "children", None))
    if isinstance(component, (list, tuple)):
        return "\n".join(_text(child) for child in component)
    return ""


def test_song_denominator_identity_ties_and_movement(
    comparison: YearComparison,
) -> None:
    previous = comparison._year_stats("song", ("A", "Shared"), 2023)
    current = comparison._year_stats("song", ("A", "Shared"), 2024)
    assert previous == {"plays": 1, "total": 2, "share": 0.5, "rank": 1}
    assert current == {"plays": 2, "total": 5, "share": 0.4, "rank": 1}
    assert comparison._year_stats("song", ("A", "New"), 2024)["rank"] == 3
    text = _text(comparison.render(2024, "song", json.dumps(["A", "Shared"])))
    assert "50.0%" in text and "40.0%" in text
    assert "Rank movement: Unavailable" in text
    assert "Imported-history rank" in text
    assert "all qualifying song plays" in text
    assert "ties share a rank and leave gaps" in text


def test_artist_credit_denominator_and_new_ranking(comparison: YearComparison) -> None:
    assert comparison._year_stats("artist", ("Guest",), 2024) == {
        "plays": 1,
        "total": 6,
        "share": 1 / 6,
        "rank": 3,
    }
    text = _text(comparison.render(2024, "artist", json.dumps(["Guest"])))
    assert "Rank movement: Unavailable" in text
    assert "not necessarily a first observation" in text
    assert "Present in the selected year's imported-history ranking" in text
    assert "all artist credits on qualifying plays" in text


def test_first_observation_includes_skips(comparison: YearComparison) -> None:
    text = _text(comparison.render(2024, "song", json.dumps(["A", "New"])))
    assert "First observation in imported history (UTC): 1 February 2023" in text
    assert "Not ranked in imported history" in text
    assert "includes skips" in text


def test_utc_boundary_and_partial_history(comparison: YearComparison) -> None:
    assert comparison._year_stats("song", ("A", "Shared"), 2022)["plays"] == 1
    text = _text(comparison.render(2022, "song", json.dumps(["A", "Shared"])))
    assert "partial observed span" in text
    assert "Rank movement: Unavailable" in text
    assert "observed span does not prove complete coverage" in text


def test_empty_year_and_absent_selected_ranking(comparison: YearComparison) -> None:
    text = _text(comparison.render(2025, "song", json.dumps(["A", "Shared"])))
    assert "Unavailable (no plays)" in text
    assert "Rank movement: Unavailable" in text
    text = _text(comparison.render(2024, "song", json.dumps(["Boundary", "Start"])))
    # This identity has no qualifying plays and cannot be selected.
    assert "Comparison unavailable" in text


def test_missing_selected_rank_with_complete_observed_span(
    comparison: YearComparison,
) -> None:
    text = _text(comparison.render(2023, "song", json.dumps(["A", "New"])))
    assert "Rank movement: Unavailable" in text
    assert "Not ranked in imported history" in text


def test_empty_year_inside_observed_span_has_no_movement(
    comparison: YearComparison,
) -> None:
    comparison._counts["song"] = comparison._counts["song"].loc[
        comparison._counts["song"].index.get_level_values(0) != 2023
    ]
    text = _text(comparison.render(2024, "song", json.dumps(["A", "Shared"])))
    assert "Previous: 2023 (within observed span)" in text
    assert "Unavailable (no plays)" in text
    assert "does not verify complete coverage" in text
    assert "Present in the selected year's imported-history ranking" not in text


def test_movement_and_utc_offset_boundary() -> None:
    records = pd.DataFrame(
        [
            _record("2022-01-01T00:00:00Z", "B", "Other"),
            _record("2022-05-01T00:00:00Z", "B", "Other"),
            _record("2023-01-01T00:30:00+01:00", "A", "Song"),
            _record("2023-01-01T00:00:00Z", "A", "Song"),
            _record("2023-01-02T00:00:00Z", "A", "Song"),
            _record("2023-01-03T00:00:00Z", "B", "Other"),
            _record("2023-12-31T23:59:59Z", "B", "Other", 1),
        ]
    )
    plays = records.loc[records.msPlayed >= 30000]
    panel = YearComparison(
        {
            "records": records,
            "valid_plays": plays,
            "expanded_records": records,
            "expanded_valid_plays": plays,
        }
    )
    assert panel._year_stats("song", ("A", "Song"), 2022)["plays"] == 1
    assert panel._year_stats("song", ("A", "Song"), 2023)["plays"] == 2
    text = _text(panel.render(2023, "song", json.dumps(["A", "Song"])))
    assert "First observation in imported history (UTC): 31 December 2022" in text
    assert "Rank movement: Unavailable" in text
    assert "does not verify complete coverage" in text
    assert "Up 1 rank place" not in text
    assert "Down 1 rank place" not in _text(
        panel.render(2023, "song", json.dumps(["B", "Other"]))
    )


def test_missing_first_observation_and_invalid_selection(
    comparison: YearComparison,
) -> None:
    comparison._first["song"] = comparison._first["song"].iloc[0:0]
    text = _text(comparison.render(2024, "song", json.dumps(["A", "New"])))
    assert "First observation in imported history (UTC): Unavailable" in text
    assert "Comparison unavailable" in _text(comparison.render(2024, "song", "bad"))


def test_registered_callback_uses_year_control(comparison: YearComparison) -> None:
    app = Dash(__name__)
    app.layout = html.Div([comparison.get_layout()])
    comparison.register_callbacks(app)
    response = app.server.test_client().post(
        "/_dash-update-component",
        json={
            "output": "year-comparison-result.children",
            "outputs": {"id": "year-comparison-result", "property": "children"},
            "inputs": [
                {"id": "music-in-full-year", "property": "value", "value": 2024},
                {"id": "year-comparison-kind", "property": "value", "value": "song"},
                {
                    "id": "year-comparison-item",
                    "property": "value",
                    "value": json.dumps(["A", "Shared"]),
                },
            ],
            "state": [],
            "changedPropIds": ["music-in-full-year.value"],
        },
    )
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "Selected: 2024" in body
    assert "Previous: 2023" in body
    assert "40.0%" in body


def test_year_view_contains_panel_and_preserves_compare_control(
    pipeline_data: dict,
) -> None:
    tab = YourMusicInFullTab(pipeline_data)
    layout = tab.get_layout()
    assert "year-comparison-result" in str(layout)
    assert "music-in-full-compare" in str(layout)


def test_pipeline_credit_and_utc_boundary_semantics(pipeline_data: dict) -> None:
    panel = YearComparison(pipeline_data)
    artist = panel._year_stats("artist", ("Guest",), 2023)
    song = panel._year_stats("song", ("Artist A", "Duet (feat. Guest)"), 2023)
    assert artist["plays"] == 1
    assert artist["total"] == 2
    assert artist["share"] == 0.5
    assert song["plays"] == 1
    assert song["total"] == 1
    assert song["share"] == 1
