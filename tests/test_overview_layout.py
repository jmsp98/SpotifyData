"""Synthetic checks for the Overview hierarchy and detail controls."""

import json

import pandas as pd
import pytest
from dash import html
from dash.development.base_component import Component

from src.dashboard.app import DashboardApp
from src.dashboard.tabs.overview import OverviewTab
from src.pipeline.period import select_period


def _components(component):
    yield component
    children = getattr(component, "children", None)
    for child in children if isinstance(children, (list, tuple)) else [children]:
        if isinstance(child, Component):
            yield from _components(child)


@pytest.mark.parametrize("year", [None, 2024, 2022])
def test_hierarchy_and_existing_content(pipeline_data, year):
    selected = (
        pipeline_data
        if year is None
        else select_period(pipeline_data, "year", year=year)
    )
    layout = OverviewTab(
        selected, pipeline_data if year is not None else None
    ).get_layout()
    sections = [child for child in layout.children if isinstance(child, html.Section)]
    assert [getattr(section, "aria-labelledby") for section in sections] == [
        "overview-summary-heading",
        "overview-insights-heading",
        "overview-time-heading",
        "overview-details-heading",
        "overview-behaviour-heading",
    ]
    summary = sections[0].children[1]
    assert len(summary.children) == 6
    assert all(
        (column.xs, column.md, column.xl) == (6, 4, 2) for column in summary.children
    )
    components = list(_components(layout))
    text = [
        c.children for c in components if isinstance(getattr(c, "children", None), str)
    ]
    for expected in (
        "Total Listening",
        "Total Plays",
        "Unique Artists",
        "Unique Songs",
        "Unique Albums",
        "Longest Streak",
        "Most Listened Artist",
        "Most Listened Song",
        "Most Listened Album",
        "Imported History Milestones",
        "Listening Over Time",
        "Artist Details",
        "Song Details",
        "Album Details",
        "Daily Listening Behaviour",
        "Weekly Listening Behaviour",
    ):
        assert expected in text
    ids = {c.id for c in components if isinstance(getattr(c, "id", None), str)}
    assert {
        "overview-milestones",
        "overview-artist-detail",
        "overview-song-detail",
        "overview-album-detail",
    } <= ids
    assert sum(isinstance(c, html.Table) for c in _components(sections[3])) == 3
    assert sections[3].children[0].id == "overview-details-heading"
    assert sections[3].children[0].tabIndex == -1
    assert any(
        isinstance(c, html.A) and c.href == "#overview-details-heading"
        for c in _components(sections[1])
    )
    assert sum(c.__class__.__name__ == "Graph" for c in _components(sections[2])) == 1
    assert sum(c.__class__.__name__ == "Graph" for c in _components(sections[4])) >= 2
    if year == 2022:
        assert "No included records in this period." in text


@pytest.mark.parametrize(
    ("name_col", "btn_type", "row", "artist_col", "expected_index"),
    [
        (
            "artistName",
            "overview-artist-btn",
            {"artistName": "Artist A"},
            None,
            "Artist A",
        ),
        (
            "trackName",
            "overview-song-btn",
            {"trackName": "Song", "artistName": "Artist A"},
            "artistName",
            json.dumps(["Song", "Artist A"]),
        ),
        (
            "albumName",
            "overview-album-btn",
            {"albumName": "Album", "artistName": "Artist A"},
            "artistName",
            json.dumps(["Album", "Artist A"]),
        ),
    ],
)
def test_detail_controls_are_native_buttons(
    name_col, btn_type, row, artist_col, expected_index
):
    button = OverviewTab._build_button_row(
        pd.DataFrame([row]), name_col, btn_type, "", artist_col
    ).children[0]
    assert isinstance(button, html.Button)
    assert button.id == {"type": btn_type, "index": expected_index}
    assert button.type == "button"
    assert getattr(button, "aria-pressed") == "false"
    assert getattr(button, "aria-controls") == btn_type.replace("-btn", "-detail")
    group = OverviewTab._build_button_row(
        pd.DataFrame([row]), name_col, btn_type, "Selection group", artist_col
    )
    assert group.role == "group"
    assert getattr(group, "aria-label") == "Selection group"


