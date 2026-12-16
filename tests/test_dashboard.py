"""Exercise dashboard output without a browser or external services."""

import json
from pathlib import Path

from dash import html
from dash.development.base_component import Component
from plotly.utils import PlotlyJSONEncoder

from src.dashboard.app import DashboardApp
from src.dashboard.tabs.albums import AlbumsTab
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
