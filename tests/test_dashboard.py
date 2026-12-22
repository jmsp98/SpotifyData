"""Exercise dashboard output without a browser or external services."""

import base64
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from dash import Dash, html
from dash.development.base_component import Component
from plotly.utils import PlotlyJSONEncoder

from src.dashboard.app import DashboardApp
from src.dashboard.tabs.albums import AlbumsTab
from src.dashboard.tabs.artists import ArtistsTab
from src.dashboard.tabs.lookup import LookupTab
from src.dashboard.tabs.music_in_full import YourMusicInFullTab
from src.dashboard.tabs.overview import OverviewTab
from src.dashboard.tabs.songs import SongsTab
from src.dashboard.theme import ACCENT, BLACK, CARD_BG, CARD_BORDER, TEXT_SECONDARY
from src.dashboard.year_controls import (
    create_year_buttons,
    create_year_panels,
    register_year_controls,
)
from src.pipeline.runner import RunPipeline


def _components(component: Component) -> list[Component]:
    """Collect components in a layout tree for assertions on rendered output."""
    result = [component]
    children = getattr(component, "children", None)
    if not isinstance(children, (list, tuple)):
        children = [children]
    for child in children:
        if isinstance(child, Component):
            result.extend(_components(child))
    return result


def test_songs_layout_displays_rankings_and_year_controls(pipeline_data: dict) -> None:
    """The synthetic songs appear alongside initially hidden yearly tables."""
    layout = SongsTab(pipeline_data).get_layout()
    components = _components(layout)
    text = [
        c.children for c in components if isinstance(getattr(c, "children", None), str)
    ]
    assert "All-Time Top 10 Songs" in text
    assert "Duet (feat. Guest)" in text
    assert "Artist A" in text
    panels = [
        c
        for c in components
        if isinstance(getattr(c, "id", None), dict)
        and c.id.get("type") == "songs-year-panel"
    ]
    assert {panel.id["index"] for panel in panels} == {2023, 2024}
    assert all(panel.style["display"] == "none" for panel in panels)
    json.dumps(layout, cls=PlotlyJSONEncoder)


def test_album_layout_explains_when_no_albums_qualify(pipeline_data: dict) -> None:
    """Albums with fewer than five distinct tracks show the empty state."""
    layout = html.Div(AlbumsTab(pipeline_data)._build_results())
    assert "No albums qualify for the rankings." in [
        c.children
        for c in _components(layout)
        if isinstance(getattr(c, "children", None), str)
    ]


def test_album_layout_reports_no_album_play_data(pipeline_data: dict) -> None:
    data = {**pipeline_data, "plays_per_album": pd.DataFrame()}
    layout = html.Div(AlbumsTab(data)._build_results())
    text = [
        c.children
        for c in _components(layout)
        if isinstance(getattr(c, "children", None), str)
    ]
    assert "No album play data available." in text
    assert "No albums qualify for the rankings." not in text
    assert any("at least five different track names" in item for item in text)


def test_album_layout_shows_qualifying_albums_by_artist(history_dir: Path) -> None:
    """Two qualifying albums with the same title remain distinct in the ranking."""
    history_file = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(history_file.read_text(encoding="utf-8"))
    for artist in ("Artist A", "Artist B"):
        for track in range(1, 5):
            records.append(
                {
                    "ts": f"2024-02-0{track}T12:00:00Z",
                    "ms_played": 60000,
                    "conn_country": "ZZ",
                    "master_metadata_track_name": f"Track {track}",
                    "master_metadata_album_artist_name": artist,
                    "master_metadata_album_album_name": "Shared",
                }
            )
    history_file.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    layout = html.Div(AlbumsTab(pipeline.get_all_data())._build_results())
    rows = [
        [
            (
                cell.children.children
                if isinstance(cell.children, html.Button)
                else cell.children
            )
            for cell in row.children
        ]
        for row in _components(layout)
        if isinstance(row, html.Tr)
        and isinstance(row.children, list)
        and all(isinstance(cell, html.Td) for cell in row.children)
    ]
    album_artists = {
        (row[1], row[2]) for row in rows if len(row) >= 3 and row[1] == "Shared"
    }
    assert album_artists == {("Shared", "Artist A"), ("Shared", "Artist B")}


def test_overview_album_buttons_distinguish_same_title(history_dir: Path) -> None:
    """Same-title albums have separately selectable overview buttons."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    for artist in ("Artist A", "Artist B"):
        for track in range(5):
            records.append(
                {
                    **records[2],
                    "master_metadata_album_artist_name": artist,
                    "master_metadata_track_name": f"{artist} track {track}",
                }
            )
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    buttons = [
        c
        for c in _components(OverviewTab(pipeline.get_all_data()).get_layout())
        if isinstance(getattr(c, "id", None), dict)
        and c.id.get("type") == "overview-album-btn"
    ]
    shared = [button for button in buttons if button.children.startswith("Shared - ")]
    assert len(shared) == 2
    assert shared[0].id != shared[1].id


@pytest.fixture
def same_title_data(history_dir: Path) -> dict:
    """Build qualifying albums with deliberately awkward names and distinct songs."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[2]
    records = []
    for artist, album, song_prefix in (
        ('A - "雪"', 'Shared - ["x"] \\', "Alpha"),
        ('B \\ "雪"', 'Shared - ["x"] \\', "Beta"),
        ("Artist C", "Different", "Gamma"),
    ):
        for track in range(5):
            records.append(
                {
                    **template,
                    "ts": f"2024-02-0{track + 1}T12:00:00Z",
                    "master_metadata_album_artist_name": artist,
                    "master_metadata_album_album_name": album,
                    "master_metadata_track_name": f"{song_prefix} {track}",
                }
            )
    records.append({**records[0], "ts": "2023-02-01T12:00:00Z"})
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    return pipeline.get_all_data()