def test_detail_groups_and_empty_selection_controls(pipeline_data):
    components = list(_components(OverviewTab(pipeline_data).get_layout()))
    labels = {
        getattr(component, "aria-label", None)
        for component in components
        if getattr(component, "role", None) == "group"
    }
    assert {"Top 20 Artists", "Top 20 Songs"} <= labels
    for kind in ("artist", "song", "album"):
        close = next(
            component
            for component in components
            if getattr(component, "id", None) == f"overview-{kind}-close"
        )
        assert close.style["display"] == "none"


def test_empty_period_explains_unavailable_highlights_and_detail_choices(pipeline_data):
    selected = select_period(pipeline_data, "year", year=2022)
    layout = OverviewTab(selected, pipeline_data).get_layout()
    text = [
        c.children
        for c in _components(layout)
        if isinstance(getattr(c, "children", None), str)
    ]
    assert "No qualifying plays in this period." in text
    assert (
        "No eligible album with at least five distinct tracks in this period." in text
    )
    assert "No ranked artists available in this period." in text
    assert "No ranked songs available in this period." in text
    assert "No ranked albums available in this period." in text
    assert not any("N/A -" in item or item.startswith(" - ") for item in text)
    assert any(
        "estimated local dates" in item
        and "otherwise UTC" in item
        and "dates can differ" in item
        for item in text
    )


def test_weekly_chart_uses_day_month_year_in_hover(pipeline_data):
    graph = OverviewTab(pipeline_data)._build_listening_over_time(
        pipeline_data["listeningpattern_daily"]
    )
    assert "%d %B %Y" in graph.figure.data[0].hovertemplate


