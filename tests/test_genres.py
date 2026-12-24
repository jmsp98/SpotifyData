"""Synthetic checks for classification rankings and coverage."""

import json
from datetime import datetime, timezone

import pandas as pd
import pytest
from dash import Dash, html
from plotly.utils import PlotlyJSONEncoder

from src.dashboard.app import DashboardApp
from src.dashboard.cache import compute_raw_data_hash, load_cache, save_cache
from src.dashboard.tabs.genres import GenresTab
from src.pipeline.runner import RunPipeline


@pytest.fixture
def classified_data(history_dir) -> dict:
    """Use album metadata with overlapping labels and an ambiguous match."""

    def enrich(albums: pd.DataFrame) -> pd.DataFrame:
        metadata = pd.DataFrame(
            [
                (
                    "Shared",
                    "Artist A",
                    ["Rock", "Electronic"],
                    ["Indie", "Dance"],
                    True,
                ),
                ("Shared", "Artist B", ["Rock"], [], False),
            ],
            columns=["albumName", "artistName", "genres", "styles", "ambiguous"],
        )
        return albums.merge(metadata, on=["albumName", "artistName"], how="left")

    pipeline = RunPipeline(album_enricher=enrich)
    pipeline.run()
    return pipeline.get_all_data()


def _json(component) -> str:
    return json.dumps(component, cls=PlotlyJSONEncoder)


def _update(
    data: dict,
    labels: str,
    measure: str,
    period: str = "all",
    year: int | None = None,
    start: str | None = None,
    end: str | None = None,
) -> str:
    response = (
        DashboardApp(data)
        .server.test_client()
        .post(
            "/_dash-update-component",
            json={
                "output": "genres-results.children",
                "outputs": {"id": "genres-results", "property": "children"},
                "inputs": [
                    {"id": "genres-labels", "property": "value", "value": labels},
                    {"id": "genres-measure", "property": "value", "value": measure},
                    {"id": "genres-period", "property": "value", "value": period},
                    {"id": "genres-year", "property": "value", "value": year},
                    {"id": "genres-dates", "property": "start_date", "value": start},
                    {"id": "genres-dates", "property": "end_date", "value": end},
                ],
                "changedPropIds": ["genres-labels.value", "genres-measure.value"],
                "state": [],
            },
        )
    )
    assert response.status_code == 200
    return response.get_data(as_text=True)


def _rows(result: str) -> list[list[str]]:
    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "Tr":
                cells = node["props"].get("children", [])
                if cells and all(cell.get("type") == "Td" for cell in cells):
                    yield [cell["props"]["children"] for cell in cells]
            for value in node.values():
                yield from walk(value)
        elif isinstance(node, list):
            for value in node:
                yield from walk(value)

    return list(walk(json.loads(result)))


def test_styles_show_full_overlap_skip_time_and_coverage(classified_data: dict) -> None:
    layout = _json(GenresTab(classified_data).get_layout())
    assert '"value": "styles"' in layout
    assert "Indie" in layout and "Dance" in layout
    assert "25.0%" in layout
    assert "Unclassified" in layout
    assert "Ambiguous" in layout
    assert "Discogs" in layout


def test_genres_and_plays_count_overlap_without_skips(classified_data: dict) -> None:
    result = _update(classified_data, "genres", "plays")
    assert "66.7%" in result
    assert _rows(result) == [
        ["1", "Rock", "2", "Yes"],
        ["2", "Electronic", "1", "Yes"],
        ["-", "Unclassified", "1", "No"],
    ]


def test_missing_styles_and_skip_time_use_all_listening(classified_data: dict) -> None:
    styles = _update(classified_data, "styles", "time")
    assert "25.0%" in styles
    assert _rows(styles) == [
        ["1", "Dance", "0 min 59.999 sec", "Yes"],
        ["2", "Indie", "0 min 59.999 sec", "Yes"],
        ["-", "Unclassified", "3 min 0 sec", "No"],
    ]
    genres = _update(classified_data, "genres", "time")
    assert "50.0%" in genres
    assert "1 min 59.999 sec" in genres