@pytest.mark.parametrize(
    ("name", "tab_class"),
    [("artists", ArtistsTab), ("songs", SongsTab), ("albums", AlbumsTab)],
)
def test_year_controls_preserve_layout_and_exclusive_selection(
    same_title_data: dict, name: str, tab_class: type
) -> None:
    """Year buttons keep their layout and clicking again does not close a panel."""
    tab = tab_class(same_title_data)
    layout = html.Div(tab._build_results()) if name == "albums" else tab.get_layout()
    components = _components(layout)
    container = next(
        c for c in components if getattr(c, "id", None) == f"{name}-year-container"
    )
    buttons = next(
        c
        for c in components
        if isinstance(c, html.Div)
        and any(
            isinstance(child, html.Button)
            and isinstance(child.id, dict)
            and child.id.get("type") == f"{name}-year-btn"
            for child in c.children or []
        )
    )
    assert buttons.style == {
        "display": "flex",
        "flexWrap": "wrap",
        "marginBottom": "16px",
        "marginTop": "8px",
    }
    assert buttons.role == "group"
    assert getattr(buttons, "aria-label") == f"{name.capitalize()} rankings by year"
    base_style = {
        "padding": "8px 16px",
        "border": f"1px solid {CARD_BORDER}",
        "borderRadius": "6px",
        "cursor": "pointer",
        "fontSize": "14px",
        "fontWeight": "600",
        "marginRight": "8px",
        "marginBottom": "8px",
        "backgroundColor": CARD_BG,
        "color": TEXT_SECONDARY,
    }
    active_style = {
        **base_style,
        "backgroundColor": ACCENT,
        "color": BLACK,
        "border": f"1px solid {ACCENT}",
    }
    years = [2023, 2024]
    assert [(b.children, b.id, b.n_clicks, b.style) for b in buttons.children] == [
        (str(year), {"type": f"{name}-year-btn", "index": year}, 0, base_style)
        for year in years
    ]
    assert all(b.type == "button" for b in buttons.children)
    assert all(getattr(b, "aria-pressed") == "false" for b in buttons.children)
    assert container.id == f"{name}-year-container"
    assert [(p.id, p.style) for p in container.children] == [
        ({"type": f"{name}-year-panel", "index": year}, {"display": "none"})
        for year in years
    ]

    def id_string(kind: str, year: int) -> str:
        return json.dumps(
            {"type": f"{name}-year-{kind}", "index": year},
            sort_keys=True,
            separators=(",", ":"),
        )

    def pattern(kind: str) -> str:
        return json.dumps(
            {"index": ["ALL"], "type": f"{name}-year-{kind}"},
            separators=(",", ":"),
            sort_keys=True,
        )

    outputs = [
        [
            {"id": {"type": f"{name}-year-{kind}", "index": year}, "property": "style"}
            for year in years
        ]
        for kind in ("panel", "btn")
    ]
    outputs.append(
        [
            {
                "id": {"type": f"{name}-year-btn", "index": year},
                "property": "aria-pressed",
            }
            for year in years
        ]
    )
    output = (
        f"..{pattern('panel')}.style...{pattern('btn')}.style..."
        f"{pattern('btn')}.aria-pressed.."
    )
    client = DashboardApp(same_title_data).server.test_client()
    for selected, counts in [
        (2023, [1, 0]),
        (2024, [1, 1]),
        (2024, [1, 2]),
        (2023, [2, 2]),
    ]:
        response = client.post(
            "/_dash-update-component",
            json={
                "output": output,
                "outputs": outputs,
                "inputs": [
                    {"id": pattern("btn"), "property": "n_clicks", "value": counts}
                ],
                "state": [
                    {
                        "id": pattern(kind),
                        "property": "id",
                        "value": [
                            {"type": f"{name}-year-{kind}", "index": year}
                            for year in years
                        ],
                    }
                    for kind in ("panel", "btn")
                ],
                "changedPropIds": [f"{id_string('btn', selected)}.n_clicks"],
            },
        )
        assert response.status_code == 200
        result = response.get_json()["response"]
        for year in years:
            assert result[id_string("panel", year)]["style"] == {
                "display": "block" if year == selected else "none"
            }
            assert result[id_string("btn", year)]["style"] == (
                active_style if year == selected else base_style
            )
            assert result[id_string("btn", year)]["aria-pressed"] == (
                "true" if year == selected else "false"
            )


@pytest.mark.parametrize("name", ["artists", "songs", "albums"])
def test_empty_year_controls_have_no_buttons_or_panels(name: str) -> None:
    """No year means no table is built and no selection update is emitted."""

    def unexpected_table(year: int) -> html.Div:
        pytest.fail(f"Unexpected table for {year}")

    buttons = create_year_buttons([], name)
    panels = create_year_panels([], name, unexpected_table)
    assert buttons.children == []
    assert panels.children == []
    app = Dash(__name__)
    app.layout = html.Div([buttons, panels])
    register_year_controls(app, name)

    def pattern(kind: str) -> str:
        return json.dumps(
            {"index": ["ALL"], "type": f"{name}-year-{kind}"},
            separators=(",", ":"),
            sort_keys=True,
        )

    response = app.server.test_client().post(
        "/_dash-update-component",
        json={
            "output": (
                f"..{pattern('panel')}.style...{pattern('btn')}.style..."
                f"{pattern('btn')}.aria-pressed.."
            ),
            "outputs": [[], [], []],
            "inputs": [{"id": pattern("btn"), "property": "n_clicks", "value": []}],
            "state": [
                {"id": pattern(kind), "property": "id", "value": []}
                for kind in ("panel", "btn")
            ],
            "changedPropIds": [],
        },
    )
    assert response.status_code == 204


def _json_components(node: object) -> list[dict]:
    """Collect serialised Dash components from a callback response."""
    if isinstance(node, dict):
        return ([node] if "type" in node and "props" in node else []) + [
            child for value in node.values() for child in _json_components(value)
        ]
    if isinstance(node, list):
        return [child for value in node for child in _json_components(value)]
    return []