@pytest.mark.parametrize("track_count", [1, 4, 5])
def test_album_highlight_explains_existing_track_threshold(history_dir, track_count):
    from src.pipeline.runner import RunPipeline

    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[1]
    records = [
        {**template, "master_metadata_track_name": f"Track {index}"}
        for index in range(track_count)
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    layout = OverviewTab(pipeline.get_all_data()).get_layout()
    text = [
        c.children
        for c in _components(layout)
        if isinstance(getattr(c, "children", None), str)
    ]
    assert (
        "No eligible album with at least five distinct tracks in this period." in text
    ) is (track_count < 5)
    assert (
        "Album highlights and rankings require at least five distinct tracks "
        "with qualifying plays in the period." in text
    )
    if track_count == 5:
        assert "Artist A - 5 plays" in text


def test_skip_only_period_has_listening_time_but_no_play_highlights(history_dir):
    from src.pipeline.runner import RunPipeline

    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(records[:1]), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    layout = OverviewTab(pipeline.get_all_data()).get_layout()
    text = [
        c.children
        for c in _components(layout)
        if isinstance(getattr(c, "children", None), str)
    ]
    assert "No included records in this period." not in text
    assert "No qualifying plays in this period." in text
    assert "Sunday 31st December 2023" in text


@pytest.mark.parametrize("kind", ["artist", "song", "album"])
def test_detail_refresh_depends_on_completed_overview_rebuild(pipeline_data, kind):
    dashboard = DashboardApp(pipeline_data)
    callback = dashboard._app.callback_map[f"overview-{kind}-detail.children"]
    assert {"id": "overview-render-generation", "property": "data"} in callback[
        "inputs"
    ]


@pytest.mark.parametrize("kind", ["artist", "song", "album"])
def test_unranked_selected_detail_can_be_closed(pipeline_data, kind):
    selected = {
        "artist": "Mixer",
        "song": json.dumps(["Solo", "Mixer"]),
        "album": json.dumps(["Other", "Mixer"]),
    }[kind]
    layout = OverviewTab(
        select_period(pipeline_data, "year", year=2023), pipeline_data
    ).get_layout(**{f"selected_{kind}": selected})
    components = list(_components(layout))
    assert not any(
        isinstance(getattr(component, "id", None), dict)
        and component.id.get("type") == f"overview-{kind}-btn"
        and component.id.get("index") == selected
        for component in components
    )
    close = next(
        component
        for component in components
        if getattr(component, "id", None) == f"overview-{kind}-close"
    )
    assert isinstance(close, html.Button)
    assert close.children == f"Close {kind} details"
    assert close.style.get("display") != "none"
    detail = next(
        component
        for component in components
        if getattr(component, "id", None) == f"overview-{kind}-detail"
    )
    assert getattr(detail, "aria-live") == "polite"
    dashboard = DashboardApp(pipeline_data)
    pattern = json.dumps(
        {"index": ["ALL"], "type": f"overview-{kind}-btn"},
        separators=(",", ":"),
        sort_keys=True,
    )
    output = f"overview-selected-{kind}"
    response = dashboard.server.test_client().post(
        "/_dash-update-component",
        json={
            "output": f"{output}.data",
            "outputs": {"id": output, "property": "data"},
            "inputs": [
                {"id": pattern, "property": "n_clicks", "value": []},
                {"id": f"overview-{kind}-close", "property": "n_clicks", "value": 1},
            ],
            "state": [{"id": output, "property": "data", "value": selected}],
            "changedPropIds": [f"overview-{kind}-close.n_clicks"],
        },
    )
    assert response.status_code == 200
    assert response.get_json()["response"][output]["data"] is None
    cleared = dashboard.server.test_client().post(
        "/_dash-update-component",
        json={
            "output": f"overview-{kind}-detail.children",
            "outputs": {"id": f"overview-{kind}-detail", "property": "children"},
            "inputs": [
                {"id": output, "property": "data", "value": None},
                {
                    "id": "overview-render-generation",
                    "property": "data",
                    "value": {"id": "test", "period": ["year", 2023, None, None]},
                },
            ],
            "state": [],
            "changedPropIds": [f"{output}.data"],
        },
    )
    assert cleared.status_code == 200
    assert (
        cleared.get_json()["response"][f"overview-{kind}-detail"]["children"]["props"][
            "children"
        ]
        is None
    )


@pytest.mark.parametrize("kind", ["artist", "song", "album"])
def test_selected_detail_outside_top_twenty_remains_closable(history_dir, kind):
    from src.pipeline.runner import RunPipeline

    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[3]
    records = []
    for year in (2023, 2024):
        for track in range(5):
            records.append(
                {
                    **template,
                    "ts": f"{year}-01-01T12:00:00Z",
                    "master_metadata_track_name": f"Target {track}",
                    "master_metadata_album_artist_name": "Target Artist",
                    "master_metadata_album_album_name": "Target Album",
                }
            )
    for index in range(20):
        for repeat in range(2):
            for track in range(5):
                records.append(
                    {
                        **template,
                        "ts": "2024-01-02T12:00:00Z",
                        "master_metadata_track_name": f"Song {index} {track}",
                        "master_metadata_album_artist_name": f"Artist {index}",
                        "master_metadata_album_album_name": f"Album {index}",
                    }
                )
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    selected = {
        "artist": "Target Artist",
        "song": json.dumps(["Target 0", "Target Artist"]),
        "album": json.dumps(["Target Album", "Target Artist"]),
    }[kind]
    for year, present in ((2023, True), (2024, False)):
        layout = OverviewTab(select_period(data, "year", year=year), data).get_layout(
            **{f"selected_{kind}": selected}
        )
        components = list(_components(layout))
        buttons = [
            component
            for component in components
            if isinstance(getattr(component, "id", None), dict)
            and component.id.get("type") == f"overview-{kind}-btn"
        ]
        assert any(button.id["index"] == selected for button in buttons) is present
        if not present:
            assert len(buttons) == 20
        close = next(
            component
            for component in components
            if getattr(component, "id", None) == f"overview-{kind}-close"
        )
        assert close.style.get("display") != "none"
        dashboard = DashboardApp(data)
        detail = dashboard.server.test_client().post(
            "/_dash-update-component",
            json={
                "output": f"overview-{kind}-detail.children",
                "outputs": {"id": f"overview-{kind}-detail", "property": "children"},
                "inputs": [
                    {
                        "id": f"overview-selected-{kind}",
                        "property": "data",
                        "value": selected,
                    },
                    {
                        "id": "overview-render-generation",
                        "property": "data",
                        "value": {"id": "test", "period": ["year", year, None, None]},
                    },
                ],
                "state": [],
                "changedPropIds": ["overview-render-generation.data"],
            },
        )
        assert detail.status_code == 200
        assert "Target" in detail.get_data(as_text=True)


@pytest.mark.parametrize("kind", ["artist", "song", "album"])
def test_rebuilt_buttons_refresh_retained_selection(history_dir, kind):
    from src.pipeline.runner import RunPipeline

    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records.extend(
        {**records[3], "master_metadata_track_name": f"Extra {index}"}
        for index in range(4)
    )
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    dashboard = DashboardApp(data)
    button_type = f"overview-{kind}-btn"
    selected = {
        "artist": "Mixer",
        "song": json.dumps(["Solo", "Mixer"]),
        "album": json.dumps(["Other", "Mixer"]),
    }[kind]
    output = next(
        key
        for key in dashboard._app.callback_map
        if button_type in key and "aria-pressed" in key
    )
    shell = OverviewTab(data).get_shell()
    assert {f"overview-selected-{item}" for item in ("artist", "song", "album")} <= {
        getattr(component, "id", None) for component in _components(shell)
    }
    pattern = json.dumps(
        {"index": ["ALL"], "type": button_type}, separators=(",", ":"), sort_keys=True
    )
    callback = dashboard._app.callback_map[output]
    assert {"id": "overview-render-generation", "property": "data"} in callback[
        "inputs"
    ]

    def json_components(component):
        if isinstance(component, dict):
            if "type" in component and "props" in component:
                yield component
            for value in component.values():
                yield from json_components(value)
        elif isinstance(component, list):
            for value in component:
                yield from json_components(value)

    generations = []
    for year in (2024, 2024, 2023, 2024):
        rebuild = dashboard.server.test_client().post(
            "/_dash-update-component",
            json={
                "output": "overview-content.children",
                "outputs": {"id": "overview-content", "property": "children"},
                "inputs": [
                    {"id": "genres-period", "property": "value", "value": "year"},
                    {"id": "genres-year", "property": "value", "value": year},
                    {"id": "genres-dates", "property": "start_date", "value": None},
                    {"id": "genres-dates", "property": "end_date", "value": None},
                ],
                "state": [
                    {
                        "id": f"overview-selected-{item}",
                        "property": "data",
                        "value": selected if item == kind else None,
                    }
                    for item in ("artist", "song", "album")
                ],
                "changedPropIds": ["genres-year.value"],
            },
        )
        assert rebuild.status_code == 200
        components = list(
            json_components(
                rebuild.get_json()["response"]["overview-content"]["children"]
            )
        )
        generation = next(
            component["props"]["data"]
            for component in components
            if component["props"].get("id") == "overview-render-generation"
        )
        generations.append(generation["id"])
        buttons = [
            component["props"]
            for component in components
            if isinstance(component["props"].get("id"), dict)
            and component["props"]["id"].get("type") == button_type
        ]
        ids = [button["id"] for button in buttons]
        assert [button["aria-pressed"] for button in buttons] == [
            "true" if bid["index"] == selected else "false" for bid in ids
        ]
        assert [button["style"]["backgroundColor"] for button in buttons] == [
            "#22D3EE" if bid["index"] == selected else "#1E242E" for bid in ids
        ]
        response = dashboard.server.test_client().post(
            "/_dash-update-component",
            json={
                "output": output,
                "outputs": [
                    {
                        "id": {"index": ["ALL"], "type": button_type},
                        "property": "style",
                    },
                    {
                        "id": {"index": ["ALL"], "type": button_type},
                        "property": "aria-pressed",
                    },
                    {"id": f"overview-{kind}-close", "property": "style"},
                ],
                "inputs": [
                    {
                        "id": f"overview-selected-{kind}",
                        "property": "data",
                        "value": selected,
                    },
                    {
                        "id": "overview-render-generation",
                        "property": "data",
                        "value": generation,
                    },
                ],
                "state": [{"id": pattern, "property": "id", "value": ids}],
                "changedPropIds": ["overview-render-generation.data"],
            },
        )
        assert response.status_code == 200
        result = response.get_json()["response"][pattern]
        assert result["aria-pressed"] == [
            "true" if bid["index"] == selected else "false" for bid in ids
        ]
        assert [style["backgroundColor"] for style in result["style"]] == [
            "#22D3EE" if bid["index"] == selected else "#1E242E" for bid in ids
        ]
        assert (selected in [bid["index"] for bid in ids]) == (year == 2024)
        if year == 2024:
            detail = dashboard.server.test_client().post(
                "/_dash-update-component",
                json={
                    "output": f"overview-{kind}-detail.children",
                    "outputs": {
                        "id": f"overview-{kind}-detail",
                        "property": "children",
                    },
                    "inputs": [
                        {
                            "id": f"overview-selected-{kind}",
                            "property": "data",
                            "value": selected,
                        },
                        {
                            "id": "overview-render-generation",
                            "property": "data",
                            "value": generation,
                        },
                    ],
                    "state": [],
                    "changedPropIds": ["overview-render-generation.data"],
                },
            )
            assert detail.status_code == 200
            assert {"artist": "Mixer", "song": "Solo", "album": "Other"}[
                kind
            ] in detail.get_data(as_text=True)
    assert len(set(generations)) == len(generations)


@pytest.mark.parametrize("kind", ["artist", "song", "album"])
def test_detail_button_selection_state_callback(pipeline_data, kind):
    dashboard = DashboardApp(pipeline_data)
    button_type = f"overview-{kind}-btn"
    output = next(
        key
        for key in dashboard._app.callback_map
        if f"{button_type}" in key and "aria-pressed" in key
    )
    ids = [
        {"type": button_type, "index": "first"},
        {"type": button_type, "index": "second"},
    ]
    pattern = json.dumps(
        {"index": ["ALL"], "type": button_type}, separators=(",", ":"), sort_keys=True
    )
    response = dashboard.server.test_client().post(
        "/_dash-update-component",
        json={
            "output": output,
            "outputs": [
                {"id": {"index": ["ALL"], "type": button_type}, "property": "style"},
                {
                    "id": {"index": ["ALL"], "type": button_type},
                    "property": "aria-pressed",
                },
                {"id": f"overview-{kind}-close", "property": "style"},
            ],
            "inputs": [
                {
                    "id": f"overview-selected-{kind}",
                    "property": "data",
                    "value": "second",
                },
                {
                    "id": "overview-render-generation",
                    "property": "data",
                    "value": "generation",
                },
            ],
            "state": [{"id": pattern, "property": "id", "value": ids}],
            "changedPropIds": [f"overview-selected-{kind}.data"],
        },
    )
    assert response.status_code == 200
    assert response.get_json()["response"][pattern]["aria-pressed"] == ["false", "true"]
    assert response.get_json()["response"][f"overview-{kind}-close"]["style"] == {}


@pytest.mark.parametrize("kind", ["artist", "song", "album"])
@pytest.mark.parametrize("current, expected", [(None, "second"), ("second", None)])
def test_detail_button_toggle_callback(pipeline_data, kind, current, expected):
    dashboard = DashboardApp(pipeline_data)
    button_type = f"overview-{kind}-btn"
    pattern = json.dumps(
        {"index": ["ALL"], "type": button_type}, separators=(",", ":"), sort_keys=True
    )
    clicked = json.dumps(
        {"index": "second", "type": button_type}, separators=(",", ":"), sort_keys=True
    )
    output = f"overview-selected-{kind}"
    response = dashboard.server.test_client().post(
        "/_dash-update-component",
        json={
            "output": f"{output}.data",
            "outputs": {"id": output, "property": "data"},
            "inputs": [
                {"id": pattern, "property": "n_clicks", "value": [0, 1]},
                {"id": f"overview-{kind}-close", "property": "n_clicks", "value": 0},
            ],
            "state": [{"id": output, "property": "data", "value": current}],
            "changedPropIds": [f"{clicked}.n_clicks"],
        },
    )
    assert response.status_code == 200
    assert response.get_json()["response"][output]["data"] == expected
