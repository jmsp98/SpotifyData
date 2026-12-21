"""Synthetic tests for the independent year-on-year comparison panel."""

import json

import pandas as pd
import pytest
from dash import Dash, html
from dash.development.base_component import Component

from src.dashboard.tabs.music_in_full import YourMusicInFullTab
from src.dashboard.year_comparison import YearComparison
from src.pipeline.preprocessor import DataPreprocessor
from src.pipeline.runner import RunPipeline


def _record(date: str, artist: str, track: str | None, duration: int = 30000) -> dict:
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
    assert (
        "Observed rank movement: Unchanged (#1 to #1) "
        "(observed imported-history ranks; coverage not verified)."
    ) in text
    assert "Selected: 2024 (within observed span)" in text
    assert "matching the boundary dates does not prove complete coverage" in text
    assert "Observed imported-history rank" in text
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
    assert (
        "Observed rank movement: Unavailable (a rank is missing in at least one year) "
        "(observed imported-history ranks; coverage not verified)."
    ) in text
    assert "not necessarily a first observation" in text
    assert "Entered the selected year's observed ranking" in text
    assert "all artist credits on qualifying plays" in text


def test_first_observation_includes_skips(comparison: YearComparison) -> None:
    text = _text(comparison.render(2024, "song", json.dumps(["A", "New"])))
    assert "First observation in imported history (UTC): 1 February 2023" in text
    assert "Not ranked in imported history" in text
    assert "includes skips" in text
    assert "Unknown-duration records are excluded from first observations" in text
    assert "song observations can include them" not in text


def test_unknown_duration_does_not_establish_song_observation_or_span() -> None:
    raw = pd.DataFrame(
        [
            {
                "ts": timestamp,
                "ms_played": duration,
                "conn_country": "GB",
                "master_metadata_album_artist_name": "A",
                "master_metadata_track_name": "Song",
                "master_metadata_album_album_name": "Album",
            }
            for timestamp, duration in [
                ("2023-01-01T00:00:00Z", None),
                ("2023-02-01T00:00:00Z", 1000),
                ("2024-12-31T23:59:59Z", 30000),
            ]
        ]
    )
    preprocessor = DataPreprocessor().process(raw)
    pipeline = RunPipeline()
    pipeline._all_plays = preprocessor.all_plays
    pipeline._valid_plays = preprocessor.valid_plays
    pipeline._overlong_records = preprocessor.overlong_records
    pipeline._enrichment_columns = []
    pipeline.aggregate()

    text = _text(
        YearComparison(pipeline.get_all_data()).render(2024, "song", '["A", "Song"]')
    )
    assert "First observation in imported history (UTC): 1 February 2023" in text
    assert "Previous: 2023 (partial observed span)" in text
    assert "Selected: 2024 (within observed span)" in text
    assert "dated included record with a known duration" in text


def test_utc_boundary_and_partial_history(comparison: YearComparison) -> None:
    assert comparison._year_stats("song", ("A", "Shared"), 2022)["plays"] == 1
    text = _text(comparison.render(2022, "song", json.dumps(["A", "Shared"])))
    assert "partial observed span" in text
    assert "Observed rank movement: Unavailable" in text
    assert "matching the boundary dates does not prove complete coverage" in text


def test_empty_year_and_absent_selected_ranking(comparison: YearComparison) -> None:
    text = _text(comparison.render(2025, "song", json.dumps(["A", "Shared"])))
    assert "Unavailable (no plays)" in text
    assert "Observed rank movement: Unavailable" in text
    text = _text(comparison.render(2024, "song", json.dumps(["Boundary", "Start"])))
    # This identity has no qualifying plays and cannot be selected.
    assert "Comparison unavailable" in text


def test_missing_selected_rank_with_complete_observed_span(
    comparison: YearComparison,
) -> None:
    text = _text(comparison.render(2023, "song", json.dumps(["A", "New"])))
    assert "Observed rank movement: Unavailable" in text
    assert "Not ranked in imported history" in text


def test_empty_year_inside_observed_span_has_no_movement() -> None:
    records = pd.DataFrame(
        [
            _record("2022-01-01T00:00:00Z", "A", "Shared"),
            _record("2024-12-31T23:59:59Z", "A", "Shared"),
        ]
    )
    panel = YearComparison(
        dict(
            records=records,
            valid_plays=records,
            expanded_records=records,
            expanded_valid_plays=records,
        )
    )
    text = _text(panel.render(2024, "song", json.dumps(["A", "Shared"])))
    assert "Previous: 2023 (within observed span)" in text
    assert "Unavailable (no plays)" in text
    assert "zero denominator makes share unavailable" in text
    assert "Entered the selected year's observed ranking" not in text


def test_song_denominator_includes_empty_but_not_missing_identity() -> None:
    records = pd.DataFrame(
        [
            _record("2024-01-01T00:00:00Z", "A", "Song"),
            _record("2024-01-01T00:00:00Z", "A", ""),
            _record("2024-01-01T00:00:00Z", "A", None),
        ]
    )
    panel = YearComparison(
        dict(
            records=records,
            valid_plays=records,
            expanded_records=records,
            expanded_valid_plays=records,
        )
    )
    text = _text(panel.render(2024, "song", json.dumps(["A", "Song"])))
    assert "50.0%" in text
    assert "non-missing identity" in text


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
    assert "Observed rank movement: Up 1 rank place (#2 to #1)" in text
    assert "Movement compares observed ranks, not verified complete years" in text
    assert "Observed rank movement: Down 1 rank place (#1 to #2)" in _text(
        panel.render(2023, "song", json.dumps(["B", "Other"]))
    )