@pytest.mark.parametrize("tab", ["overview", "music-in-full"])
def test_album_selection_preserves_identity_in_details(
    same_title_data: dict, tab: str
) -> None:
    """Rendered buttons select only their album in lists and chart figures."""
    app = DashboardApp(same_title_data)
    client = app.server.test_client()
    assert client.get("/_dash-layout").status_code == 200
    if tab == "overview":
        layout = json.loads(
            json.dumps(OverviewTab(same_title_data).get_layout(), cls=PlotlyJSONEncoder)
        )
    else:
        layout = _year_comparison_response(same_title_data, 2024)
    buttons = [
        component["props"]
        for component in _json_components(layout)
        if isinstance(component["props"].get("id"), dict)
        and component["props"]["id"].get("type") == f"{tab}-album-btn"
    ]
    assert len(buttons) == 3
    assert len({button["id"]["index"] for button in buttons}) == 3
    for artist, album, prefix in (
        ('A - "雪"', 'Shared - ["x"] \\', "Alpha"),
        ('B \\ "雪"', 'Shared - ["x"] \\', "Beta"),
        ("Artist C", "Different", "Gamma"),
    ):
        button = next(b for b in buttons if b["children"] == f"{album} - {artist}")
        clicked_id = json.dumps(button["id"], sort_keys=True, separators=(",", ":"))
        pattern_id = json.dumps(
            {"index": ["ALL"], "type": f"{tab}-album-btn"},
            sort_keys=True,
            separators=(",", ":"),
        )
        response = client.post(
            "/_dash-update-component",
            json={
                "output": f"{tab}-selected-album.data",
                "outputs": {"id": f"{tab}-selected-album", "property": "data"},
                "inputs": [
                    {"id": pattern_id, "property": "n_clicks", "value": [1, 0, 0]}
                ]
                + (
                    [{"id": "overview-album-close", "property": "n_clicks", "value": 0}]
                    if tab == "overview"
                    else []
                ),
                "state": [
                    {"id": f"{tab}-selected-album", "property": "data", "value": None}
                ],
                "changedPropIds": [f"{clicked_id}.n_clicks"],
            },
        )
        assert response.status_code == 200
        selected = response.get_json()["response"][f"{tab}-selected-album"]["data"]
        assert selected == button["id"]["index"]
        toggle_off = client.post(
            "/_dash-update-component",
            json={
                "output": f"{tab}-selected-album.data",
                "outputs": {"id": f"{tab}-selected-album", "property": "data"},
                "inputs": [
                    {"id": pattern_id, "property": "n_clicks", "value": [2, 0, 0]}
                ]
                + (
                    [{"id": "overview-album-close", "property": "n_clicks", "value": 0}]
                    if tab == "overview"
                    else []
                ),
                "state": [
                    {
                        "id": f"{tab}-selected-album",
                        "property": "data",
                        "value": selected,
                    }
                ],
                "changedPropIds": [f"{clicked_id}.n_clicks"],
            },
        )
        assert toggle_off.status_code == 200
        assert (
            toggle_off.get_json()["response"][f"{tab}-selected-album"]["data"] is None
        )
        inputs = [
            {"id": f"{tab}-selected-album", "property": "data", "value": selected}
        ]
        if tab == "music-in-full":
            inputs.append(
                {"id": "music-in-full-current-year", "property": "data", "value": 2024}
            )
        else:
            inputs.append(
                {
                    "id": "overview-render-generation",
                    "property": "data",
                    "value": {"id": "test", "period": ["all", None, None, None]},
                }
            )
        response = client.post(
            "/_dash-update-component",
            json={
                "output": f"{tab}-album-detail.children",
                "outputs": {"id": f"{tab}-album-detail", "property": "children"},
                "inputs": inputs,
                "state": [],
                "changedPropIds": [f"{tab}-selected-album.data"],
            },
        )
        assert response.status_code == 200
        detail = response.get_json()["response"][f"{tab}-album-detail"]["children"]
        components = _json_components(detail)
        assert any(
            c["props"].get("children") == f"Top songs from {album} - {artist}:"
            for c in components
        )
        song_items = [c["props"]["children"] for c in components if c["type"] == "Li"]
        assert len(song_items) == 3
        assert all(item.startswith(prefix) for item in song_items)
        figure = next(c["props"]["figure"] for c in components if c["type"] == "Graph")
        assert {trace["name"] for trace in figure["data"]} == {
            f"{prefix} {i}" for i in range(5)
        }
        assert sum(sum(trace["y"]) for trace in figure["data"]) == (
            6 if tab == "overview" and prefix == "Alpha" else 5
        )

        if tab == "music-in-full" and prefix == "Beta":
            inputs[1]["value"] = 2023
            response = client.post(
                "/_dash-update-component",
                json={
                    "output": f"{tab}-album-detail.children",
                    "outputs": {"id": f"{tab}-album-detail", "property": "children"},
                    "inputs": inputs,
                    "state": [],
                    "changedPropIds": ["music-in-full-current-year.data"],
                },
            )
            assert response.status_code == 200
            detail = response.get_json()["response"][f"{tab}-album-detail"]["children"]
            assert any(
                c["props"].get("children") == f"No data for {album} - {artist} in 2023"
                for c in _json_components(detail)
            )


def _overview_all_time_inputs():
    return [
        {
            "id": "overview-render-generation",
            "property": "data",
            "value": {"id": "test", "period": ["all", None, None, None]},
        },
    ]


def test_unique_album_cards_count_artist_title_pairs(same_title_data: dict) -> None:
    """Overview and both yearly comparison modes count same-title albums separately."""
    layout = json.loads(
        json.dumps(OverviewTab(same_title_data).get_layout(), cls=PlotlyJSONEncoder)
    )
    cards = [c for c in _json_components(layout) if c["type"] == "Card"]
    album_card = next(c for c in cards if "Unique Albums" in json.dumps(c))
    assert any(c["props"].get("children") == "3" for c in _json_components(album_card))
    for compare, delta in (("avg", "+50% vs avg"), (2023, "+200% vs 2023")):
        result = _year_comparison_response(same_title_data, 2024, compare)
        cards = [c for c in _json_components(result) if c["type"] == "Card"]
        album_card = next(c for c in cards if "Unique Albums" in json.dumps(c))
        assert any(
            c["props"].get("children") == "3" for c in _json_components(album_card)
        )
        assert delta in json.dumps(album_card)


def test_overview_layout_contains_summary_and_synthetic_rankings(
    pipeline_data: dict,
) -> None:
    """The overview builds summary cards and rankings from pipeline results."""
    layout = OverviewTab(pipeline_data).get_layout()
    text = [
        c.children
        for c in _components(layout)
        if isinstance(getattr(c, "children", None), str)
    ]
    assert "Total Listening" in text
    assert "Total Plays" in text
    assert "Duet (feat. Guest)" in text
    json.dumps(layout, cls=PlotlyJSONEncoder)


def test_dashboard_serves_home_layout(pipeline_data: dict) -> None:
    """The Dash server builds its initial layout without making network requests."""
    client = DashboardApp(pipeline_data).server.test_client()
    response = client.get("/_dash-layout")
    assert response.status_code == 200
    assert b"Listening History Dashboard" in response.data
    assert b"tab-panel-overview" in response.data
    assert b"Podcast and audiobook records without a song, and video," in response.data
    assert b"are excluded from this dashboard" in response.data


