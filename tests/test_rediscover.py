"""Exercise rediscovery using synthetic listening history only."""

import json
from pathlib import Path

import pytest

from src.dashboard.app import DashboardApp
from src.dashboard.app import NAV_ITEMS
from src.pipeline.runner import RunPipeline


def test_forgotten_song_journey(history_dir: Path) -> None:
    """A short recent record removes a song; a past favourite remains explorable."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = {
        "ts": "2020-01-01T12:00:00Z",
        "ms_played": 30000,
        "conn_country": "GB",
        "master_metadata_track_name": "Old favourite",
        "master_metadata_album_artist_name": "Artist A",
        "master_metadata_album_album_name": "Album",
        "spotify_track_uri": "spotify:track:0123456789ABCDEFGHIJKL",
    }
    records = [template.copy() for _ in range(25)]
    records += [
        {**template, "master_metadata_track_name": "Heard recently"} for _ in range(25)
    ]
    records += [
        {
            **template,
            "ts": "2023-12-01T12:00:00Z",
            "ms_played": 1000,
            "master_metadata_track_name": "Heard recently",
        },
        {
            **template,
            "ts": "2024-01-01T12:00:00Z",
            "master_metadata_track_name": "Latest activity",
        },
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "..rediscover-rules.children...rediscover-song-list.children..",
            "outputs": [
                {"id": "rediscover-rules", "property": "children"},
                {"id": "rediscover-song-list", "property": "children"},
            ],
            "inputs": [
                {"id": "rediscover-min-plays", "property": "value", "value": 25},
                {"id": "rediscover-years", "property": "value", "value": 2},
            ],
            "state": [],
            "changedPropIds": ["rediscover-years.value"],
        },
    )
    assert response.status_code == 200
    result = json.dumps(response.get_json())
    assert "Old favourite" in result
    assert "Heard recently" not in result
    assert "2024" in result
    no_matches = client.post(
        "/_dash-update-component",
        json={
            "output": "..rediscover-rules.children...rediscover-song-list.children..",
            "outputs": [
                {"id": "rediscover-rules", "property": "children"},
                {"id": "rediscover-song-list", "property": "children"},
            ],
            "inputs": [
                {"id": "rediscover-min-plays", "property": "value", "value": 26},
                {"id": "rediscover-years", "property": "value", "value": 2},
            ],
            "state": [],
            "changedPropIds": ["rediscover-min-plays.value"],
        },
    )
    assert no_matches.status_code == 200
    assert "No songs meet" in json.dumps(no_matches.get_json())
    detail = client.post(
        "/_dash-update-component",
        json={
            "output": "rediscover-detail.children",
            "outputs": {"id": "rediscover-detail", "property": "children"},
            "inputs": [
                {"id": "rediscover-selected", "property": "data", "value": 0},
                {"id": "rediscover-min-plays", "property": "value", "value": 25},
                {"id": "rediscover-years", "property": "value", "value": 2},
            ],
            "state": [],
            "changedPropIds": ["rediscover-selected.data"],
        },
    )
    assert detail.status_code == 200
    result = json.dumps(detail.get_json())
    assert "Old favourite" in result
    assert "2020" in result
    assert "Peak year: 2020 (25 plays)" in result
    assert "https://open.spotify.com/track/0123456789ABCDEFGHIJKL" in result
    assert "View song profile" in result

    records[0]["spotify_track_uri"] = "spotify:track:ABCDEFGHIJKLMNOPQRSTUV"
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()
    conflict = client.post(
        "/_dash-update-component",
        json={
            "output": "rediscover-detail.children",
            "outputs": {"id": "rediscover-detail", "property": "children"},
            "inputs": [
                {"id": "rediscover-selected", "property": "data", "value": 0},
                {"id": "rediscover-min-plays", "property": "value", "value": 25},
                {"id": "rediscover-years", "property": "value", "value": 2},
            ],
            "state": [],
            "changedPropIds": ["rediscover-selected.data"],
        },
    )
    assert conflict.status_code == 200
    assert "Spotify link unavailable" in json.dumps(conflict.get_json())


def test_overlapping_files_currently_duplicate_records(history_dir: Path) -> None:
    """Overlapping exports currently count every record, including identical ones."""
    first = history_dir / "Streaming_History_Audio_2024.json"
    second = history_dir / "Streaming_History_Audio_copy.json"
    second.write_text(first.read_text(encoding="utf-8"), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    assert len(pipeline.get_all_data()["records"]) == 8


def _update(client, output, outputs, inputs, state=(), changed=None):
    response = client.post(
        "/_dash-update-component",
        json={
            "output": output,
            "outputs": outputs,
            "inputs": inputs,
            "state": list(state),
            "changedPropIds": [changed or f"{inputs[0]['id']}.{inputs[0]['property']}"],
        },
    )
    return response


def _prop(component, prop, value):
    return {"id": component, "property": prop, "value": value}


def _components(component):
    if isinstance(component, dict):
        if "type" in component and "props" in component:
            yield component
        for value in component.values():
            yield from _components(value)
    elif isinstance(component, list):
        for value in component:
            yield from _components(value)


def test_real_pipeline_keeps_whitespace_distinct_through_handoff(history_dir):
    template = {
        "ts": "2020-01-01T12:00:00Z",
        "ms_played": 30000,
        "conn_country": "GB",
        "master_metadata_track_name": "Split",
        "master_metadata_album_artist_name": "Artist",
        "master_metadata_album_album_name": "Album",
        "spotify_track_uri": "spotify:track:0123456789ABCDEFGHIJKL",
    }
    padded = {**template, "master_metadata_album_artist_name": " Artist "}
    records = [template.copy() for _ in range(13)]
    records += [padded.copy() for _ in range(12)]
    records += [
        {**template, "master_metadata_track_name": "Qualified"} for _ in range(25)
    ]
    records += [
        {
            **padded,
            "ts": "2021-01-01T12:00:00Z",
            "master_metadata_track_name": "Qualified",
            "spotify_track_uri": "spotify:track:ABCDEFGHIJKLMNOPQRSTUV",
        }
        for _ in range(25)
    ]
    records += [
        {
            **template,
            "ts": "2022-01-01T12:00:00Z",
            "ms_played": 1000,
            "master_metadata_track_name": "Qualified",
        },
        {
            **template,
            "ts": "2024-01-01T12:00:00Z",
            "master_metadata_track_name": "Anchor",
        },
        {
            **template,
            "ts": "2023-01-01T12:00:00Z",
            "ms_played": 3600001,
            "master_metadata_track_name": "Qualified",
            "spotify_track_uri": "spotify:track:ABCDEFGHIJKLMNOPQRSTUV",
        },
        {
            **template,
            "ts": "2023-01-01T12:00:00Z",
            "ms_played": "invalid",
            "master_metadata_track_name": "Qualified",
        },
    ]
    (history_dir / "Streaming_History_Audio_2024.json").write_text(json.dumps(records))
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    dashboard = DashboardApp(pipeline.get_all_data())
    client = dashboard.server.test_client()
    controls = [
        _prop("rediscover-min-plays", "value", 25),
        _prop("rediscover-years", "value", 2),
    ]
    listing = _update(
        client,
        "..rediscover-rules.children...rediscover-song-list.children..",
        [
            _prop("rediscover-rules", "children", None),
            _prop("rediscover-song-list", "children", None),
        ],
        controls,
    ).get_json()
    buttons = [c for c in _components(listing) if c["type"] == "Button"]
    assert len(buttons) == 2
    assert all("Split" not in json.dumps(button) for button in buttons)
    assert all("Exact names" in json.dumps(button) for button in buttons)
    assert len({json.dumps(button["props"]["children"]) for button in buttons}) == 2
    lower = _update(
        client,
        "..rediscover-rules.children...rediscover-song-list.children..",
        [
            _prop("rediscover-rules", "children", None),
            _prop("rediscover-song-list", "children", None),
        ],
        [
            _prop("rediscover-min-plays", "value", 12),
            _prop("rediscover-years", "value", 2),
        ],
    ).get_json()
    split = [
        c
        for c in _components(lower)
        if c["type"] == "Button" and "Split" in json.dumps(c)
    ]
    assert len(split) == 2
    assert any("13 plays" in json.dumps(button) for button in split)
    assert any("12 plays" in json.dumps(button) for button in split)

    for button in buttons:
        position = button["props"]["id"]["index"]
        detail = _update(
            client,
            "rediscover-detail.children",
            _prop("rediscover-detail", "children", None),
            [_prop("rediscover-selected", "data", position), *controls],
        ).get_json()
        opened = _update(
            client,
            "rediscover-lookup.data",
            _prop("rediscover-lookup", "data", None),
            [_prop("rediscover-open-lookup", "n_clicks", 1)],
            [_prop("rediscover-selected", "data", position), *controls],
        )
        assert opened.status_code == 200
        identity = opened.get_json()["response"]["rediscover-lookup"]["data"]
        artist = identity["artist"]
        assert identity["artist"] == artist
        assert identity["track"] == "Qualified"
        assert identity["event"]
        text = json.dumps(detail)
        assert "Total qualifying plays: 25" in text
        if artist == "Artist":
            assert "Last observed: 01 January 2022 at 12:00 UTC" in text
            assert "Peak year: 2020 (25 plays)" in text
            assert "0123456789ABCDEFGHIJKL" in text
            assert "ABCDEFGHIJKLMNOPQRSTUV" not in text
        else:
            assert artist == " Artist "
            assert "Last observed: 01 January 2021 at 12:00 UTC" in text
            assert "Peak year: 2021 (25 plays)" in text
            assert "ABCDEFGHIJKLMNOPQRSTUV" in text
            assert "0123456789ABCDEFGHIJKL" not in text
        nav_output = next(
            key
            for key, callback in dashboard._app.callback_map.items()
            if {"id": "rediscover-lookup", "property": "data"} in callback["inputs"]
            and "tab-panel-lookup.children" in key
        )
        navigation = _update(
            client,
            nav_output,
            [
                _prop("active-tab", "data", None),
                _prop("tab-panel-lookup", "children", None),
                _prop("rendered-tabs", "data", None),
                _prop("genres-period", "value", None),
            ],
            [_prop("rediscover-lookup", "data", identity)],
            [_prop("rendered-tabs", "data", ["home", "rediscover"])],
        )
        assert navigation.status_code == 200
        search = next(
            c
            for c in _components(navigation.get_json())
            if c["props"].get("id") == "lookup-search"
        )
        key = f"{artist}|||Qualified"
        assert search["props"]["value"] == key
        profile = _update(
            client,
            "lookup-content.children",
            _prop("lookup-content", "children", None),
            [
                _prop("lookup-type", "value", "song"),
                _prop("lookup-search", "value", key),
                _prop("lookup-compare", "value", None),
                _prop("genres-period", "value", "all"),
                _prop("genres-year", "value", 2024),
                _prop("genres-dates", "start_date", None),
                _prop("genres-dates", "end_date", None),
            ],
        )
        assert profile.status_code == 200
        assert any(
            c["type"] == "P" and c["props"].get("children") == artist
            for c in _components(profile.get_json())
        )


def test_delimiter_boundary_collision_never_opens_wrong_profile(history_dir):
    template = {
        "ts": "2020-01-01T12:00:00Z",
        "ms_played": 30000,
        "conn_country": "GB",
        "master_metadata_album_album_name": "Album",
        "master_metadata_album_artist_name": "Artist|",
        "master_metadata_track_name": "Song",
    }
    records = [
        template,
        {
            **template,
            "master_metadata_album_artist_name": "Artist",
            "master_metadata_track_name": "|Song",
        },
        {
            **template,
            "ts": "2024-01-01T12:00:00Z",
            "master_metadata_track_name": "Anchor",
        },
    ]
    (history_dir / "Streaming_History_Audio_2024.json").write_text(json.dumps(records))
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    dashboard = DashboardApp(pipeline.get_all_data())
    client = dashboard.server.test_client()
    controls = [
        _prop("rediscover-min-plays", "value", 1),
        _prop("rediscover-years", "value", 2),
    ]
    listing = _update(
        client,
        "..rediscover-rules.children...rediscover-song-list.children..",
        [
            _prop("rediscover-rules", "children", None),
            _prop("rediscover-song-list", "children", None),
        ],
        controls,
    ).get_json()
    buttons = [c for c in _components(listing) if c["type"] == "Button"]
    assert len(buttons) == 2
    for button in buttons:
        position = button["props"]["id"]["index"]
        opened = _update(
            client,
            "rediscover-lookup.data",
            _prop("rediscover-lookup", "data", None),
            [_prop("rediscover-open-lookup", "n_clicks", 1)],
            [_prop("rediscover-selected", "data", position), *controls],
        )
        if " by Artist| " in json.dumps(button):
            assert opened.status_code == 204
        else:
            assert opened.status_code == 200
            identity = opened.get_json()["response"]["rediscover-lookup"]["data"]
            assert identity["artist"] == "Artist"
            assert identity["track"] == "|Song"
            assert identity["event"]


@pytest.fixture
def rediscover_dashboard(history_dir):
    template = {
        "ts": "2020-01-01T12:00:00Z",
        "ms_played": 30000,
        "conn_country": "GB",
        "master_metadata_track_name": "Common",
        "master_metadata_album_artist_name": "Different artist",
        "master_metadata_album_album_name": "Album",
    }
    records = []
    for i in range(500):
        record = {**template, "master_metadata_track_name": f"Popular {i}"}
        records.extend([record, record.copy()])
    records += [
        template,
        {**template, "master_metadata_album_artist_name": "Target artist"},
        {
            **template,
            "master_metadata_album_artist_name": "Artist|||invalid",
            "master_metadata_track_name": "Invalid identity",
        },
        {
            **template,
            "ts": "2024-01-01T12:00:00Z",
            "master_metadata_track_name": "Recent",
        },
    ]
    (history_dir / "Streaming_History_Audio_2024.json").write_text(json.dumps(records))
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    return DashboardApp(pipeline.get_all_data())


@pytest.mark.parametrize(
    "rendered", [["home", "rediscover"], ["home", "lookup", "rediscover"]]
)
def test_rediscover_opens_selected_song_profile(rediscover_dashboard, rendered):
    dashboard = rediscover_dashboard
    client = dashboard.server.test_client()
    detail_list = _update(
        client,
        "..rediscover-rules.children...rediscover-song-list.children..",
        [
            _prop("rediscover-rules", "children", None),
            _prop("rediscover-song-list", "children", None),
        ],
        [
            _prop("rediscover-min-plays", "value", 1),
            _prop("rediscover-years", "value", 2),
        ],
    ).get_json()
    target = next(
        c
        for c in _components(detail_list)
        if c["type"] == "Button" and "Target artist" in json.dumps(c)
    )
    position = target["props"]["id"]["index"]
    opened = _update(
        client,
        "rediscover-lookup.data",
        _prop("rediscover-lookup", "data", None),
        [_prop("rediscover-open-lookup", "n_clicks", 1)],
        [
            _prop("rediscover-selected", "data", position),
            _prop("rediscover-min-plays", "value", 1),
            _prop("rediscover-years", "value", 2),
        ],
    )
    assert opened.status_code == 200
    identity = opened.get_json()["response"]["rediscover-lookup"]["data"]
    assert identity["artist"] == "Target artist"
    assert identity["track"] == "Common"
    assert identity["event"]

    nav_output = next(
        key
        for key in dashboard._app.callback_map
        if {"id": "rediscover-lookup", "property": "data"}
        in dashboard._app.callback_map[key]["inputs"]
        and "tab-panel-lookup.children" in key
    )
    outputs = [
        _prop("active-tab", "data", None),
        _prop("tab-panel-lookup", "children", None),
        _prop("rendered-tabs", "data", None),
        _prop("genres-period", "value", None),
    ]
    navigation = _update(
        client,
        nav_output,
        outputs,
        [_prop("rediscover-lookup", "data", identity)],
        [_prop("rendered-tabs", "data", rendered)],
    )
    assert navigation.status_code == 200
    result = navigation.get_json()["response"]
    assert result["active-tab"]["data"] == "lookup"
    assert result["genres-period"]["value"] == "all"
    assert "lookup" in result["rendered-tabs"]["data"]
    layout = result["tab-panel-lookup"]["children"]
    controls = {
        c["props"].get("id"): c["props"]
        for c in _components(layout)
        if isinstance(c["props"].get("id"), str)
    }
    key = "Target artist|||Common"
    assert controls["lookup-type"]["value"] == "song"
    assert controls["lookup-search"]["value"] == key
    assert controls["lookup-search"]["options"] == [
        {"label": "Common - Target artist", "value": key}
    ]

    options_output = "..lookup-search.options...lookup-compare.options.."
    options = _update(
        client,
        options_output,
        [
            _prop("lookup-search", "options", None),
            _prop("lookup-compare", "options", None),
        ],
        [
            _prop("lookup-type", "value", "song"),
            _prop("genres-period", "value", "all"),
            _prop("genres-year", "value", 2024),
            _prop("genres-dates", "start_date", None),
            _prop("genres-dates", "end_date", None),
        ],
        [_prop("lookup-search", "value", key)],
    ).get_json()["response"]["lookup-search"]["options"]
    assert len(options) == 501
    assert options[-1] == {"label": "Common - Target artist", "value": key}
    pruned = _update(
        client,
        "..lookup-search.value...lookup-compare.value..",
        [_prop("lookup-search", "value", None), _prop("lookup-compare", "value", None)],
        [_prop("lookup-search", "options", options)],
        [_prop("lookup-search", "value", key), _prop("lookup-compare", "value", None)],
    ).get_json()["response"]
    assert pruned["lookup-search"]["value"] == key
    profile = _update(
        client,
        "lookup-content.children",
        _prop("lookup-content", "children", None),
        [
            _prop("lookup-type", "value", "song"),
            _prop("lookup-search", "value", key),
            _prop("lookup-compare", "value", None),
            _prop("genres-period", "value", "all"),
            _prop("genres-year", "value", 2024),
            _prop("genres-dates", "start_date", None),
            _prop("genres-dates", "end_date", None),
        ],
    )
    assert profile.status_code == 200
    profile_text = json.dumps(profile.get_json())
    assert "Target artist" in profile_text and "Common" in profile_text
    assert "Different artist" not in profile_text

    # A subsequent period change uses the current selection, not the old handoff.
    later = _update(
        client,
        options_output,
        [
            _prop("lookup-search", "options", None),
            _prop("lookup-compare", "options", None),
        ],
        [
            _prop("lookup-type", "value", "song"),
            _prop("genres-period", "value", "year"),
            _prop("genres-year", "value", 2024),
            _prop("genres-dates", "start_date", None),
            _prop("genres-dates", "end_date", None),
        ],
        [_prop("lookup-search", "value", "Different artist|||Recent")],
    )
    assert {
        o["value"] for o in later.get_json()["response"]["lookup-search"]["options"]
    } == {"Different artist|||Recent"}
    later_options = later.get_json()["response"]["lookup-search"]["options"]
    later_selection = _update(
        client,
        "..lookup-search.value...lookup-compare.value..",
        [_prop("lookup-search", "value", None), _prop("lookup-compare", "value", None)],
        [_prop("lookup-search", "options", later_options)],
        [
            _prop("lookup-search", "value", "Different artist|||Recent"),
            _prop("lookup-compare", "value", None),
        ],
    ).get_json()["response"]
    assert later_selection["lookup-search"]["value"] == "Different artist|||Recent"

    styles = _update(
        client,
        ".." + "...".join(f"nav-{item['id']}.style" for item in NAV_ITEMS) + "..",
        [_prop(f"nav-{item['id']}", "style", None) for item in NAV_ITEMS],
        [_prop("active-tab", "data", "lookup")],
    ).get_json()["response"]
    assert styles["nav-lookup"]["style"]["backgroundColor"] != "transparent"
    assert styles["nav-rediscover"]["style"]["backgroundColor"] == "transparent"

    # A normal revisit cannot rebuild or overwrite the selected profile.
    render_output = (
        ".."
        + "...".join(f"tab-panel-{item['id']}.children" for item in NAV_ITEMS)
        + "...rendered-tabs.data.."
    )
    revisit = _update(
        client,
        render_output,
        [_prop(f"tab-panel-{item['id']}", "children", None) for item in NAV_ITEMS]
        + [_prop("rendered-tabs", "data", None)],
        [_prop("active-tab", "data", "lookup")],
        [_prop("rendered-tabs", "data", result["rendered-tabs"]["data"])],
    )
    assert revisit.status_code in (200, 204)
    assert not revisit.get_data() or "tab-panel-lookup" not in revisit.get_data(
        as_text=True
    )


def test_unrepresentable_identity_disables_profile(rediscover_dashboard):
    client = rediscover_dashboard.server.test_client()
    listing = _update(
        client,
        "..rediscover-rules.children...rediscover-song-list.children..",
        [
            _prop("rediscover-rules", "children", None),
            _prop("rediscover-song-list", "children", None),
        ],
        [
            _prop("rediscover-min-plays", "value", 1),
            _prop("rediscover-years", "value", 2),
        ],
    ).get_json()
    song = next(
        c
        for c in _components(listing)
        if c["type"] == "Button" and "Invalid identity" in json.dumps(c)
    )
    position = song["props"]["id"]["index"]
    detail = _update(
        client,
        "rediscover-detail.children",
        _prop("rediscover-detail", "children", None),
        [
            _prop("rediscover-selected", "data", position),
            _prop("rediscover-min-plays", "value", 1),
            _prop("rediscover-years", "value", 2),
        ],
    ).get_json()
    button = next(
        c
        for c in _components(detail)
        if c["props"].get("id") == "rediscover-open-lookup"
    )
    assert button["props"]["disabled"] is True
    assert "Song profile unavailable" in json.dumps(detail)
    request = _update(
        client,
        "rediscover-lookup.data",
        _prop("rediscover-lookup", "data", None),
        [_prop("rediscover-open-lookup", "n_clicks", 1)],
        [
            _prop("rediscover-selected", "data", position),
            _prop("rediscover-min-plays", "value", 1),
            _prop("rediscover-years", "value", 2),
        ],
    )
    assert request.status_code == 204


def test_handoff_does_not_change_other_clients_lookup(rediscover_dashboard):
    dashboard = rediscover_dashboard
    output = next(
        key
        for key, callback in dashboard._app.callback_map.items()
        if {"id": "rediscover-lookup", "property": "data"} in callback["inputs"]
        and "tab-panel-lookup.children" in key
    )
    result = _update(
        dashboard.server.test_client(),
        output,
        [
            _prop("active-tab", "data", None),
            _prop("tab-panel-lookup", "children", None),
            _prop("rendered-tabs", "data", None),
            _prop("genres-period", "value", None),
        ],
        [
            _prop(
                "rediscover-lookup",
                "data",
                {"artist": "Target artist", "track": "Common"},
            )
        ],
        [_prop("rendered-tabs", "data", ["home", "rediscover"])],
    )
    assert result.status_code == 200
    layout = dashboard.server.test_client().get("/_dash-layout").get_json()
    store = next(
        c for c in _components(layout) if c["props"].get("id") == "rediscover-lookup"
    )
    assert store["props"].get("data") is None
    assert "Target artist|||Common" not in json.dumps(layout)


@pytest.mark.parametrize(
    "identity",
    [
        None,
        [],
        {},
        {"artist": [], "track": "Common"},
        {"artist": "Target artist", "track": "Missing"},
        {"artist": "Target artist|||Common", "track": "x"},
        {"artist": "Artist|", "track": "Common"},
        {"artist": "", "track": "Common"},
    ],
)
def test_invalid_handoff_is_ignored(rediscover_dashboard, identity):
    dashboard = rediscover_dashboard
    output = next(
        key
        for key in dashboard._app.callback_map
        if {"id": "rediscover-lookup", "property": "data"}
        in dashboard._app.callback_map[key]["inputs"]
        and "tab-panel-lookup.children" in key
    )
    response = _update(
        dashboard.server.test_client(),
        output,
        [
            _prop("active-tab", "data", None),
            _prop("tab-panel-lookup", "children", None),
            _prop("rendered-tabs", "data", None),
            _prop("genres-period", "value", None),
        ],
        [_prop("rediscover-lookup", "data", identity)],
        [_prop("rendered-tabs", "data", ["home"])],
    )
    assert response.status_code == 204


@pytest.mark.parametrize("position", [None, [], {}, True, -1, 999999, "0"])
def test_invalid_rediscover_selection_is_ignored(rediscover_dashboard, position):
    client = rediscover_dashboard.server.test_client()
    response = _update(
        client,
        "rediscover-lookup.data",
        _prop("rediscover-lookup", "data", None),
        [_prop("rediscover-open-lookup", "n_clicks", 1)],
        [
            _prop("rediscover-selected", "data", position),
            _prop("rediscover-min-plays", "value", 1),
            _prop("rediscover-years", "value", 2),
        ],
    )
    assert response.status_code == 204
    detail = _update(
        client,
        "rediscover-detail.children",
        _prop("rediscover-detail", "children", None),
        [
            _prop("rediscover-selected", "data", position),
            _prop("rediscover-min-plays", "value", 1),
            _prop("rediscover-years", "value", 2),
        ],
    )
    assert detail.status_code == 200
    assert "Select a song" in json.dumps(detail.get_json())


@pytest.mark.parametrize("ambiguous_duration", [None, 30000, 1000])
def test_whitespace_identity_resolves_exact_raw_pair(history_dir, ambiguous_duration):
    template = {
        "ts": "2020-01-01T12:00:00Z",
        "ms_played": 30000,
        "conn_country": "GB",
        "master_metadata_track_name": "Padded song",
        "master_metadata_album_artist_name": " Padded artist ",
        "master_metadata_album_album_name": "Album",
    }
    records = [template, template.copy()]
    if ambiguous_duration is not None:
        records.append(
            {
                **template,
                "ms_played": ambiguous_duration,
                "master_metadata_album_artist_name": "Padded artist",
            }
        )
    records.append(
        {
            **template,
            "ts": "2024-01-01T12:00:00Z",
            "master_metadata_track_name": "Recent",
        }
    )
    (history_dir / "Streaming_History_Audio_2024.json").write_text(json.dumps(records))
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    # Track whitespace can occur in supplied pipeline data or older caches.
    for frame_name in ("records", "valid_plays"):
        frame = data[frame_name]
        mask = (frame["artistName"] == " Padded artist ") & (
            frame["trackName"] == "Padded song"
        )
        frame.loc[mask, "trackName"] = " Padded song "

    dashboard = DashboardApp(data)
    client = dashboard.server.test_client()
    listing = _update(
        client,
        "..rediscover-rules.children...rediscover-song-list.children..",
        [
            _prop("rediscover-rules", "children", None),
            _prop("rediscover-song-list", "children", None),
        ],
        [
            _prop("rediscover-min-plays", "value", 1),
            _prop("rediscover-years", "value", 2),
        ],
    ).get_json()
    song = next(
        c
        for c in _components(listing)
        if c["type"] == "Button" and "Padded song" in json.dumps(c)
    )
    position = song["props"]["id"]["index"]
    detail = _update(
        client,
        "rediscover-detail.children",
        _prop("rediscover-detail", "children", None),
        [
            _prop("rediscover-selected", "data", position),
            _prop("rediscover-min-plays", "value", 1),
            _prop("rediscover-years", "value", 2),
        ],
    ).get_json()
    button = next(
        c
        for c in _components(detail)
        if c["props"].get("id") == "rediscover-open-lookup"
    )
    assert button["props"]["disabled"] is False
    opened = _update(
        client,
        "rediscover-lookup.data",
        _prop("rediscover-lookup", "data", None),
        [_prop("rediscover-open-lookup", "n_clicks", 1)],
        [
            _prop("rediscover-selected", "data", position),
            _prop("rediscover-min-plays", "value", 1),
            _prop("rediscover-years", "value", 2),
        ],
    )
    assert opened.status_code == 200
    identity = opened.get_json()["response"]["rediscover-lookup"]["data"]
    assert identity["artist"] == " Padded artist "
    assert identity["track"] == " Padded song "
    assert identity["event"]
    nav_output = next(
        key
        for key, callback in dashboard._app.callback_map.items()
        if {"id": "rediscover-lookup", "property": "data"} in callback["inputs"]
        and "tab-panel-lookup.children" in key
    )
    navigation = _update(
        client,
        nav_output,
        [
            _prop("active-tab", "data", None),
            _prop("tab-panel-lookup", "children", None),
            _prop("rendered-tabs", "data", None),
            _prop("genres-period", "value", None),
        ],
        [_prop("rediscover-lookup", "data", identity)],
        [_prop("rendered-tabs", "data", ["home", "rediscover"])],
    )
    assert navigation.status_code == 200
    layout = navigation.get_json()["response"]["tab-panel-lookup"]["children"]
    search = next(
        c for c in _components(layout) if c["props"].get("id") == "lookup-search"
    )
    key = " Padded artist ||| Padded song "
    assert search["props"]["value"] == key
    assert search["props"]["options"] == [
        {"label": " Padded song  -  Padded artist ", "value": key}
    ]
    profile = _update(
        client,
        "lookup-content.children",
        _prop("lookup-content", "children", None),
        [
            _prop("lookup-type", "value", "song"),
            _prop("lookup-search", "value", key),
            _prop("lookup-compare", "value", None),
            _prop("genres-period", "value", "all"),
            _prop("genres-year", "value", 2024),
            _prop("genres-dates", "start_date", None),
            _prop("genres-dates", "end_date", None),
        ],
    )
    assert profile.status_code == 200
    profile_components = list(_components(profile.get_json()))
    assert any(
        c["type"] == "H3" and c["props"].get("children") == " Padded song "
        for c in profile_components
    )
    assert any(
        c["type"] == "P" and c["props"].get("children") == " Padded artist "
        for c in profile_components
    )


def test_repeated_selection_and_handoff(rediscover_dashboard):
    client = rediscover_dashboard.server.test_client()
    song_id = {"index": 0, "type": "rediscover-song"}
    changed = json.dumps(song_id, separators=(",", ":")) + ".n_clicks"
    for selected, status in [(None, 200), (0, 204), (1, 200)]:
        response = _update(
            client,
            "rediscover-selected.data",
            _prop("rediscover-selected", "data", None),
            [[_prop(song_id, "n_clicks", 2)]],
            [_prop("rediscover-selected", "data", selected)],
            changed=changed,
        )
        assert response.status_code == status

    controls = [
        _prop("rediscover-selected", "data", 0),
        _prop("rediscover-min-plays", "value", 1),
        _prop("rediscover-years", "value", 2),
    ]
    identities = []
    for _ in range(2):
        response = _update(
            client,
            "rediscover-lookup.data",
            _prop("rediscover-lookup", "data", None),
            [_prop("rediscover-open-lookup", "n_clicks", 1)],
            controls,
        )
        assert response.status_code == 200
        identities.append(response.get_json()["response"]["rediscover-lookup"]["data"])
    assert identities[0]["artist"] == identities[1]["artist"]
    assert identities[0]["track"] == identities[1]["track"]
    assert identities[0]["event"] != identities[1]["event"]
