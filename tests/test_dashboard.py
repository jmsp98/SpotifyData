"""Exercise dashboard output without a browser or external services."""

import json
from pathlib import Path

from dash import html
from dash.development.base_component import Component
from plotly.utils import PlotlyJSONEncoder

from src.dashboard.app import DashboardApp
from src.dashboard.tabs.albums import AlbumsTab
from src.dashboard.tabs.artists import ArtistsTab
from src.dashboard.tabs.music_in_full import YourMusicInFullTab
from src.dashboard.tabs.overview import OverviewTab
from src.dashboard.tabs.songs import SongsTab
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
    layout = AlbumsTab(pipeline_data).get_layout()
    assert "No album data available." in [
        c.children
        for c in _components(layout)
        if isinstance(getattr(c, "children", None), str)
    ]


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
    layout = AlbumsTab(pipeline.get_all_data()).get_layout()
    rows = [
        [cell.children for cell in row.children]
        for row in _components(layout)
        if isinstance(row, html.Tr)
        and isinstance(row.children, list)
        and all(isinstance(cell, html.Td) for cell in row.children)
    ]
    album_artists = {
        (row[1], row[2]) for row in rows if len(row) >= 3 and row[1] == "Shared"
    }
    assert album_artists == {("Shared", "Artist A"), ("Shared", "Artist B")}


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
    assert (
        DashboardApp(data).server.test_client().get("/_dash-layout").status_code == 200
    )
    text = [
        c.children
        for c in _components(OverviewTab(data).get_layout())
        if isinstance(getattr(c, "children", None), str)
    ]
    assert any(
        "4 music records have missing or invalid durations" in item for item in text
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


def _year_comparison_response(data: dict, year: int) -> dict:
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
                        "value": "avg",
                    },
                ],
                "state": [],
                "changedPropIds": ["music-in-full-compare.value"],
            },
        )
    )
    assert response.status_code == 200
    return response.get_json()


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