def test_non_music_only_export_still_shows_home(history_dir: Path) -> None:
    """The exclusion notice is visible even if the export has no music metadata."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    path.write_text(
        json.dumps(
            [
                {
                    "ts": "2024-01-01T01:00:00Z",
                    "ms_played": 60000,
                    "episode_name": "Episode",
                }
            ]
        ),
        encoding="utf-8",
    )
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    response = (
        DashboardApp(pipeline.get_all_data()).server.test_client().get("/_dash-layout")
    )
    assert response.status_code == 200
    assert b"Podcast and audiobook records without a song, and video," in response.data
    assert b"are excluded from this dashboard" in response.data


@pytest.mark.parametrize("search_type", ["artist", "song"])
def test_lookup_offers_real_comparisons_not_misleading_averages(
    pipeline_data: dict, search_type: str
) -> None:
    """Lookup offers actual artists or songs, not a fabricated baseline."""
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
                {"id": "lookup-type", "property": "value", "value": search_type},
                {"id": "genres-period", "property": "value", "value": "all"},
                {"id": "genres-year", "property": "value", "value": 2024},
                {"id": "genres-dates", "property": "start_date", "value": None},
                {"id": "genres-dates", "property": "end_date", "value": None},
            ],
            "state": [{"id": "lookup-search", "property": "value", "value": None}],
            "changedPropIds": ["lookup-type.value"],
        },
    )
    assert response.status_code == 200
    options = response.get_json()["response"]["lookup-compare"]["options"]
    assert options
    assert all(option["value"] != "__average__" for option in options)


@pytest.mark.parametrize(
    ("search_type", "selected", "comparison", "expected"),
    [
        ("artist", "Artist A", "Artist B", "Artist B"),
        ("song", "Artist A|||Duet (feat. Guest)", "Mixer|||Solo", "Solo"),
    ],
)
def test_lookup_direct_comparison_renders_both_series(
    pipeline_data: dict, search_type: str, selected: str, comparison: str, expected: str
) -> None:
    """Removing the baseline leaves the actual item comparison intact."""
    response = (
        DashboardApp(pipeline_data)
        .server.test_client()
        .post(
            "/_dash-update-component",
            json={
                "output": "lookup-content.children",
                "outputs": {"id": "lookup-content", "property": "children"},
                "inputs": [
                    {"id": "lookup-type", "property": "value", "value": search_type},
                    {"id": "lookup-search", "property": "value", "value": selected},
                    {"id": "lookup-compare", "property": "value", "value": comparison},
                    {"id": "genres-period", "property": "value", "value": "all"},
                    {"id": "genres-year", "property": "value", "value": 2024},
                    {"id": "genres-dates", "property": "start_date", "value": None},
                    {"id": "genres-dates", "property": "end_date", "value": None},
                ],
                "state": [],
                "changedPropIds": ["lookup-compare.value"],
            },
        )
    )
    assert response.status_code == 200
    figures = [
        c["props"]["figure"]
        for c in _json_components(response.get_json())
        if c["type"] == "Graph"
    ]
    assert expected in [trace["name"] for trace in figures[0]["data"]]
    assert expected in [trace["name"] for trace in figures[2]["data"]]
    assert not figures[0]["layout"].get("shapes")


@pytest.mark.parametrize("tab", ["overview", "music-in-full"])
def test_artist_detail_groups_threshold_inclusively(
    history_dir: Path, tab: str
) -> None:
    """Both periods group songs with five plays, but not six, into Other."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[2]
    records = [
        {**template, "master_metadata_track_name": song}
        for song, count in (("Five", 5), ("Six", 6))
        for _ in range(count)
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()
    inputs = [{"id": f"{tab}-selected-artist", "property": "data", "value": "Artist B"}]
    if tab == "music-in-full":
        inputs.append(
            {"id": "music-in-full-current-year", "property": "data", "value": 2024}
        )
    else:
        inputs.extend(_overview_all_time_inputs())
    response = client.post(
        "/_dash-update-component",
        json={
            "output": f"{tab}-artist-detail.children",
            "outputs": {"id": f"{tab}-artist-detail", "property": "children"},
            "inputs": inputs,
            "state": [],
            "changedPropIds": [f"{tab}-selected-artist.data"],
        },
    )
    assert response.status_code == 200
    figure = next(
        c["props"]["figure"]
        for c in _json_components(response.get_json())
        if c["type"] == "Graph"
    )
    traces = {trace["name"]: sum(trace["y"]) for trace in figure["data"]}
    assert traces == {"Six": 6, "Other": 5}


@pytest.mark.parametrize("tab", ["overview", "music-in-full"])
def test_artist_other_threshold_uses_selected_period(
    history_dir: Path, tab: str
) -> None:
    """The two-percent threshold uses all-time or selected-year plays respectively."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[2]
    records = [
        {
            **template,
            "ts": f"{year}-01-01T01:00:00Z",
            "master_metadata_track_name": song,
        }
        for year, song, count in (
            (2023, "Main", 100),
            (2024, "Main", 290),
            (2024, "Boundary", 8),
            (2024, "Above", 9),
        )
        for _ in range(count)
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    inputs = [{"id": f"{tab}-selected-artist", "property": "data", "value": "Artist B"}]
    if tab == "music-in-full":
        inputs.append(
            {"id": "music-in-full-current-year", "property": "data", "value": 2024}
        )
    else:
        inputs.extend(_overview_all_time_inputs())
    response = (
        DashboardApp(pipeline.get_all_data())
        .server.test_client()
        .post(
            "/_dash-update-component",
            json={
                "output": f"{tab}-artist-detail.children",
                "outputs": {"id": f"{tab}-artist-detail", "property": "children"},
                "inputs": inputs,
                "state": [],
                "changedPropIds": [f"{tab}-selected-artist.data"],
            },
        )
    )
    assert response.status_code == 200
    figure = next(
        c["props"]["figure"]
        for c in _json_components(response.get_json())
        if c["type"] == "Graph"
    )
    traces = {trace["name"]: sum(trace["y"]) for trace in figure["data"]}
    assert traces == (
        {"Main": 390, "Above": 9, "Other": 8}
        if tab == "overview"
        else {"Main": 290, "Above": 9, "Boundary": 8}
    )


def test_lookup_and_discovery_use_documented_groupings(history_dir: Path) -> None:
    """Lookup keeps eight songs; discovery groups only all-time singletons."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[2]
    records = [
        {**template, "master_metadata_track_name": f"Song {index}"}
        for index in range(9)
        for _ in range(2 if index < 8 else 1)
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "lookup-content.children",
            "outputs": {"id": "lookup-content", "property": "children"},
            "inputs": [
                {"id": "lookup-type", "property": "value", "value": "artist"},
                {"id": "lookup-search", "property": "value", "value": "Artist B"},
                {"id": "lookup-compare", "property": "value", "value": None},
                {"id": "genres-period", "property": "value", "value": "all"},
                {"id": "genres-year", "property": "value", "value": 2024},
                {"id": "genres-dates", "property": "start_date", "value": None},
                {"id": "genres-dates", "property": "end_date", "value": None},
            ],
            "state": [],
            "changedPropIds": ["lookup-search.value"],
        },
    )
    assert response.status_code == 200
    figures = [
        c["props"]["figure"]
        for c in _json_components(response.get_json())
        if c["type"] == "Graph"
    ]
    assert len(figures[-1]["data"]) == 9
    assert figures[-1]["data"][-1]["name"] == "Other"
    assert sum(figures[-1]["data"][-1]["y"]) == 1
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "music-in-full-discovery-detail.children",
            "outputs": {"id": "music-in-full-discovery-detail", "property": "children"},
            "inputs": [
                {
                    "id": "music-in-full-discovery-artist",
                    "property": "data",
                    "value": "Artist B",
                },
                {"id": "music-in-full-current-year", "property": "data", "value": 2024},
            ],
            "state": [],
            "changedPropIds": ["music-in-full-discovery-artist.data"],
        },
    )
    assert response.status_code == 200
    figures = [
        c["props"]["figure"]
        for c in _json_components(response.get_json())
        if c["type"] == "Graph"
    ]
    assert len(figures[0]["data"]) == 9
    assert all("Other" not in trace["hovertemplate"] for trace in figures[0]["data"])
    assert "Other" in figures[1]["data"][-1]["hovertemplate"]
    assert figures[1]["data"][-1]["x"] == [1]


