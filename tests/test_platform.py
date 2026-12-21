"""Synthetic import and Dash checks for platform and shuffle listening."""

import json

from src.dashboard.app import DashboardApp
from src.pipeline.runner import RunPipeline


def _request(client, period="all", year=None, start=None, end=None):
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "platform-results.children",
            "outputs": {"id": "platform-results", "property": "children"},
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
    return response.get_json()["response"]["platform-results"]["children"]


def _rows(node):
    if isinstance(node, dict):
        if node.get("type") == "Tr":
            cells = node["props"].get("children", [])
            if cells and all(cell["type"] == "Td" for cell in cells):
                return [[cell["props"]["children"] for cell in cells]]
        return [row for value in node.values() for row in _rows(value)]
    if isinstance(node, list):
        return [row for value in node for row in _rows(value)]
    return []


def test_import_breakdowns_include_unknowns_and_respect_utc_dates(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {
            **template,
            "ts": "2024-01-01T00:15:00+01:00",
            "ms_played": 30000,
            "platform": "Android OS 14",
            "shuffle": True,
        },
        {
            **template,
            "ts": "2024-01-01T00:00:00Z",
            "ms_played": 60000,
            "platform": "iOS 17",
            "shuffle": False,
        },
        {
            **template,
            "ts": "2024-01-01T12:00:00Z",
            "ms_played": 10000,
            "platform": "iOS 17",
            "shuffle": None,
        },
        {
            **template,
            "ts": "2024-01-01T13:00:00Z",
            "ms_played": 30000,
            "platform": "Web Player",
            "shuffle": "false",
        },
        {
            **template,
            "ts": "2024-01-01T14:00:00Z",
            "ms_played": 30000,
            "platform": "  ",
            "shuffle": 0,
        },
        {
            **template,
            "ts": "2024-01-02T00:00:00Z",
            "ms_played": 30000,
            "platform": "Unusual device",
            "shuffle": True,
        },
        {
            **template,
            "ts": "2024-01-01T15:00:00Z",
            "ms_played": None,
            "platform": "Excluded",
            "shuffle": True,
        },
        {
            **template,
            "ts": "2024-01-01T16:00:00Z",
            "ms_played": 3600001,
            "platform": "Overlong",
            "shuffle": True,
        },
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()
    result = _request(client, "custom", start="2024-01-01", end="2024-01-01")
    rows = _rows(result)
    assert ["Reported: iOS 17", "1", "70"] in rows
    assert ["Reported: Web Player", "1", "30"] in rows
    assert ["Missing or unrecognised", "1", "30"] in rows
    assert ["On", "0", "0"] in rows
    assert ["Off", "1", "60"] in rows
    assert ["Unknown", "2", "70"] in rows
    text = json.dumps(result)
    assert "Android OS 14" not in text and "Unusual device" not in text
    assert "Excluded" not in text and "Overlong" not in text
    assert "including skips" in text and "at least 30 seconds" in text
    all_rows = _rows(_request(client))
    assert ["Reported: Android OS 14", "1", "30"] in all_rows
    assert ["Reported: Unusual device", "1", "30"] in all_rows
    assert ["On", "2", "60"] in all_rows
    assert "Choose a valid date range" in json.dumps(_request(client, "custom"))
    assert "No included records" in json.dumps(_request(client, "year", 2022))


def test_absent_columns_are_unknown(pipeline_data):
    client = DashboardApp(pipeline_data).server.test_client()
    rows = _rows(_request(client))
    assert ["Missing or unrecognised", "3", "239.999"] in rows
    assert ["Unknown", "3", "239.999"] in rows


def test_non_text_platform_and_reported_unknown_are_distinct(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {**template, "platform": "Missing or unrecognised", "shuffle": True},
        {**template, "platform": 17, "shuffle": False, "ms_played": 0},
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    rows = _rows(_request(DashboardApp(pipeline.get_all_data()).server.test_client()))
    assert ["Reported: Missing or unrecognised", "0", "29.999"] in rows
    assert ["Missing or unrecognised", "0", "0"] in rows
    assert ["On", "0", "29.999"] in rows
    assert ["Off", "0", "0"] in rows


def test_selector_is_available_on_platform_view(pipeline_data):
    client = DashboardApp(pipeline_data).server.test_client()
    for output, expected in [
        ("shared-period-control.style", "block"),
        ("shared-period-title.children", "Platform and shuffle"),
    ]:
        component, prop = output.split(".")
        response = client.post(
            "/_dash-update-component",
            json={
                "output": output,
                "outputs": {"id": component, "property": prop},
                "inputs": [
                    {"id": "active-tab", "property": "data", "value": "platform"}
                ],
                "state": [],
                "changedPropIds": ["active-tab.data"],
            },
        )
        assert response.status_code == 200
        value = response.get_json()["response"][component][prop]
        assert (value["display"] if prop == "style" else value) == expected