def test_tied_ranks_move_across_gaps_with_partial_periods() -> None:
    records = pd.DataFrame(
        [
            *[_record("2023-06-01T00:00:00Z", "A", "Song") for _ in range(3)],
            *[_record("2023-06-01T00:00:00Z", "B", "Song") for _ in range(3)],
            _record("2023-06-01T00:00:00Z", "C", "Song"),
            _record("2024-06-01T00:00:00Z", "A", "Song"),
            *[_record("2024-06-01T00:00:00Z", "B", "Song") for _ in range(2)],
            *[_record("2024-06-01T00:00:00Z", "C", "Song") for _ in range(2)],
        ]
    )
    panel = YearComparison(
        dict(
            records=records,
            valid_plays=records,
            expanded_records=records,
            expanded_valid_plays=records,
        )
    )
    text = _text(panel.render(2024, "song", json.dumps(["A", "Song"])))
    assert "Selected: 2024 (partial observed span)" in text
    assert "Previous: 2023 (partial observed span)" in text
    assert (
        "Observed rank movement: Down 2 rank places (#1 to #3) "
        "(observed imported-history ranks; coverage not verified)."
    ) in text
    assert (
        "matching the boundary dates does not prove complete coverage or rule out gaps"
        in text
    )


def test_entrance_and_first_observation_are_distinct(
    comparison: YearComparison,
) -> None:
    entrance = _text(comparison.render(2024, "song", json.dumps(["A", "New"])))
    assert "Entered the selected year's observed ranking" in entrance
    assert "First observation in imported history (UTC): 1 February 2023" in entrance
    first = _text(comparison.render(2024, "artist", json.dumps(["Guest"])))
    assert "Entered the selected year's observed ranking" in first
    assert "First observation in imported history (UTC): 1 January 2024" in first
    assert "not necessarily a first-ever listen" in first


def test_search_limits_results_and_preserves_selection() -> None:
    records = pd.DataFrame(
        [
            *[
                _record("2024-01-01T00:00:00Z", f"Artist {i:03d}", "Track")
                for i in range(150)
            ],
            _record("2024-01-01T00:00:00Z", "Stra\u00dfe", "Track"),
        ]
    )
    panel = YearComparison(
        dict(
            records=records,
            valid_plays=records,
            expanded_records=records,
            expanded_valid_plays=records,
        )
    )
    selected = json.dumps(["Artist 149"])
    assert len(panel.options("artist")) == 50
    assert [option["label"] for option in panel.options("artist", "ARTIST 14")] == [
        f"Artist {i:03d}" for i in range(140, 150)
    ]
    options = panel.options("artist", "Artist 00", selected)
    assert len(options) == 11
    assert options[-1]["value"] == selected
    assert len(panel.options("artist", None, selected)) == 51
    assert [option["label"] for option in panel.options("artist", "STRASSE")] == [
        "Stra\u00dfe"
    ]
    assert panel.options("invalid") == []


def test_search_callback_returns_later_match(comparison: YearComparison) -> None:
    app = Dash(__name__)
    app.layout = html.Div([comparison.get_layout()])
    comparison.register_callbacks(app)
    response = app.server.test_client().post(
        "/_dash-update-component",
        json={
            "output": "year-comparison-item.options",
            "outputs": {"id": "year-comparison-item", "property": "options"},
            "inputs": [
                {"id": "year-comparison-kind", "property": "value", "value": "song"},
                {
                    "id": "year-comparison-item",
                    "property": "search_value",
                    "value": "new",
                },
                {
                    "id": "year-comparison-item",
                    "property": "value",
                    "value": json.dumps(["A", "Shared"]),
                },
            ],
            "state": [],
            "changedPropIds": ["year-comparison-item.search_value"],
        },
    )
    assert response.status_code == 200
    options = response.get_json()["response"]["year-comparison-item"]["options"]
    assert [option["label"] for option in options] == ["New - A", "Shared - A"]


def test_preparation_is_deferred_until_comparison_is_used() -> None:
    records = pd.DataFrame([_record("2024-01-01T00:00:00Z", "A", "Song")])

    class TrackedData(dict):
        reads = 0

        def __getitem__(self, key):
            self.reads += 1
            return super().__getitem__(key)

    data = TrackedData(
        records=records,
        valid_plays=records,
        expanded_records=records,
        expanded_valid_plays=records,
    )
    panel = YearComparison(data)
    app = Dash(__name__)
    app.layout = html.Div([panel.get_layout()])
    panel.register_callbacks(app)
    assert _text(panel.render(2024, "artist", None)).startswith("Select an artist")
    assert data.reads == 0

    assert panel.options("artist") == [{"label": "A", "value": json.dumps(["A"])}]
    reads = data.reads
    assert reads > 0
    assert "100.0%" in _text(panel.render(2024, "artist", json.dumps(["A"])))
    assert data.reads == reads


def test_invalid_year_is_unavailable(comparison: YearComparison) -> None:
    for year in (0, 1, 10000, True, "2024"):
        assert "Comparison unavailable" in _text(
            comparison.render(year, "song", json.dumps(["A", "Shared"]))
        )


def test_missing_first_observation_and_invalid_selection(
    comparison: YearComparison,
) -> None:
    comparison._prepared._first["song"] = comparison._prepared._first["song"].iloc[0:0]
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