def test_only_overlong_history_is_reviewable_and_tabs_open(history_dir: Path) -> None:
    """The home notice identifies excluded records and every tab handles no listening."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))[:1]
    records[0].update(ms_played=3600001, ip_addr="192.0.2.1")
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    client = DashboardApp(data).server.test_client()
    response = client.get("/_dash-layout")
    assert response.status_code == 200
    assert b"1 record" in response.data
    assert b"longer than one hour" in response.data
    assert b"Brief" in response.data
    assert b"Artist A" in response.data
    assert b"Shared" in response.data
    assert b"2023-12-31 23:30:00" in response.data
    assert b"Ended (UTC)" in response.data
    assert b"1 hour 0 minutes 0.001 seconds" in response.data
    assert b"3600001" not in response.data
    assert b"192.0.2.1" not in response.data
    for tab in (
        OverviewTab,
        YourMusicInFullTab,
        ArtistsTab,
        SongsTab,
        AlbumsTab,
        LookupTab,
    ):
        json.dumps(tab(data).get_layout(), cls=PlotlyJSONEncoder)


def test_overlong_review_shows_readable_durations_for_every_record(
    history_dir: Path,
) -> None:
    """All excluded records remain reviewable, including fractional seconds."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {**template, "ms_played": 7384500, "master_metadata_track_name": f"Song {i}"}
        for i in range(12)
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    response = (
        DashboardApp(pipeline.get_all_data()).server.test_client().get("/_dash-layout")
    )
    assert response.status_code == 200
    components = _json_components(response.get_json())
    assert any(c["type"] == "Table" for c in components)
    assert not any(c["type"] == "DataTable" for c in components)
    assert b"2 hours 3 minutes 4.5 seconds" in response.data
    assert b"Song 11" in response.data


def test_excluded_only_year_is_not_shown_in_charts(history_dir: Path) -> None:
    """An excluded-only year does not appear in chart ranges or year selection."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records = [
        records[2],
        {**records[3], "ts": "2030-01-01T10:00:00Z", "ms_played": 3600001},
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    years = [
        option["value"]
        for component in _components(YourMusicInFullTab(data).get_layout())
        if getattr(component, "id", None) == "music-in-full-year"
        for option in component.options
    ]
    assert years == [2024]
    assert len(data["listeningpattern_daily"]) == 1
    assert set(data["listeningpattern_hourly"]["month"]) == {"2024-01"}
    assert "Mixer" not in set(data["plays_per_artist"]["artistName"])


def test_year_song_table_includes_skip_time(history_dir: Path) -> None:
    """The year table's hours include skips for the ranked song."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    for i in range(120):
        records.append({**records[2], "ms_played": 29999, "ts": "2024-01-01T01:00:00Z"})
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    rows = [
        [cell.children for cell in row.children]
        for row in _components(SongsTab(pipeline.get_all_data()).get_layout())
        if isinstance(row, html.Tr)
        and isinstance(row.children, list)
        and all(isinstance(cell, html.Td) for cell in row.children)
    ]
    song_row = next(
        row
        for row in rows
        if len(row) == 6 and row[1] == "Dance (Mixer Remix)" and row[4] == "1.0h"
    )
    assert song_row[3] == "1"


def test_artist_table_includes_skip_time(history_dir: Path) -> None:
    """Artist hours include skip time while play rankings do not."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records.extend([{**records[2], "ms_played": 29999}] * 120)
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    rows = [
        [cell.children for cell in row.children]
        for row in _components(ArtistsTab(pipeline.get_all_data()).get_layout())
        if isinstance(row, html.Tr)
        and isinstance(row.children, list)
        and all(isinstance(cell, html.Td) for cell in row.children)
    ]
    assert any(row[1:4] == ["Artist B", "1", "1.0h"] for row in rows)


def test_dashboard_handles_history_without_classifiable_records(
    history_dir: Path,
) -> None:
    """Unknown durations do not prevent the dashboard from opening."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    for record in records:
        record["ms_played"] = None
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    response = DashboardApp(data).server.test_client().get("/_dash-layout")
    assert response.status_code == 200
    assert b"4 records with unknown duration" in response.data
    assert data["play_summary"].iloc[0]["total_plays"] == 0
    text = [
        c.children
        for c in _components(OverviewTab(data).get_layout())
        if isinstance(getattr(c, "children", None), str)
    ]
    assert not any(
        "music records have missing or invalid durations" in item for item in text
    )