def test_no_labels_and_no_plays_are_explicit(pipeline_data: dict) -> None:
    result = _update(pipeline_data, "styles", "time")
    assert "0.0%" in result and "Unclassified" in result
    data = {
        **pipeline_data,
        "records": pipeline_data["records"].query("msPlayed < 30000"),
    }
    result = _update(data, "styles", "plays")
    assert "Coverage: Not available (no included plays)" in result
    assert "Unclassified" in result

    data["records"] = data["records"].assign(msPlayed=0)
    result = _update(data, "styles", "time")
    assert "Coverage: Not available (no included listening time)" in result
    assert "of included listening time" not in result


@pytest.mark.parametrize(
    ("milliseconds", "expected"),
    [(59999.4, "0 min 59.999 sec"), (59999.6, "1 min 0 sec")],
)
def test_time_format_rounds_before_splitting_minutes(
    classified_data: dict, milliseconds: float, expected: str
) -> None:
    records = classified_data["records"].iloc[:1].copy()
    records["msPlayed"] = milliseconds
    result = _update({**classified_data, "records": records}, "styles", "time")
    assert expected in result
    assert "60 sec" not in result


def test_coverage_excludes_overlong_records(history_dir) -> None:
    history = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(history.read_text(encoding="utf-8"))
    records.append({**records[0], "ms_played": 3600001})
    history.write_text(json.dumps(records), encoding="utf-8")

    def enrich(albums: pd.DataFrame) -> pd.DataFrame:
        albums = albums.copy()
        albums["styles"] = [
            ["Indie"] if name == "Shared" else [] for name in albums["albumName"]
        ]
        return albums

    pipeline = RunPipeline(album_enricher=enrich)
    pipeline.run()
    result = _update(pipeline.get_all_data(), "styles", "time")
    assert "Coverage: 50.0% of included listening time" in result
    assert "Coverage excludes records longer than one hour." in result


def test_filtered_records_limit_numerator_and_denominator(
    classified_data: dict,
) -> None:
    data = {
        **classified_data,
        "records": classified_data["records"].query("year == 2024"),
    }
    result = _update(data, "styles", "time")
    assert "0.0%" in result
    assert "3 min 0 sec" in result
    earlier = {
        **classified_data,
        "records": classified_data["records"].query("year == 2023"),
    }
    assert "100.0%" in _update(earlier, "styles", "time")


def test_missing_and_stale_lookup_warnings_are_visible(classified_data: dict) -> None:
    data = {
        **classified_data,
        "discogs_warning": "Discogs classifications may be incomplete",
    }
    assert "incomplete" in _json(GenresTab(data).get_layout())
    records = classified_data["records"].copy()
    records["styles"] = None
    records["ambiguous"] = pd.NA
    result = _update({**data, "records": records}, "styles", "time")
    assert "0.0%" in result and "Unclassified" in result


def test_genres_navigation_is_visible(classified_data: dict) -> None:
    response = DashboardApp(classified_data).server.test_client().get("/_dash-layout")
    assert response.status_code == 200
    assert b"nav-genres" in response.data and b"landing-tile-genres" in response.data


@pytest.mark.parametrize("records", [pd.DataFrame(), pd.DataFrame({"year": []})])
def test_genres_layout_with_empty_records_has_no_year_options(
    records: pd.DataFrame,
) -> None:
    layout = GenresTab({"records": records}).get_period_layout()
    year_control = next(
        child
        for child in layout.children
        if getattr(child, "id", None) == "genres-year-control"
    )
    assert year_control.children.options == []
    assert year_control.children.value is None
    assert "Genres, Lookup, Sessions, Skips and Platform and shuffle" in _json(layout)


def test_genres_layout_with_no_year_column_or_values(classified_data: dict) -> None:
    records = classified_data["records"].copy()
    for without_years in (records.drop(columns="year"), records.assign(year=None)):
        layout = GenresTab({"records": without_years}).get_period_layout()
        year_control = next(
            child
            for child in layout.children
            if getattr(child, "id", None) == "genres-year-control"
        )
        assert year_control.children.options == []
        assert year_control.children.value is None


