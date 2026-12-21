"""Ranking handoffs exercise only generated listening history."""

import json

import pytest

from src.dashboard.app import DashboardApp
from src.pipeline.runner import RunPipeline


def _prop(component, prop, value):
    return {"id": component, "property": prop, "value": value}


def _handoff(dashboard, identity, period="all", year=2024, clicks=1):
    callback = next(
        (key, value)
        for key, value in dashboard._app.callback_map.items()
        if any("ranking-lookup" in item["id"] for item in value["inputs"])
    )
    output, spec = callback
    pattern = spec["inputs"][0]["id"]
    return dashboard.server.test_client().post(
        "/_dash-update-component",
        json={
            "output": output,
            "outputs": [
                _prop("active-tab", "data", None),
                _prop("tab-panel-lookup", "children", None),
                _prop("rendered-tabs", "data", None),
                _prop("ranking-focus-request", "data", None),
            ],
            "inputs": [_prop(pattern, "n_clicks", [clicks])],
            "state": [
                _prop(pattern, "id", [identity]),
                _prop("rendered-tabs", "data", ["home", "songs", "lookup"]),
                _prop("genres-period", "value", period),
                _prop("genres-year", "value", year),
                _prop("genres-dates", "start_date", None),
                _prop("genres-dates", "end_date", None),
            ],
            "changedPropIds": [
                json.dumps(identity, separators=(",", ":"), sort_keys=True)
                + ".n_clicks"
            ],
        },
    )


@pytest.mark.parametrize(
    "identity,period,year,clicks",
    [
        (
            {
                "type": "ranking-lookup",
                "kind": "song",
                "artist": "Artist A",
                "track": "Missing",
            },
            "all",
            2024,
            1,
        ),
        (
            {
                "type": "ranking-lookup",
                "kind": "artist",
                "artist": "Missing",
                "track": "",
            },
            "all",
            2024,
            1,
        ),
        (
            {
                "type": "ranking-lookup",
                "kind": "song",
                "artist": "Artist A",
                "track": "Duet",
            },
            "year",
            1900,
            1,
        ),
        (
            {
                "type": "ranking-lookup",
                "kind": "song",
                "artist": "Artist A",
                "track": "Duet",
            },
            "all",
            2024,
            0,
        ),
        (
            {
                "type": "ranking-lookup",
                "kind": "song",
                "artist": "Artist|",
                "track": "Duet",
            },
            "all",
            2024,
            1,
        ),
    ],
)
def test_missing_stale_or_unrepresentable_selection_leaves_state_unchanged(
    pipeline_data, identity, period, year, clicks
):
    response = _handoff(DashboardApp(pipeline_data), identity, period, year, clicks)
    assert response.status_code == 204


def test_empty_period_rankings_and_handoff(pipeline_data):
    dashboard = DashboardApp(pipeline_data)
    client = dashboard.server.test_client()
    for tab in ("artists", "songs"):
        response = client.post(
            "/_dash-update-component",
            json={
                "output": f"{tab}-results.children",
                "outputs": _prop(f"{tab}-results", "children", None),
                "inputs": [
                    _prop("genres-period", "value", "year"),
                    _prop("genres-year", "value", 1900),
                    _prop("genres-dates", "start_date", None),
                    _prop("genres-dates", "end_date", None),
                ],
                "state": [],
                "changedPropIds": ["genres-year.value"],
            },
        )
        assert response.status_code == 200
        assert "No included listening" in response.get_data(as_text=True)
    identity = {
        "type": "ranking-lookup",
        "kind": "artist",
        "artist": "Artist A",
        "track": "",
    }
    assert _handoff(dashboard, identity, "year", 1900).status_code == 204


def test_unrepresentable_ranked_song_is_disabled(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records.append(
        {
            **records[-1],
            "master_metadata_album_artist_name": "Artist|",
            "master_metadata_track_name": "Boundary song",
        }
    )
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "songs-results.children",
            "outputs": _prop("songs-results", "children", None),
            "inputs": [
                _prop("genres-period", "value", "all"),
                _prop("genres-year", "value", 2024),
                _prop("genres-dates", "start_date", None),
                _prop("genres-dates", "end_date", None),
            ],
            "state": [],
            "changedPropIds": ["genres-period.value"],
        },
    )
    assert response.status_code == 200
    result = response.get_data(as_text=True)
    assert '"disabled":true' in result
    assert "Lookup unavailable for Boundary song by Artist|" in result