def test_year_comparison_includes_skip_only_year(history_dir: Path) -> None:
    """The yearly view can display a year containing skips but no plays."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    records.append({**records[0], "ts": "2025-01-01T00:00:00Z"})
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    layout = YourMusicInFullTab(data).get_layout()
    assert 2025 in [
        option["value"]
        for c in _components(layout)
        if getattr(c, "id", None) == "music-in-full-year"
        for option in c.options
    ]
    client = DashboardApp(data).server.test_client()
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "..music-in-full-content.children...music-in-full-current-year.data..",
            "outputs": [
                {"id": "music-in-full-content", "property": "children"},
                {"id": "music-in-full-current-year", "property": "data"},
            ],
            "inputs": [
                {"id": "music-in-full-year", "property": "value", "value": 2025},
                {"id": "music-in-full-compare", "property": "value", "value": 2024},
            ],
            "state": [],
            "changedPropIds": ["music-in-full-year.value"],
        },
    )
    assert response.status_code == 200
    assert b"Total Listening" in response.data


def test_dashboard_opens_with_only_skips(history_dir: Path) -> None:
    """A history with listening time but no plays remains usable."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    for record in records:
        record["ms_played"] = 29999
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["play_summary"].iloc[0]["total_plays"] == 0
    assert data["play_summary"].iloc[0]["total_time_minutes"] == 2.0
    OverviewTab(data).get_layout()
    assert (
        DashboardApp(data).server.test_client().get("/_dash-layout").status_code == 200
    )


def _year_comparison_response(
    data: dict, year: int, compare: str | int | None = "avg"
) -> dict:
    """Request the real year comparison callback from the Dash server."""
    response = (
        DashboardApp(data)
        .server.test_client()
        .post(
            "/_dash-update-component",
            json={
                "output": "..music-in-full-content.children...music-in-full-current-year.data..",
                "outputs": [
                    {"id": "music-in-full-content", "property": "children"},
                    {"id": "music-in-full-current-year", "property": "data"},
                ],
                "inputs": [
                    {"id": "music-in-full-year", "property": "value", "value": year},
                    {
                        "id": "music-in-full-compare",
                        "property": "value",
                        "value": compare,
                    },
                ],
                "state": [],
                "changedPropIds": ["music-in-full-compare.value"],
            },
        )
    )
    assert response.status_code == 200
    return response.get_json()


def test_year_clocks_compare_utc_intervals_over_observed_calendar_days(
    history_dir: Path,
) -> None:
    """Both clocks include silent days and whole selected record intervals."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {**template, "ts": "2023-12-31T23:59:50Z", "ms_played": 60000},
        {**template, "ts": "2024-01-01T00:00:10Z", "ms_played": 30000},
        {**template, "ts": "2024-01-03T01:00:00Z", "ms_played": 60000},
        {**template, "ts": "2024-01-03T01:00:00Z", "ms_played": 15000},
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    response = _year_comparison_response(data, 2024, "avg")
    components = _json_components(response)
    clocks = [
        c["props"]["figure"]
        for c in components
        if c["type"] == "Graph"
        and c["props"]["figure"]["data"]
        and c["props"]["figure"]["data"][0]["type"] == "barpolar"
    ]
    assert len(clocks) == 2
    year, all_time = (figure["data"][0] for figure in clocks)
    assert year["r"][23] == pytest.approx(20 / 60 / 4)
    assert year["r"][0] == pytest.approx(85 / 60 / 4)
    assert all_time["r"][23] == pytest.approx(80 / 60 / 4)
    assert all_time["r"][0] == pytest.approx(85 / 60 / 4)
    assert "UTC" in year["customdata"][23]
    assert (
        clocks[0]["layout"]["polar"]["radialaxis"]["range"]
        == clocks[1]["layout"]["polar"]["radialaxis"]["range"]
    )
    text = json.dumps(response)
    assert "silent days" in text
    assert "end date" in text
    assert "incomplete" in text


def test_year_clocks_use_utc_end_dates_offsets_and_zero_duration_days(
    history_dir: Path,
) -> None:
    """Year comparisons use each selection's own UTC observed span."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {**template, "ts": "2023-12-31T23:30:00Z", "ms_played": 60000},
        {**template, "ts": "2024-01-01T00:00:10Z", "ms_played": 30000},
        {**template, "ts": "2024-01-01T01:00:10+01:00", "ms_played": 30000},
        {**template, "ts": "2024-01-03T08:00:00Z", "ms_played": 0},
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    response = _year_comparison_response(data, 2024, 2023)
    clocks = [
        c["props"]["figure"]
        for c in _json_components(response)
        if c["type"] == "Graph"
        and c["props"]["figure"]["data"]
        and c["props"]["figure"]["data"][0]["type"] == "barpolar"
    ]
    assert len(clocks) == 2
    assert clocks[0]["data"][0]["r"][23] == pytest.approx(40 / 60 / 4)
    assert clocks[0]["data"][0]["r"][0] == pytest.approx(20 / 60 / 4)
    assert clocks[1]["data"][0]["r"][23] == pytest.approx(1)
    assert (
        "Observed contribution span: 31 December 2023 to 03 January 2024 UTC (4 days)"
        in json.dumps(response)
    )
    assert (
        "Observed contribution span: 31 December 2023 to 31 December 2023 UTC (1 day)"
        in json.dumps(response)
    )