@pytest.mark.parametrize(
    ("period", "year", "start", "end", "expected"),
    [
        ("all", None, None, None, "No included listening"),
        ("rolling", None, None, None, "No included listening"),
        ("year", 2024, None, None, "No included listening"),
        ("custom", None, "2024-01-01", "2024-12-31", "No included listening"),
        ("year", None, None, None, "Choose a valid date range"),
        ("custom", None, None, None, "Choose a valid date range"),
    ],
)
def test_genres_date_callback_with_empty_records(
    period: str,
    year: int | None,
    start: str | None,
    end: str | None,
    expected: str,
) -> None:
    app = Dash(__name__)
    GenresTab({"records": pd.DataFrame()}).register_callbacks(app)
    app.layout = html.Div()
    response = app.server.test_client().post(
        "/_dash-update-component",
        json={
            "output": "genres-results.children",
            "outputs": {"id": "genres-results", "property": "children"},
            "inputs": [
                {"id": "genres-labels", "property": "value", "value": "styles"},
                {"id": "genres-measure", "property": "value", "value": "time"},
                {"id": "genres-period", "property": "value", "value": period},
                {"id": "genres-year", "property": "value", "value": year},
                {"id": "genres-dates", "property": "start_date", "value": start},
                {"id": "genres-dates", "property": "end_date", "value": end},
            ],
            "changedPropIds": ["genres-period.value"],
            "state": [],
        },
    )
    assert response.status_code == 200
    assert expected in response.get_data(as_text=True)


def test_genres_date_selection_uses_inclusive_utc_dates(classified_data: dict) -> None:
    def select(start: str, end: str) -> str:
        return _update(
            classified_data, "styles", "time", "custom", start=start, end=end
        )

    earlier = select("2023-12-31", "2023-12-31")
    assert "100.0%" in earlier
    assert "0 min 59.999 sec" in earlier
    later = select("2024-01-01", "2024-01-01")
    assert "0.0%" in later
    assert "1 min 0 sec" in later
    assert "No included listening" in select("2022-01-01", "2022-01-01")
    assert "Choose a valid date range" in select("2024-01-02", "2024-01-01")


def test_genres_date_selection_without_timestamps(classified_data: dict) -> None:
    records = classified_data["records"].drop(columns="timestamp")
    app = Dash(__name__)
    GenresTab({"records": records}).register_callbacks(app)
    app.layout = html.Div()
    response = app.server.test_client().post(
        "/_dash-update-component",
        json={
            "output": "genres-results.children",
            "outputs": {"id": "genres-results", "property": "children"},
            "inputs": [
                {"id": "genres-labels", "property": "value", "value": "styles"},
                {"id": "genres-measure", "property": "value", "value": "time"},
                {"id": "genres-period", "property": "value", "value": "year"},
                {"id": "genres-year", "property": "value", "value": 2024},
                {"id": "genres-dates", "property": "start_date", "value": None},
                {"id": "genres-dates", "property": "end_date", "value": None},
            ],
            "changedPropIds": ["genres-period.value"],
            "state": [],
        },
    )
    assert response.status_code == 200
    result = response.get_data(as_text=True)
    assert "Dates are unavailable for this listening history." in result
    assert "Choose a valid date range" not in result


def test_genres_year_and_cache_round_trip(
    classified_data: dict, history_dir, tmp_path
) -> None:
    cache_dir = tmp_path / "genre-cache"
    save_cache(
        classified_data,
        history_dir,
        cache_dir,
        source_hash=compute_raw_data_hash(history_dir),
    )
    cached = load_cache(cache_dir)
    result = _update(cached, "genres", "plays", "year", 2024)
    assert _rows(result) == [
        ["1", "Rock", "1", "No"],
        ["-", "Unclassified", "1", "No"],
    ]
    assert "50.0%" in result
    assert "No included listening" in _update(cached, "styles", "time", "year", 2022)
    layout = _json(GenresTab(cached).get_period_layout())
    assert "Genres, Lookup, Sessions, Skips and Platform and shuffle only" in layout
    assert "years may be incomplete" in layout
    assert '"value": "all"' in layout


