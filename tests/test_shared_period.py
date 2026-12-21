"""Synthetic callback checks for the shared Genres and Lookup period."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Lock

import pandas as pd
import pytest
from dash import Dash

from src.dashboard.app import DashboardApp
from src.dashboard.tabs import lookup
from src.dashboard.tabs.genres import GenresTab
from src.dashboard.tabs.lookup import LookupTab
from src.pipeline import period as period_module
from src.pipeline.period import select_period_records
from src.pipeline.runner import RunPipeline


def _coverage_note(client, period, year=None, start=None, end=None):
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "genres-period-coverage.children",
            "outputs": {"id": "genres-period-coverage", "property": "children"},
            "inputs": [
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
    return response.get_json()["response"]["genres-period-coverage"]["children"]


def _genres_client(records):
    app = Dash(__name__)
    tab = GenresTab({"records": records})
    app.layout = tab.get_period_layout()
    tab.register_callbacks(app)
    return app.server.test_client()


def test_period_coverage_note_reports_only_observed_outer_boundaries(pipeline_data):
    client = DashboardApp(pipeline_data).server.test_client()
    note = _coverage_note(client, "year", 2024)
    assert "after" in note
    assert "1 July 2024" in note
    assert "complete" not in note
    assert not _coverage_note(client, "all")
    assert not _coverage_note(client, "custom", start="2023-12-31", end="2024-07-01")


def test_period_coverage_ignores_excluded_records(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {**template, "ts": timestamp, "ms_played": duration}
        for timestamp, duration in [
            ("2022-01-01T00:00:00Z", 3600001),
            ("2022-02-01T00:00:00Z", None),
            ("2023-12-31T23:30:00Z", 29999),
            ("2024-07-01T23:30:00Z", 3600000),
            ("2025-01-01T00:00:00Z", None),
            ("2025-02-01T00:00:00Z", 3600001),
        ]
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["records"]["msPlayed"].tolist() == [29999, 3600000]
    assert pd.to_datetime(data["records"]["timestamp"], utc=True).tolist() == [
        pd.Timestamp("2023-12-31T23:30:00Z"),
        pd.Timestamp("2024-07-01T23:30:00Z"),
    ]
    assert len(data["overlong_records"]) == 2
    assert len(data["unknown_duration_timestamps"]) == 2
    client = DashboardApp(data).server.test_client()
    note = _coverage_note(client, "custom", start="2022-01-01", end="2025-02-01")
    assert "before 31 December 2023" in note
    assert "after 1 July 2024" in note
    assert not _coverage_note(client, "custom", start="2023-12-31", end="2024-07-01")


@pytest.mark.parametrize(
    ("start", "end", "before", "after"),
    [
        ("2023-12-30", "2024-01-01", True, False),
        ("2024-01-01", "2024-07-02", False, True),
        ("2023-12-30", "2024-07-02", True, True),
        ("2024-02-01", "2024-02-02", False, False),
        ("2022-01-01", "2022-12-31", True, False),
        ("2025-01-01", "2025-12-31", False, True),
    ],
)
def test_period_coverage_uses_all_included_records_not_selected_records(
    start, end, before, after
):
    client = _genres_client(
        pd.DataFrame(
            {
                "timestamp": [
                    "2024-01-01T00:15:00+01:00",
                    pd.Timestamp("2024-07-01 23:59", tz="UTC"),
                    "bad",
                    None,
                ]
            }
        )
    )
    note = _coverage_note(client, "custom", start=start, end=end)
    assert ("before 31 December 2023" in note) is before
    assert ("after 1 July 2024" in note) is after
    assert bool(note) is (before or after)


@pytest.mark.parametrize("timestamps", [[], [None, "invalid"]])
def test_period_coverage_distinguishes_unusable_dates_from_empty_selection(
    timestamps,
):
    client = _genres_client(pd.DataFrame({"timestamp": timestamps}))
    assert "No usable observed dates" in _coverage_note(client, "year", 2024)
    assert not _coverage_note(client, "all")
    assert not _coverage_note(client, "custom", start="2024-01-01")


def test_period_coverage_reuses_observed_bounds(monkeypatch):
    client = _genres_client(pd.DataFrame({"timestamp": ["2024-02-29T23:00:00Z"]}))

    def unexpected_parse(*args, **kwargs):
        pytest.fail("Coverage callback reparsed observed timestamps")

    monkeypatch.setattr(pd, "to_datetime", unexpected_parse)
    assert "before 29 February 2024" in _coverage_note(client, "year", 2024)
    assert not _coverage_note(client, "custom", start="2024-02-29", end="2024-02-29")
    assert "after 29 February 2024" in _coverage_note(client, "year", 2024)


@pytest.mark.parametrize(
    ("period", "year", "start", "end"),
    [
        ("year", None, None, None),
        ("year", True, None, None),
        ("custom", None, None, None),
        ("custom", None, "2024-02-30", "2024-03-01"),
        ("custom", None, "2024-03-01", "2024-02-29"),
        ("unknown", None, None, None),
    ],
)
def test_invalid_period_has_no_coverage_note(pipeline_data, period, year, start, end):
    client = DashboardApp(pipeline_data).server.test_client()
    assert not _coverage_note(client, period, year, start, end)


@pytest.mark.parametrize(
    ("today", "first", "last"),
    [
        (date(2024, 2, 29), "2023-03-01", "2024-02-29"),
        (date(2025, 2, 28), "2024-02-29", "2025-02-28"),
    ],
)
def test_rolling_note_and_filter_share_leap_day_bounds(
    pipeline_data, monkeypatch, today, first, last
):
    class Clock:
        @classmethod
        def now(cls, tz):
            assert tz is period_module.timezone.utc
            return pd.Timestamp(today, tz="UTC")

    monkeypatch.setattr(period_module, "datetime", Clock)
    records = pipeline_data["records"].iloc[:2].copy()
    records["timestamp"] = pd.to_datetime([first, last])
    assert len(select_period_records(records, "rolling")) == 2
    for selected, expected in (
        (records, ""),
        (records.iloc[[1]], "before"),
        (records.iloc[[0]], "after"),
    ):
        client = DashboardApp(
            {**pipeline_data, "records": selected}
        ).server.test_client()
        note = _coverage_note(client, "rolling")
        assert expected in note if expected else not note


def test_period_coverage_missing_timestamp_and_validation_are_independent(
    pipeline_data,
):
    client = _genres_client(pd.DataFrame({"msPlayed": [1000]}))
    assert "No usable observed dates" in _coverage_note(client, "year", 2024)
    dashboard = DashboardApp(pipeline_data)
    assert "Choose a valid date range" in _lookup(
        dashboard.server.test_client(), "custom"
    )


def _lookup(
    client,
    period,
    year=None,
    start=None,
    end=None,
    value="Mixer",
    comparison="Artist B",
):
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "lookup-content.children",
            "outputs": {"id": "lookup-content", "property": "children"},
            "inputs": [
                {"id": "lookup-type", "property": "value", "value": "artist"},
                {"id": "lookup-search", "property": "value", "value": value},
                {"id": "lookup-compare", "property": "value", "value": comparison},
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


def test_lookup_uses_selected_utc_range_and_isolates_requests(pipeline_data):
    client = DashboardApp(pipeline_data).server.test_client()
    all_time = _lookup(client, "all")
    january = _lookup(client, "custom", start="2024-01-01", end="2024-01-01")
    assert "2024-07" in all_time
    assert "2024-07" not in january
    assert "2024-01" in january
    assert "2024-07" in _lookup(client, "all")
    assert "Select an artist or song" in _lookup(client, "year", 2023)
    assert "Choose a valid date range" in _lookup(client, "custom")
    assert "No included listening" in _lookup(client, "year", 2022)


def test_lookup_skip_only_period_has_no_profile(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records[0]["ts"] = "2023-12-30T12:00:00Z"
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()
    result = _lookup(client, "custom", start="2023-12-30", end="2023-12-30")
    assert "Select an artist or song" in result


def test_lookup_options_follow_selected_period(pipeline_data):
    client = DashboardApp(pipeline_data).server.test_client()
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "..lookup-search.options...lookup-compare.options..",
            "outputs": [
                {"id": "lookup-search", "property": "options"},
                {"id": "lookup-compare", "property": "options"},
            ],
            "inputs": [
                {"id": "lookup-type", "property": "value", "value": "artist"},
                {"id": "genres-period", "property": "value", "value": "year"},
                {"id": "genres-year", "property": "value", "value": 2023},
                {"id": "genres-dates", "property": "start_date", "value": None},
                {"id": "genres-dates", "property": "end_date", "value": None},
            ],
            "state": [{"id": "lookup-search", "property": "value", "value": None}],
            "changedPropIds": ["genres-year.value"],
        },
    )
    assert response.status_code == 200
    result = response.get_json()["response"]
    options = result["lookup-search"]["options"]
    assert {option["value"] for option in options} == {"Artist A", "Guest"}
    assert result["lookup-compare"]["options"] == options


def test_lookup_prunes_unavailable_selections_via_callback(pipeline_data):
    client = DashboardApp(pipeline_data).server.test_client()
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "..lookup-search.value...lookup-compare.value..",
            "outputs": [
                {"id": "lookup-search", "property": "value"},
                {"id": "lookup-compare", "property": "value"},
            ],
            "inputs": [
                {
                    "id": "lookup-search",
                    "property": "options",
                    "value": [{"label": "Artist A", "value": "Artist A"}],
                }
            ],
            "state": [
                {"id": "lookup-search", "property": "value", "value": "Artist A"},
                {"id": "lookup-compare", "property": "value", "value": "Mixer"},
            ],
            "changedPropIds": ["lookup-search.options"],
        },
    )
    assert response.status_code == 200
    result = response.get_json()["response"]
    assert result["lookup-search"]["value"] == "Artist A"
    assert result["lookup-compare"]["value"] is None


@pytest.mark.parametrize("search_type", ["artist", "song"])
def test_period_options_and_values_follow_real_callback_chain(
    pipeline_data, search_type
):
    client = DashboardApp(pipeline_data).server.test_client()
    selections = {
        "artist": ("Artist A", "Mixer"),
        "song": ("Artist A|||Duet (feat. Guest)", "Mixer|||Solo"),
    }
    primary, comparison = selections[search_type]
    options_response = client.post(
        "/_dash-update-component",
        json={
            "output": "..lookup-search.options...lookup-compare.options..",
            "outputs": [
                {"id": "lookup-search", "property": "options"},
                {"id": "lookup-compare", "property": "options"},
            ],
            "inputs": [
                {"id": "lookup-type", "property": "value", "value": search_type},
                {"id": "genres-period", "property": "value", "value": "year"},
                {"id": "genres-year", "property": "value", "value": 2023},
                {"id": "genres-dates", "property": "start_date", "value": None},
                {"id": "genres-dates", "property": "end_date", "value": None},
            ],
            "state": [{"id": "lookup-search", "property": "value", "value": None}],
            "changedPropIds": ["genres-year.value"],
        },
    )
    assert options_response.status_code == 200
    options = options_response.get_json()["response"]["lookup-search"]["options"]
    assert primary in {option["value"] for option in options}
    assert comparison not in {option["value"] for option in options}
    for selected, compared, expected in (
        (primary, comparison, (primary, None)),
        (comparison, primary, (None, primary)),
        (primary, primary, (primary, primary)),
        (None, None, (None, None)),
    ):
        response = client.post(
            "/_dash-update-component",
            json={
                "output": "..lookup-search.value...lookup-compare.value..",
                "outputs": [
                    {"id": "lookup-search", "property": "value"},
                    {"id": "lookup-compare", "property": "value"},
                ],
                "inputs": [
                    {"id": "lookup-search", "property": "options", "value": options}
                ],
                "state": [
                    {"id": "lookup-search", "property": "value", "value": selected},
                    {"id": "lookup-compare", "property": "value", "value": compared},
                ],
                "changedPropIds": ["lookup-search.options"],
            },
        )
        assert response.status_code == 200
        result = response.get_json()["response"]
        assert (
            result["lookup-search"]["value"],
            result["lookup-compare"]["value"],
        ) == expected


def test_period_cache_is_bounded_and_rolling_uses_utc_date(pipeline_data, monkeypatch):
    calls = []
    original = lookup.select_period

    def counted(*args, **kwargs):
        calls.append((args[1], kwargs.get("today"), kwargs.get("year")))
        return original(*args, **kwargs)

    class Clock:
        current = date(2024, 1, 1)

        @classmethod
        def now(cls, tz):
            assert tz is lookup.timezone.utc
            return pd.Timestamp(cls.current, tz="UTC")

    monkeypatch.setattr(lookup, "select_period", counted)
    monkeypatch.setattr(lookup, "datetime", Clock)
    tab = LookupTab(pipeline_data)
    get = tab._get_period_tab
    assert get("all", None, None, None) is tab
    assert get("rolling", 2023, "ignored", None) is get("rolling", 2024, None, None)
    Clock.current = date(2024, 1, 2)
    get("rolling", None, None, None)
    assert [call[1] for call in calls] == [date(2024, 1, 1), date(2024, 1, 2)]
    for year in range(2020, 2025):
        get("year", year, None, None)
    get("rolling", None, None, None)
    assert len(calls) == 8
    with pytest.raises(ValueError):
        get("custom", None, None, None)
    assert (
        get("year", 2024, None, None)
        ._data["records"]
        .equals(original(pipeline_data, "year", year=2024)["records"])
    )


def test_concurrent_sessions_share_only_derived_period_data(pipeline_data, monkeypatch):
    calls = []
    lock = Lock()
    original = lookup.select_period

    def counted(*args, **kwargs):
        with lock:
            calls.append(args[1])
        return original(*args, **kwargs)

    monkeypatch.setattr(lookup, "select_period", counted)
    dashboard = DashboardApp(pipeline_data)

    def request(value):
        with dashboard.server.test_client() as client:
            return _lookup(client, "year", 2024, value=value)

    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(
            executor.map(request, ["Mixer", "Artist B", "Mixer", "Artist B"])
        )
    assert calls == ["year"]
    assert all("2024-07" in result for result in results[::2])
    assert all("2024-07" not in result for result in results[1::2])
    other = DashboardApp(pipeline_data)
    with other.server.test_client() as client:
        _lookup(client, "year", 2024)
    assert calls == ["year", "year"]


def test_concurrent_sessions_prune_their_own_values(pipeline_data):
    dashboard = DashboardApp(pipeline_data)
    options = [{"label": name, "value": name} for name in ("Artist A", "Guest")]

    def request(values):
        with dashboard.server.test_client() as client:
            response = client.post(
                "/_dash-update-component",
                json={
                    "output": "..lookup-search.value...lookup-compare.value..",
                    "outputs": [
                        {"id": "lookup-search", "property": "value"},
                        {"id": "lookup-compare", "property": "value"},
                    ],
                    "inputs": [
                        {"id": "lookup-search", "property": "options", "value": options}
                    ],
                    "state": [
                        {
                            "id": "lookup-search",
                            "property": "value",
                            "value": values[0],
                        },
                        {
                            "id": "lookup-compare",
                            "property": "value",
                            "value": values[1],
                        },
                    ],
                    "changedPropIds": ["lookup-search.options"],
                },
            )
            assert response.status_code == 200
            result = response.get_json()["response"]
            return result["lookup-search"]["value"], result["lookup-compare"]["value"]

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(request, [("Artist A", "Mixer"), ("Guest", "Artist A")])
        )
    assert results == [("Artist A", None), ("Guest", "Artist A")]


def test_stale_comparison_is_not_rendered_before_pruning(pipeline_data):
    client = DashboardApp(pipeline_data).server.test_client()
    result = _lookup(client, "year", 2023, value="Artist A", comparison="Mixer")
    assert "Artist A" in result
    assert "Mixer" not in result
    assert "Select an artist or song" in _lookup(
        client, "year", 2023, value="Mixer", comparison="Artist A"
    )


def test_missing_dates_reported_by_callbacks(pipeline_data):
    data = dict(pipeline_data)
    data["expanded_records"] = data["expanded_records"].drop(columns="timestamp")
    # Construct the app first: Lookup's all-time summaries require timestamps.
    dashboard = DashboardApp(pipeline_data)
    dashboard._tabs["lookup"]._data = data
    client = dashboard.server.test_client()
    assert "Dates are unavailable" in _lookup(client, "year", 2024)


def test_shared_selector_is_persistent_and_scope_is_explicit(pipeline_data):
    client = DashboardApp(pipeline_data).server.test_client()
    layout = client.get("/_dash-layout")
    assert layout.status_code == 200
    text = json.dumps(layout.get_json())
    assert '"id": "genres-period"' in text
    assert (
        "Overview, Artists, Songs, Albums, Library, Genres, Lookup, Sessions, Skips and Platform and shuffle only"
        in text
    )
    assert (
        "Rediscover and Observed returns use all imported history; Day timeline uses its own date"
        in text
    )
    assert "Your Music in Full keeps its own year comparison" in text
    assert (
        "Opening a song profile from Rediscover or Observed returns resets this period to all imported history"
        in text
    )
    assert "All imported history" in text
    assert "UTC, inclusive" in text
    assert "Imported years may be incomplete" in text
    assert text.count('"id": "genres-period"') == 1
    assert text.index('"id": "shared-period-title"') < text.index(
        '"id": "genres-period"'
    )


@pytest.mark.parametrize(
    ("tab", "title"),
    [
        ("overview", "Overview"),
        ("artists", "Artists"),
        ("songs", "Songs"),
        ("albums", "Albums"),
        ("genres", "Genres"),
        ("lookup", "Lookup"),
        ("sessions", "Sessions"),
        ("platform", "Platform and shuffle"),
        ("library", "Library"),
        ("skips", "Skips"),
    ],
)
def test_shared_heading_identifies_active_tab(pipeline_data, tab, title):
    client = DashboardApp(pipeline_data).server.test_client()
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "shared-period-title.children",
            "outputs": {"id": "shared-period-title", "property": "children"},
            "inputs": [{"id": "active-tab", "property": "data", "value": tab}],
            "state": [],
            "changedPropIds": ["active-tab.data"],
        },
    )
    assert response.status_code == 200
    assert response.get_json()["response"]["shared-period-title"]["children"] == title


@pytest.mark.parametrize(
    ("tab", "display"),
    [
        ("genres", "block"),
        ("artists", "block"),
        ("overview", "block"),
        ("songs", "block"),
        ("albums", "block"),
        ("lookup", "block"),
        ("sessions", "block"),
        ("platform", "block"),
        ("library", "block"),
        ("skips", "block"),
        ("music_in_full", "none"),
        ("rediscover", "none"),
        ("returns", "none"),
        ("day", "none"),
        ("home", "none"),
    ],
)
def test_selector_visibility_matches_scope(pipeline_data, tab, display):
    client = DashboardApp(pipeline_data).server.test_client()
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "shared-period-control.style",
            "outputs": {"id": "shared-period-control", "property": "style"},
            "inputs": [{"id": "active-tab", "property": "data", "value": tab}],
            "state": [],
            "changedPropIds": ["active-tab.data"],
        },
    )
    assert response.status_code == 200
    assert (
        response.get_json()["response"]["shared-period-control"]["style"]["display"]
        == display
    )