def test_year_and_all_time_clocks_include_midnight_spill_and_zero_endpoints(
    history_dir: Path,
) -> None:
    """The span includes allocated dates, silent days and zero-duration endpoints."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {**template, "ts": "2024-01-01T00:00:00Z", "ms_played": 60000},
        {**template, "ts": "2024-01-04T12:00:00Z", "ms_played": 0},
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    response = _year_comparison_response(pipeline.get_all_data(), 2024, "avg")
    components = _json_components(response)
    clocks = [
        c["props"]["figure"]["data"][0]
        for c in components
        if c["type"] == "Graph"
        and c["props"]["figure"]["data"]
        and c["props"]["figure"]["data"][0]["type"] == "barpolar"
    ]
    assert len(clocks) == 2
    assert all(clock["r"][23] == pytest.approx(1 / 5) for clock in clocks)
    assert all(sum(clock["r"]) == pytest.approx(1 / 5) for clock in clocks)
    spans = [c["props"].get("children") for c in components if c["type"] == "P"]
    assert (
        spans.count(
            "Observed contribution span: 31 December 2023 to 04 January 2024 UTC (5 days)"
        )
        == 2
    )


def test_zero_duration_endpoints_extend_the_start_of_comparison_spans(
    history_dir: Path,
) -> None:
    """Zero-only early dates and silent intervening days count in both clocks."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    path.write_text(
        json.dumps(
            [
                {**template, "ts": "2024-02-01T10:00:00Z", "ms_played": 0},
                {**template, "ts": "2024-02-04T10:00:00Z", "ms_played": 60000},
            ]
        ),
        encoding="utf-8",
    )
    pipeline = RunPipeline()
    pipeline.run()
    response = _year_comparison_response(pipeline.get_all_data(), 2024, "avg")
    components = _json_components(response)
    clocks = [
        c["props"]["figure"]["data"][0]
        for c in components
        if c["type"] == "Graph"
        and c["props"]["figure"]["data"]
        and c["props"]["figure"]["data"][0]["type"] == "barpolar"
    ]
    assert len(clocks) == 2
    assert all(clock["r"][9] == pytest.approx(1 / 4) for clock in clocks)
    spans = [c["props"].get("children") for c in components if c["type"] == "P"]
    assert (
        spans.count(
            "Observed contribution span: 01 February 2024 to 04 February 2024 UTC (4 days)"
        )
        == 2
    )


def test_year_clock_no_comparison_and_missing_or_zero_only_year(
    history_dir: Path,
) -> None:
    """Zero-only years get zeroes; years without records have no average."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    path.write_text(
        json.dumps([{**template, "ts": "2024-01-01T12:00:00Z", "ms_played": 0}]),
        encoding="utf-8",
    )
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    for compare in (None, 2023):
        response = _year_comparison_response(data, 2024, compare)
        clocks = [
            c["props"]["figure"]
            for c in _json_components(response)
            if c["type"] == "Graph"
            and c["props"]["figure"]["data"]
            and c["props"]["figure"]["data"][0]["type"] == "barpolar"
        ]
        assert len(clocks) == 1
        assert clocks[0]["data"][0]["r"] == [0] * 24
        assert clocks[0]["layout"]["polar"]["radialaxis"]["range"] == [0, 1]
        assert (
            "Observed contribution span: 01 January 2024 to 01 January 2024 UTC (1 day)"
            in json.dumps(response)
        )
        assert (
            "2023: No dated included records for a clock." in json.dumps(response)
        ) == (compare == 2023)


def test_clock_pipeline_excludes_malformed_and_undated_records(
    history_dir: Path,
) -> None:
    """Fresh preprocessing classifies undated durations as unknown, even zero."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    path.write_text(
        json.dumps(
            [
                {**template, "ts": "2024-01-03T10:00:00Z", "ms_played": 60000},
                {**template, "ts": "2024-01-05T10:00:00Z", "ms_played": 0},
                {**template, "ts": "2024-01-05T10:00:00Z", "ms_played": None},
                {**template, "ts": "2024-01-05T10:00:00Z", "ms_played": 3600001},
                {**template, "ts": "invalid", "ms_played": 60000},
                {**template, "ts": None, "ms_played": 0},
                {key: value for key, value in template.items() if key != "ts"},
            ]
        ),
        encoding="utf-8",
    )
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    assert len(data["records"]) == 2
    assert data["records"]["timestamp"].notna().all()
    assert len(data["overlong_records"]) == 1
    assert len(data["unknown_duration_timestamps"]) == 4
    assert data["unknown_duration_timestamps"]["timestamp"].isna().sum() == 3
    response = _year_comparison_response(data, 2024, "avg")
    clocks = [
        c["props"]["figure"]["data"][0]
        for c in _json_components(response)
        if c["type"] == "Graph"
        and c["props"]["figure"]["data"]
        and c["props"]["figure"]["data"][0]["type"] == "barpolar"
    ]
    assert len(clocks) == 2
    assert all(clock["r"][9] == pytest.approx(1 / 3) for clock in clocks)
    assert "without a valid UTC end date" in json.dumps(response)


