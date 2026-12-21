"""Synthetic Dash requests for the Artists period slice."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pandas as pd
import pytest

from src.dashboard.app import DashboardApp
from src.dashboard.theme import ACCENT, CARD_BG
from src.pipeline import period as period_module
from src.pipeline.runner import RunPipeline


def _artists(client, period, year=None, start=None, end=None):
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "artists-results.children",
            "outputs": {"id": "artists-results", "property": "children"},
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
    return response.get_json()["response"]["artists-results"]["children"]


def test_artists_period_requests_are_isolated(pipeline_data):
    dashboard = DashboardApp(pipeline_data)
    first = dashboard.server.test_client()
    second = dashboard.server.test_client()
    all_time = json.dumps(_artists(first, "all"))
    selected = json.dumps(_artists(second, "year", 2023))
    assert "Artist B" in all_time and "Mixer" in all_time
    assert "Artist A" in selected and "Guest" in selected
    assert "Artist B" not in selected and "Mixer" not in selected
    assert '"index": 2023' in selected and '"index": 2024' not in selected
    assert json.dumps(_artists(first, "all")) == all_time
    assert "Choose a valid date range" in json.dumps(_artists(first, "custom"))
    assert "No included listening" in json.dumps(_artists(first, "year", 2022))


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


def test_selected_rankings_use_utc_dates_plays_and_skip_hours(history_dir):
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
        record("2024-01-01T00:00:00Z", "Alpha", "First", 3600000),
        record("2024-01-02T23:59:59Z", "Alpha", "First", 30000),
        record("2024-01-01T10:00:00Z", "Beta", "Other", 60000),
        record("2024-02-01T00:00:00Z", "Beta", "Later", 3600000),
        record("2025-01-01T00:00:00Z", "Future", "Future song", 3600000),
    ]
    records += [record("2024-01-02T12:00:00Z", "Alpha", "Skip", 29999)] * 120
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()
    selected = _artists(client, "custom", start="2024-01-01", end="2024-01-02")
    rows = _rows(selected)
    assert rows[0] == ["1", "Alpha", "2", "2.0h", "First", "2024"]
    assert rows[1] == ["2", "Beta", "1", "0.0h", "Other", "2024"]
    assert rows[2] == ["1", "Alpha", "2", "2.0h", "First", "January 01"]
    assert "Outside" not in json.dumps(selected)
    assert "Future" not in json.dumps(selected)
    assert "Later" not in json.dumps(selected)
    assert "No included listening" in json.dumps(
        _artists(client, "custom", start="2024-01-03", end="2024-01-31")
    )
    one_day = _artists(client, "custom", start="2024-01-02", end="2024-01-02")
    assert _rows(one_day)[0][1:4] == ["Alpha", "1", "1.0h"]


def test_tied_artists_keep_play_counts_and_listening_time_in_selected_period(
    history_dir,
):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]

    def record(artist, year, duration, skipped=False):
        return {
            **template,
            "ts": f"{year}-06-01T12:00:00Z",
            "master_metadata_album_artist_name": artist,
            "master_metadata_track_name": f"{artist} song",
            "ms_played": duration,
            "skipped": skipped,
        }

    records = [
        record("Alpha", 2024, 30000, skipped=True),
        record("Alpha", 2024, 30000),
        record("Beta", 2024, 30000),
        record("Beta", 2024, 30000),
        record("Gamma", 2024, 30000),
        record("Alpha", 2023, 30000),
    ] + [record("Alpha", 2024, 29999)] * 120
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()

    selected_rows = _rows(_artists(client, "year", 2024))[:3]
    selected = {row[1]: row[2:4] for row in selected_rows}
    assert selected == {
        "Alpha": ["2", "1.0h"],
        "Beta": ["2", "0.0h"],
        "Gamma": ["1", "0.0h"],
    }
    assert {row[1] for row in selected_rows[:2]} == {"Alpha", "Beta"}

    all_rows = _rows(_artists(client, "all"))[:3]
    assert [(row[1], row[2]) for row in all_rows] == [
        ("Alpha", "3"),
        ("Beta", "2"),
        ("Gamma", "1"),
    ]


def test_skip_only_period_has_no_artist_ranking(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records[0]["ts"] = "2022-01-01T12:00:00Z"
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    result = _artists(
        DashboardApp(pipeline.get_all_data()).server.test_client(), "year", 2022
    )
    assert "No included listening with qualifying plays" in json.dumps(result)
    assert not _rows(result)


def test_rolling_period_uses_utc_today(pipeline_data, monkeypatch):
    class Clock:
        @classmethod
        def now(cls, tz):
            assert tz is period_module.timezone.utc
            return pd.Timestamp(date(2024, 12, 31), tz="UTC")

    monkeypatch.setattr(period_module, "datetime", Clock)
    result = json.dumps(
        _artists(DashboardApp(pipeline_data).server.test_client(), "rolling")
    )
    assert "Mixer" in result and "Artist B" in result
    assert "Artist A" not in result and "Guest" not in result
    assert '"index": 2024' in result and '"index": 2023' not in result


@pytest.mark.parametrize(
    ("period", "year", "start", "end"),
    [
        ("year", True, None, None),
        ("custom", None, "2024-02-30", "2024-03-01"),
        ("custom", None, "2024-03-01", "2024-02-29"),
        ("bad", None, None, None),
    ],
)
def test_invalid_period_does_not_render_old_artists(
    pipeline_data, period, year, start, end
):
    result = _artists(
        DashboardApp(pipeline_data).server.test_client(), period, year, start, end
    )
    assert "Choose a valid date range" in json.dumps(result)
    assert "Artist A" not in json.dumps(result)


def test_concurrent_artists_periods_do_not_share_selection(pipeline_data):
    dashboard = DashboardApp(pipeline_data)

    def request(year):
        with dashboard.server.test_client() as client:
            return json.dumps(_artists(client, "year", year))

    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(request, [2023, 2024, 2024, 2023]))
    assert all(
        "Artist A" in result and "Mixer" not in result
        for result in (results[0], results[3])
    )
    assert all(
        "Mixer" in result and "Artist A" not in result
        for result in (results[1], results[2])
    )


def test_dynamic_year_controls_only_target_present_years(pipeline_data):
    app = DashboardApp(pipeline_data)
    client = app.server.test_client()
    pattern = lambda kind: json.dumps(
        {"index": ["ALL"], "type": f"artists-year-{kind}"},
        separators=(",", ":"),
        sort_keys=True,
    )

    def identity(kind, year):
        return {"index": year, "type": f"artists-year-{kind}"}

    output = (
        f"..{pattern('panel')}.style...{pattern('btn')}.style..."
        f"{pattern('btn')}.aria-pressed.."
    )
    for years, selected in [
        ([2023, 2024], 2023),
        ([2024], 2024),
        ([2024], 2024),
        ([2023, 2024], 2024),
    ]:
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
                        "value": [1 if y == selected else 0 for y in years],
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
            key = json.dumps(
                identity("panel", year), separators=(",", ":"), sort_keys=True
            )
            assert result[key]["style"]["display"] == (
                "block" if year == selected else "none"
            )
            button_key = json.dumps(
                identity("btn", year), separators=(",", ":"), sort_keys=True
            )
            assert result[button_key]["style"]["backgroundColor"] == (
                ACCENT if year == selected else CARD_BG
            )
            assert result[button_key]["aria-pressed"] == (
                "true" if year == selected else "false"
            )
        assert len(result) == len(years) * 2


def test_artists_callback_outputs_are_registered_once(pipeline_data):
    app = DashboardApp(pipeline_data)._app
    outputs = [
        callback["output"]
        for callback in app._callback_list
        if "artists-" in callback["output"]
    ]
    assert len(outputs) == 2
    assert len(set(outputs)) == len(outputs)
