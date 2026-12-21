"""Synthetic Dash requests for the Songs period slice."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pandas as pd
import pytest
from dash import Dash
from plotly.utils import PlotlyJSONEncoder

from src.dashboard.app import DashboardApp
from src.dashboard.tabs.songs import SongsTab
from src.dashboard.theme import ACCENT, CARD_BG
from src.pipeline import period as period_module
from src.pipeline.runner import RunPipeline


def _songs(client, period, year=None, start=None, end=None):
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "songs-results.children",
            "outputs": {"id": "songs-results", "property": "children"},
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
    return response.get_json()["response"]["songs-results"]["children"]


def test_songs_period_requests_are_isolated(pipeline_data):
    dashboard = DashboardApp(pipeline_data)
    first = dashboard.server.test_client()
    second = dashboard.server.test_client()
    all_time = json.dumps(_songs(first, "all"))
    selected = json.dumps(_songs(second, "year", 2023))
    assert "All-Time Top 10 Songs" in all_time
    assert "Duet" in all_time and "Solo" in all_time
    assert "Top 10 Songs in Selected Period" in selected
    assert "Duet" in selected and "Solo" not in selected
    assert '"index": 2023' in selected and '"index": 2024' not in selected
    assert json.dumps(_songs(first, "all")) == all_time


def _components(node):
    if isinstance(node, dict):
        return ([node] if "type" in node and "props" in node else []) + [
            component for value in node.values() for component in _components(value)
        ]
    if isinstance(node, list):
        return [component for value in node for component in _components(value)]
    return []


def _rows(result):
    return [
        [
            value["props"]["children"] if isinstance(value, dict) else value
            for cell in component["props"]["children"]
            for value in [cell["props"]["children"]]
        ]
        for component in _components(result)
        if component["type"] == "Tr"
        and isinstance(component["props"].get("children"), list)
        and all(cell["type"] == "Td" for cell in component["props"]["children"])
    ]


def test_initial_layout_matches_all_time_callback(pipeline_data):
    layout = json.loads(
        json.dumps(SongsTab(pipeline_data).get_layout(), cls=PlotlyJSONEncoder)
    )
    results = next(
        component["props"]["children"]
        for component in _components(layout)
        if component["props"].get("id") == "songs-results"
    )
    client = DashboardApp(pipeline_data).server.test_client()
    assert _songs(client, "all") == results
    assert "Songs" in json.dumps(layout)


def test_custom_period_year_panels_only_include_selected_days(pipeline_data):
    client = DashboardApp(pipeline_data).server.test_client()
    result = _songs(client, "custom", start="2023-12-31", end="2024-01-01")
    text = json.dumps(result)
    assert '"index": 2023' in text and '"index": 2024' in text
    assert "Duet" in text and "Dance" in text and "Solo" not in text
    rows = _rows(result)
    assert len(rows) == 4
    assert {row[2] for row in rows} == {"Artist A", "Artist B"}


def test_selected_rankings_use_utc_dates_song_identity_and_skip_hours(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]

    def record(timestamp, artist, song, duration):
        return {
            **template,
            "ts": timestamp,
            "master_metadata_album_artist_name": artist,
            "master_metadata_track_name": song,
            "ms_played": duration,
        }

    records = [
        record("2024-01-01T00:15:00+01:00", "Outside", "Earlier", 3600000),
        record("2024-01-01T00:00:00Z", "Alpha", "Shared", 3600000),
        record("2024-01-02T23:59:59Z", "Alpha", "Shared", 30000),
        record("2024-01-02T12:00:00Z", "Beta", "Shared", 60000),
        record("2024-02-01T00:00:00Z", "Alpha", "Shared", 3600000),
        record("2025-01-01T00:00:00Z", "Future", "Later", 3600000),
    ]
    records += [record("2024-01-02T12:00:00Z", "Alpha", "Shared", 29999)] * 120
    records += [record("2024-01-02T12:00:00Z", "Beta", "Shared", 29999)] * 12
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()

    selected = _songs(client, "custom", start="2024-01-01", end="2024-01-02")
    rows = _rows(selected)
    assert rows[0] == ["1", "Shared", "Alpha", "2", "January 01, 2024", "2024"]
    assert rows[1] == ["2", "Shared", "Beta", "1", "January 02, 2024", "2024"]
    assert rows[2] == ["1", "Shared", "Alpha", "2", "2.0h", "January 01 \u2014 1 plays"]
    assert rows[3] == ["2", "Shared", "Beta", "1", "0.1h", "January 02 \u2014 1 plays"]
    assert "Outside" not in json.dumps(selected) and "Future" not in json.dumps(
        selected
    )
    assert '"index": 2024' in json.dumps(selected)
    assert '"index": 2025' not in json.dumps(selected)
    all_time = _songs(client, "all")
    assert _rows(all_time)[0][1:4] == ["Shared", "Alpha", "3"]
    assert _rows(all_time)[2][1:4] == ["Later", "Future", "1"]
    one_day = _songs(client, "custom", start="2024-01-02", end="2024-01-02")
    assert _rows(one_day)[2][1:5] == ["Shared", "Alpha", "1", "1.0h"]
    assert "No included listening" in json.dumps(
        _songs(client, "custom", start="2024-01-03", end="2024-01-31")
    )


def test_skip_only_period_has_no_song_ranking(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records[0]["ts"] = "2022-01-01T12:00:00Z"
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    result = _songs(
        DashboardApp(pipeline.get_all_data()).server.test_client(), "year", 2022
    )
    assert "No included listening with qualifying plays" in json.dumps(result)
    assert not _rows(result)


@pytest.mark.parametrize(
    ("period", "year", "start", "end"),
    [
        ("year", None, None, None),
        ("year", True, None, None),
        ("custom", None, None, None),
        ("custom", None, "2024-02-30", "2024-03-01"),
        ("custom", None, "2024-03-01", "2024-02-29"),
        ("bad", None, None, None),
    ],
)
def test_invalid_period_does_not_render_old_songs(
    pipeline_data, period, year, start, end
):
    result = json.dumps(
        _songs(
            DashboardApp(pipeline_data).server.test_client(), period, year, start, end
        )
    )
    assert "Choose a valid date range" in result
    assert "Solo" not in result


def test_missing_dates_reported_by_callback(pipeline_data):
    data = dict(pipeline_data)
    data["expanded_records"] = data["expanded_records"].drop(columns="timestamp")
    app = Dash(__name__)
    tab = SongsTab(data)
    app.layout = tab.get_layout()
    tab.register_callbacks(app)
    assert "Dates are unavailable" in json.dumps(
        _songs(app.server.test_client(), "year", 2024)
    )


def test_rolling_period_uses_utc_today(pipeline_data, monkeypatch):
    class Clock:
        @classmethod
        def now(cls, tz):
            assert tz is period_module.timezone.utc
            return pd.Timestamp(date(2024, 12, 31), tz="UTC")

    monkeypatch.setattr(period_module, "datetime", Clock)
    result = json.dumps(
        _songs(DashboardApp(pipeline_data).server.test_client(), "rolling")
    )
    assert "Solo" in result and "Duet" not in result
    assert '"index": 2024' in result and '"index": 2023' not in result


def test_concurrent_sessions_do_not_share_period_selection(pipeline_data):
    dashboard = DashboardApp(pipeline_data)

    def request(year):
        with dashboard.server.test_client() as client:
            return json.dumps(_songs(client, "year", year))

    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(request, [2023, 2024, 2024, 2023]))
    assert all("Duet" in result and "Solo" not in result for result in results[::3])
    assert all("Solo" in result and "Duet" not in result for result in results[1:3])


def test_dynamic_year_controls_only_target_present_years(pipeline_data):
    dashboard = DashboardApp(pipeline_data)
    client = dashboard.server.test_client()

    def pattern(kind):
        return json.dumps(
            {"index": ["ALL"], "type": f"songs-year-{kind}"},
            separators=(",", ":"),
            sort_keys=True,
        )

    def identity(kind, year):
        return {"index": year, "type": f"songs-year-{kind}"}

    output = (
        f"..{pattern('panel')}.style...{pattern('btn')}.style..."
        f"{pattern('btn')}.aria-pressed.."
    )
    for years, selected in [([2023, 2024], 2023), ([2024], 2024), ([2023, 2024], 2024)]:
        clicked = json.dumps(
            identity("btn", selected), separators=(",", ":"), sort_keys=True
        )
        response = client.post(
            "/_dash-update-component",
            json={
                "output": output,
                "outputs": [
                    [{"id": identity("panel", y), "property": "style"} for y in years],
                    [{"id": identity("btn", y), "property": "style"} for y in years],
                    [
                        {"id": identity("btn", y), "property": "aria-pressed"}
                        for y in years
                    ],
                ],
                "inputs": [
                    {
                        "id": pattern("btn"),
                        "property": "n_clicks",
                        "value": [int(y == selected) for y in years],
                    }
                ],
                "state": [
                    {
                        "id": pattern("panel"),
                        "property": "id",
                        "value": [identity("panel", y) for y in years],
                    },
                    {
                        "id": pattern("btn"),
                        "property": "id",
                        "value": [identity("btn", y) for y in years],
                    },
                ],
                "changedPropIds": [f"{clicked}.n_clicks"],
            },
        )
        assert response.status_code == 200
        result = response.get_json()["response"]
        for year in years:
            panel = json.dumps(
                identity("panel", year), separators=(",", ":"), sort_keys=True
            )
            button = json.dumps(
                identity("btn", year), separators=(",", ":"), sort_keys=True
            )
            assert result[panel]["style"]["display"] == (
                "block" if year == selected else "none"
            )
            assert result[button]["style"]["backgroundColor"] == (
                ACCENT if year == selected else CARD_BG
            )
            assert result[button]["aria-pressed"] == (
                "true" if year == selected else "false"
            )
        assert len(result) == len(years) * 2

    outputs = [
        c["output"] for c in dashboard._app._callback_list if "songs-" in c["output"]
    ]
    assert len(outputs) == len(set(outputs)) == 2