def test_all_undated_pipeline_has_no_clockable_records(history_dir: Path) -> None:
    """A wholly undated export has no year options or clockable records."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    path.write_text(
        json.dumps(
            [
                {**template, "ts": None, "ms_played": 0},
                {**template, "ts": "bad timestamp", "ms_played": 60000},
            ]
        ),
        encoding="utf-8",
    )
    pipeline = RunPipeline()
    pipeline.run()
    data = pipeline.get_all_data()
    assert data["records"].empty
    assert data["unknown_duration_timestamps"]["timestamp"].isna().sum() == 2
    tab = YourMusicInFullTab(data)
    year = next(
        c
        for c in _components(tab.get_layout())
        if getattr(c, "id", None) == "music-in-full-year"
    )
    assert year.options == []
    clock = tab._build_listening_clock(2024, "avg")
    text = json.dumps(clock, cls=PlotlyJSONEncoder)
    assert "No dated included records for a clock" in text


@pytest.mark.parametrize("all_undated", [False, True])
def test_clocks_exclude_and_disclose_undated_included_records(
    all_undated: bool,
) -> None:
    """Defensively supplied undated rows never enter the strict allocator."""
    rows = [
        {"timestamp": None, "msPlayed": 60000, "year": None},
        {"timestamp": "malformed", "msPlayed": 0, "year": None},
    ]
    if not all_undated:
        rows.extend(
            [
                {"timestamp": "2024-01-01T10:00:00Z", "msPlayed": 60000, "year": 2024},
                {"timestamp": "2024-01-03T10:00:00Z", "msPlayed": 0, "year": 2024},
            ]
        )
    data = {"records": pd.DataFrame(rows)}
    component = YourMusicInFullTab(data)._build_listening_clock(2024, "avg")
    text = json.dumps(component, cls=PlotlyJSONEncoder)
    assert "2 included records without a valid UTC end date" in text
    clocks = [c.figure for c in _components(component) if getattr(c, "figure", None)]
    assert len(clocks) == (0 if all_undated else 2)
    if not all_undated:
        assert all(clock.data[0].r[9] == pytest.approx(1 / 3) for clock in clocks)
        assert text.count("01 January 2024 to 03 January 2024 UTC (3 days)") == 2
    else:
        assert text.count("No dated included records for a clock") == 2


def test_all_time_clock_callback_discloses_defensive_undated_exclusion(
    pipeline_data: dict,
) -> None:
    """The real callback remains usable with an undated included record."""
    data = pipeline_data.copy()
    data["records"] = data["records"].copy()
    undated = data["records"].iloc[[0]].copy()
    undated["timestamp"] = pd.NaT
    undated["year"] = None
    data["records"] = pd.concat([data["records"], undated], ignore_index=True)
    response = _year_comparison_response(data, 2024, "avg")
    assert "1 included record without a valid UTC end date excluded" in json.dumps(
        response
    )
    clocks = [
        c["props"]["figure"]["data"][0]
        for c in _json_components(response)
        if c["type"] == "Graph"
        and c["props"]["figure"]["data"]
        and c["props"]["figure"]["data"][0]["type"] == "barpolar"
    ]
    assert len(clocks) == 2
    baseline = _year_comparison_response(pipeline_data, 2024, "avg")
    baseline_clocks = [
        c["props"]["figure"]["data"][0]
        for c in _json_components(baseline)
        if c["type"] == "Graph"
        and c["props"]["figure"]["data"]
        and c["props"]["figure"]["data"][0]["type"] == "barpolar"
    ]
    assert [clock["r"] for clock in clocks] == [clock["r"] for clock in baseline_clocks]


def test_clock_does_not_hide_invalid_dated_durations() -> None:
    """The strict hourly allocator still rejects broken included durations."""
    data = {
        "records": pd.DataFrame(
            [{"timestamp": "2024-01-01T12:00:00Z", "msPlayed": -1, "year": 2024}]
        )
    }
    with pytest.raises(
        ValueError, match="Hourly allocation requires valid included records"
    ):
        YourMusicInFullTab(data)._build_listening_clock(2024, "avg")


def test_average_comparison_handles_skip_only_history(history_dir: Path) -> None:
    """Selecting all-time average succeeds when no record is a play."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    for record in records:
        record["ms_played"] = 29999
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    result = _year_comparison_response(pipeline.get_all_data(), 2024)
    rendered = json.dumps(result)
    assert "Total Plays" in rendered
    assert "0% vs avg" in rendered


def test_average_comparison_counts_zero_play_years_for_unique_items(
    history_dir: Path,
) -> None:
    """Unique artist, song and album averages include years containing only skips."""
    path = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    play_a = {**records[2], "ts": "2024-01-01T01:00:00Z"}
    play_b = {
        **play_a,
        "master_metadata_album_artist_name": "Artist C",
        "master_metadata_track_name": "Other",
    }
    skip = {**records[0], "ts": "2025-01-01T01:00:00Z"}
    path.write_text(json.dumps([play_a, play_b, skip]), encoding="utf-8")
    pipeline = RunPipeline()
    pipeline.run()
    result = _year_comparison_response(pipeline.get_all_data(), 2024)

    def cards(node: object) -> list[dict]:
        if isinstance(node, dict):
            return ([node] if node.get("type") == "Card" else []) + [
                card for value in node.values() for card in cards(value)
            ]
        if isinstance(node, list):
            return [card for value in node for card in cards(value)]
        return []

    rendered = [json.dumps(card) for card in cards(result)]
    for title in ["Unique Artists", "Unique Songs", "Unique Albums"]:
        card = next(card for card in rendered if title in card)
        assert "+100% vs avg" in card


def test_year_monthly_figure_keeps_skip_time_and_comparison(
    pipeline_data: dict,
) -> None:
    response = _year_comparison_response(pipeline_data, 2024, 2023)
    figures = [
        c["props"]["figure"] for c in _json_components(response) if c["type"] == "Graph"
    ]
    monthly = next(
        figure
        for figure in figures
        if [trace.get("name") for trace in figure["data"]] == ["2024", "2023"]
        and figure["layout"].get("yaxis", {}).get("title", {}).get("text") == "Days"
    )
    assert monthly["data"][0]["x"][0] == "January"

    def values(trace: dict) -> list:
        y = trace["y"]
        if isinstance(y, dict):
            return np.frombuffer(
                base64.b64decode(y["bdata"]), dtype=y["dtype"]
            ).tolist()
        return y

    assert values(monthly["data"][0])[0] == pytest.approx(60000 / 86400000)
    assert values(monthly["data"][1])[11] == pytest.approx(59999 / 86400000)


def test_lookup_figure_keeps_artist_comparison(pipeline_data: dict) -> None:
    client = DashboardApp(pipeline_data).server.test_client()
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "lookup-content.children",
            "outputs": {"id": "lookup-content", "property": "children"},
            "inputs": [
                {"id": "lookup-type", "property": "value", "value": "artist"},
                {"id": "lookup-search", "property": "value", "value": "Mixer"},
                {"id": "lookup-compare", "property": "value", "value": "Artist B"},
                {"id": "genres-period", "property": "value", "value": "all"},
                {"id": "genres-year", "property": "value", "value": 2024},
                {"id": "genres-dates", "property": "start_date", "value": None},
                {"id": "genres-dates", "property": "end_date", "value": None},
            ],
            "state": [],
            "changedPropIds": ["lookup-search.value"],
        },
    )
    assert response.status_code == 200
    figures = [
        c["props"]["figure"]
        for c in _json_components(response.get_json())
        if c["type"] == "Graph"
    ]
    monthly = figures[0]
    assert [trace["name"] for trace in monthly["data"]] == ["Mixer", "Artist B"]
    assert list(monthly["data"][0]["x"]) == ["2024-01", "2024-07"]
    assert list(monthly["data"][1]["x"]) == ["2024-01"]


def test_year_discovery_buttons_keep_legacy_ranking(history_dir: Path) -> None:
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[2]
    records = [
        {
            **template,
            "master_metadata_album_artist_name": artist,
            "master_metadata_track_name": "Song",
        }
        for artist, count in (("Artist A", 6), ("Artist B", 8), ("Artist C", 5))
        for _ in range(count)
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    response = _year_comparison_response(pipeline.get_all_data(), 2024, 2023)
    buttons = [
        c["props"]["children"]
        for c in _json_components(response)
        if isinstance(c["props"].get("id"), dict)
        and c["props"]["id"].get("type") == "music-in-full-discovery-btn"
    ]
    assert buttons == ["Artist B", "Artist A"]
