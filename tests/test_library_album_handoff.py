"""Synthetic Library-to-Album handoff requests."""

import json
from uuid import UUID

from src.dashboard.app import DashboardApp
from src.pipeline.runner import RunPipeline


def _prop(component, prop, value):
    return {"id": component, "property": prop, "value": value}


def _handoff(dashboard, album, artist, *, clicks=1):
    output, callback = next(
        (key, spec)
        for key, spec in dashboard._app.callback_map.items()
        if any("library-album-open" in item["id"] for item in spec["inputs"])
    )
    pattern = callback["inputs"][0]["id"]
    identity = {"type": "library-album-open", "album": album, "artist": artist}
    client = dashboard.server.test_client()
    response = client.post(
        "/_dash-update-component",
        json={
            "output": output,
            "outputs": _prop("album-profile-handoff", "data", None),
            "inputs": [_prop(pattern, "n_clicks", [clicks])],
            "state": [
                _prop(pattern, "id", [identity]),
            ],
            "changedPropIds": [
                json.dumps(identity, sort_keys=True, separators=(",", ":"))
                + ".n_clicks"
            ],
        },
    )
    if response.status_code != 200:
        return response
    request = response.get_json()["response"]["album-profile-handoff"]["data"]
    output = next(
        key
        for key, spec in dashboard._app.callback_map.items()
        if any(item["id"] == "album-profile-handoff" for item in spec["inputs"])
    )
    return client.post(
        "/_dash-update-component",
        json={
            "output": output,
            "outputs": [
                _prop("active-tab", "data", None),
                _prop("tab-panel-albums", "children", None),
                _prop("rendered-tabs", "data", None),
            ],
            "inputs": [_prop("album-profile-handoff", "data", request)],
            "state": [_prop("rendered-tabs", "data", ["home", "library"])],
            "changedPropIds": ["album-profile-handoff.data"],
        },
    )


def _library_results(dashboard, kind):
    output, callback = next(
        (key, spec)
        for key, spec in dashboard._app.callback_map.items()
        if "library-results.children" in key
    )
    values = {
        ("library-kind", "value"): kind,
        ("library-search", "value"): "",
        ("library-order", "value"): "plays",
        ("library-previous", "n_clicks"): 0,
        ("library-next", "n_clicks"): 0,
        ("genres-period", "value"): "all",
        ("active-tab", "data"): "library",
        ("library-page", "data"): 0,
    }
    response = dashboard.server.test_client().post(
        "/_dash-update-component",
        json={
            "output": output,
            "outputs": [
                _prop("library-results", "children", None),
                _prop("library-status", "children", None),
                _prop("library-page", "data", None),
                _prop("library-previous", "disabled", None),
                _prop("library-next", "disabled", None),
            ],
            "inputs": [
                _prop(
                    item["id"],
                    item["property"],
                    values.get((item["id"], item["property"])),
                )
                for item in callback["inputs"]
            ],
            "state": [_prop("library-page", "data", 0)],
            "changedPropIds": ["library-kind.value"],
        },
    )
    assert response.status_code == 200
    return response.get_json()["response"]["library-results"]["children"]


def test_exact_album_handoff_validates_observed_identity(pipeline_data):
    dashboard = DashboardApp(pipeline_data)
    response = _handoff(dashboard, "Shared", "Artist B")
    assert response.status_code == 200
    body = response.get_json()["response"]
    assert body["active-tab"]["data"] == "albums"
    assert "albums" in body["rendered-tabs"]["data"]
    text = json.dumps(body["tab-panel-albums"])
    assert json.dumps(json.dumps(["Shared", "Artist B"])) in text
    assert "album-profile-focus-request" in text
    children = body["tab-panel-albums"]["children"]["props"]["children"]
    focus = next(
        child["props"]["data"]
        for child in children
        if child.get("props", {}).get("id") == "album-profile-focus-request"
    )
    assert focus["value"] == json.dumps(["Shared", "Artist B"])
    assert UUID(focus["event"]).hex == focus["event"]
    repeated = _handoff(dashboard, "Shared", "Artist B").get_json()["response"]
    repeated_children = repeated["tab-panel-albums"]["children"]["props"]["children"]
    repeated_focus = next(
        child["props"]["data"]
        for child in repeated_children
        if child.get("props", {}).get("id") == "album-profile-focus-request"
    )
    assert repeated_focus["value"] == focus["value"]
    assert UUID(repeated_focus["event"]).hex == repeated_focus["event"]
    assert repeated_focus["event"] != focus["event"]
    # Artist A has no 2024 records, but the newer contract permits navigation
    # regardless of period and lets the profile show its selected-period state.
    assert _handoff(dashboard, "Shared", "Artist A").status_code == 200
    for album, artist, clicks in [
        ("Shared", "Missing", 1),
        ("", "Artist B", 1),
        ("Shared", "Artist B", 0),
    ]:
        assert _handoff(dashboard, album, artist, clicks=clicks).status_code == 204


def test_short_only_album_and_special_characters(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    rows.append(
        {
            **rows[0],
            "master_metadata_album_album_name": 'Album ||| "A"',
            "master_metadata_album_artist_name": "Artist|",
        }
    )
    path.write_text(json.dumps(rows), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    response = _handoff(
        DashboardApp(pipeline.get_all_data()), 'Album ||| "A"', "Artist|"
    )
    assert response.status_code == 200
    assert json.dumps(json.dumps(['Album ||| "A"', "Artist|"])) in json.dumps(
        response.get_json()
    )


def test_missing_album_name_is_visible_but_not_actionable(pipeline_data):
    data = dict(pipeline_data)
    data["records"] = pipeline_data["records"].copy()
    data["records"].loc[:, "albumName"] = ""
    results = json.dumps(_library_results(DashboardApp(data), "albums"))
    assert "Missing name" in results
    assert "Album profile unavailable" in results
    assert "library-album-open" not in results


def test_song_lookup_key_round_trip_controls_action(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records.extend(
        {
            **records[1],
            "master_metadata_album_artist_name": artist,
            "master_metadata_track_name": track,
        }
        for artist, track in [("Artist|", "Boundary"), ("Artist C", "Safe title")]
    )
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    results = _library_results(DashboardApp(pipeline.get_all_data()), "songs")
    rows = results["props"]["children"]
    boundary = next(json.dumps(row) for row in rows if "Boundary" in json.dumps(row))
    safe = next(json.dumps(row) for row in rows if "Safe title" in json.dumps(row))
    assert "Lookup profile unavailable" in boundary
    assert "library-lookup" not in boundary
    assert "library-lookup" in safe
    assert "View Safe title by Artist C in Lookup" in safe