def test_rolling_period_uses_utc_calendar_and_excludes_future(
    classified_data: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2025, 1, 1, 12, tzinfo=timezone.utc)

    monkeypatch.setattr("src.pipeline.period.datetime", FixedClock)
    result = _update(classified_data, "genres", "plays", "rolling")
    assert _rows(result) == [["-", "Unclassified", "1", "No"]]
    assert "0.0%" in result

    records = pd.concat([classified_data["records"].iloc[[0]]] * 4, ignore_index=True)
    records["timestamp"] = pd.to_datetime(
        [
            "2024-01-01 23:59:59",
            "2024-01-02 00:00:00",
            "2025-01-01 23:59:59",
            "2025-01-02 00:00:00",
        ]
    )
    result = _update(
        {**classified_data, "records": records}, "styles", "plays", "rolling"
    )
    assert _rows(result) == [
        ["1", "Dance", "2", "Yes"],
        ["2", "Indie", "2", "Yes"],
        ["-", "Unclassified", "0", "No"],
    ]


@pytest.mark.parametrize(
    ("today", "timestamps"),
    [
        (
            (2024, 2, 29),
            [
                "2023-02-28 23:59:59",
                "2023-03-01 00:00:00",
                "2024-02-29 23:59:59",
                "2024-03-01 00:00:00",
            ],
        ),
        (
            (2025, 2, 28),
            [
                "2024-02-28 23:59:59",
                "2024-02-29 00:00:00",
                "2025-02-28 23:59:59",
                "2025-03-01 00:00:00",
            ],
        ),
    ],
)
def test_rolling_period_includes_leap_day_boundaries(
    classified_data: dict,
    monkeypatch: pytest.MonkeyPatch,
    today: tuple[int, int, int],
    timestamps: list[str],
) -> None:
    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(*today, 12, tzinfo=timezone.utc)

    monkeypatch.setattr("src.pipeline.period.datetime", FixedClock)
    records = pd.concat([classified_data["records"].iloc[[0]]] * 4, ignore_index=True)
    records["timestamp"] = pd.to_datetime(timestamps)
    result = _update(
        {**classified_data, "records": records}, "styles", "plays", "rolling"
    )
    assert _rows(result) == [
        ["1", "Dance", "2", "Yes"],
        ["2", "Indie", "2", "Yes"],
        ["-", "Unclassified", "0", "No"],
    ]


def test_custom_dates_must_be_complete_and_valid(classified_data: dict) -> None:
    for start, end in [
        (None, "2024-01-01"),
        ("bad", "2024-01-01"),
        ("2024-01-01T12:00:00", "2024-01-02"),
    ]:
        assert "Choose a valid date range" in _update(
            classified_data, "styles", "time", "custom", start=start, end=end
        )


@pytest.mark.parametrize(
    ("period", "year_display", "date_display"),
    [("all", "none", "none"), ("year", "block", "none"), ("custom", "none", "block")],
)
def test_genres_period_controls_visibility(
    classified_data: dict, period: str, year_display: str, date_display: str
) -> None:
    response = (
        DashboardApp(classified_data)
        .server.test_client()
        .post(
            "/_dash-update-component",
            json={
                "output": "..genres-year-control.style...genres-date-control.style...genres-compare-control.style..",
                "outputs": [
                    {"id": "genres-year-control", "property": "style"},
                    {"id": "genres-date-control", "property": "style"},
                    {"id": "genres-compare-control", "property": "style"},
                ],
                "inputs": [
                    {"id": "genres-period", "property": "value", "value": period}
                ],
                "changedPropIds": ["genres-period.value"],
                "state": [],
            },
        )
    )
    assert response.status_code == 200
    result = response.get_json()["response"]
    assert result["genres-year-control"]["style"]["display"] == year_display
    assert result["genres-date-control"]["style"]["display"] == date_display
    assert result["genres-compare-control"]["style"]["display"] == year_display
