"""Synthetic end-to-end checks for duration-based skip statistics."""

import json

from dash import Dash

from src.dashboard.app import DashboardApp
from src.dashboard.tabs.skips import SkipsTab
from src.pipeline.runner import RunPipeline


def request_results(client, period="all", year=None, start=None, end=None):
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "skips-results.children",
            "outputs": {"id": "skips-results", "property": "children"},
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
    return response.get_json()["response"]["skips-results"]["children"]


def rows(node):
    if isinstance(node, dict):
        if node.get("type") == "Tr":
            cells = node["props"].get("children", [])
            if cells and all(cell["type"] == "Td" for cell in cells):
                return [[cell["props"]["children"] for cell in cells]]
        return [row for value in node.values() for row in rows(value)]
    if isinstance(node, list):
        return [row for value in node for row in rows(value)]
    return []


def test_duration_boundary_and_utc_hourly_breakdown(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {
            **template,
            "ts": "2024-01-01T01:15:00+01:00",
            "ms_played": 29999,
            "skipped": False,
            "master_metadata_track_name": "Duet (feat. Guest)",
            "ip_addr": "private-synthetic-marker",
        },
        {**template, "ts": "2024-01-01T00:30:00Z", "ms_played": 30000, "skipped": True},
        {**template, "ts": "2024-01-01T00:40:00Z", "ms_played": None},
        {**template, "ts": "2024-01-01T01:00:00Z", "ms_played": 0},
        {**template, "ts": "2024-01-01T01:30:00Z", "ms_played": 3600001},
        {**template, "ts": "2024-01-02T00:00:00Z", "ms_played": 29999},
        {**template, "ts": None, "ms_played": 29999},
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()
    result = request_results(client, "custom", start="2024-01-01", end="2024-01-01")
    text = json.dumps(result)
    assert "2 of 3" in text
    assert "1" in text and "unknown or invalid" in text
    assert ["00:00–00:59", "1", "2", "50.0%", "1"] in rows(result)
    assert ["01:00–01:59", "1", "1", "100.0%", "0"] in rows(result)
    assert "1 undated" in text
    assert "private-synthetic-marker" not in text
    all_text = json.dumps(request_results(client))
    assert "3 of 4" in all_text
    assert "2 selected records have unknown or invalid duration" in all_text
    assert "1 undated" in all_text
    assert "included above as unknown" in all_text


def test_unknown_only_empty_and_zero_rate(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    path.write_text(
        json.dumps(
            [
                {**template, "ts": "2024-01-01T04:00:00Z", "ms_played": None},
                {**template, "ts": "2024-01-02T05:00:00Z", "ms_played": 30000},
            ]
        ),
        encoding="utf-8",
    )
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()
    unknown = request_results(client, "custom", start="2024-01-01", end="2024-01-01")
    assert "0 of 0" in json.dumps(unknown)
    assert "Unavailable (no known-duration records)" in json.dumps(unknown)
    assert ["04:00–04:59", "0", "0", "Unavailable", "1"] in rows(unknown)
    empty = request_results(client, "year", 2023)
    assert "Unavailable (no known-duration records)" in json.dumps(empty)
    assert "No records with a usable UTC end hour" in json.dumps(empty)
    zero = request_results(client, "custom", start="2024-01-02", end="2024-01-02")
    assert "0 of 1" in json.dumps(zero)
    assert ["05:00–05:59", "0", "1", "0.0%", "0"] in rows(zero)
    assert "Choose a valid date range" in json.dumps(request_results(client, "custom"))


def test_missing_unknown_duration_data_is_disclosed(pipeline_data):
    incomplete = {
        key: value
        for key, value in pipeline_data.items()
        if key != "unknown_duration_timestamps"
    }
    app = Dash(__name__)
    tab = SkipsTab(incomplete)
    app.layout = tab.get_layout()
    tab.register_callbacks(app)
    client = app.server.test_client()
    assert "Skip statistics are unavailable" in json.dumps(request_results(client))
