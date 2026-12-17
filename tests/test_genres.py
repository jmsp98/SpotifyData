"""Synthetic checks for classification rankings and coverage."""

import json

import pandas as pd
import pytest
from plotly.utils import PlotlyJSONEncoder

from src.dashboard.app import DashboardApp
from src.dashboard.tabs.genres import GenresTab
from src.pipeline.runner import RunPipeline


@pytest.fixture
def classified_data(history_dir) -> dict:
    """Use album metadata with overlapping labels and an ambiguous match."""

    def enrich(albums: pd.DataFrame) -> pd.DataFrame:
        metadata = pd.DataFrame(
            [
                (
                    "Shared",
                    "Artist A",
                    ["Rock", "Electronic"],
                    ["Indie", "Dance"],
                    True,
                ),
                ("Shared", "Artist B", ["Rock"], [], False),
            ],
            columns=["albumName", "artistName", "genres", "styles", "ambiguous"],
        )
        return albums.merge(metadata, on=["albumName", "artistName"], how="left")

    pipeline = RunPipeline(album_enricher=enrich)
    pipeline.run()
    return pipeline.get_all_data()


def _json(component) -> str:
    return json.dumps(component, cls=PlotlyJSONEncoder)


def _update(data: dict, labels: str, measure: str) -> str:
    response = (
        DashboardApp(data)
        .server.test_client()
        .post(
            "/_dash-update-component",
            json={
                "output": "genres-results.children",
                "outputs": {"id": "genres-results", "property": "children"},
                "inputs": [
                    {"id": "genres-labels", "property": "value", "value": labels},
                    {"id": "genres-measure", "property": "value", "value": measure},
                ],
                "changedPropIds": ["genres-labels.value", "genres-measure.value"],
                "state": [],
            },
        )
    )
    assert response.status_code == 200
    return response.get_data(as_text=True)


def _rows(result: str) -> list[list[str]]:
    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "Tr":
                cells = node["props"].get("children", [])
                if cells and all(cell.get("type") == "Td" for cell in cells):
                    yield [cell["props"]["children"] for cell in cells]
            for value in node.values():
                yield from walk(value)
        elif isinstance(node, list):
            for value in node:
                yield from walk(value)

    return list(walk(json.loads(result)))


def test_styles_show_full_overlap_skip_time_and_coverage(classified_data: dict) -> None:
    layout = _json(GenresTab(classified_data).get_layout())
    assert '"value": "styles"' in layout
    assert "Indie" in layout and "Dance" in layout
    assert "25.0%" in layout
    assert "Unclassified" in layout
    assert "Ambiguous" in layout
    assert "Discogs" in layout


def test_genres_and_plays_count_overlap_without_skips(classified_data: dict) -> None:
    result = _update(classified_data, "genres", "plays")
    assert "66.7%" in result
    assert _rows(result) == [
        ["1", "Rock", "2", "Yes"],
        ["2", "Electronic", "1", "Yes"],
        ["-", "Unclassified", "1", "No"],
    ]


def test_missing_styles_and_skip_time_use_all_listening(classified_data: dict) -> None:
    styles = _update(classified_data, "styles", "time")
    assert "25.0%" in styles
    assert _rows(styles) == [
        ["1", "Dance", "0 min 59.999 sec", "Yes"],
        ["2", "Indie", "0 min 59.999 sec", "Yes"],
        ["-", "Unclassified", "3 min 0 sec", "No"],
    ]
    genres = _update(classified_data, "genres", "time")
    assert "50.0%" in genres
    assert "1 min 59.999 sec" in genres


def test_no_labels_and_no_plays_are_explicit(pipeline_data: dict) -> None:
    result = _update(pipeline_data, "styles", "time")
    assert "0.0%" in result and "Unclassified" in result
    data = {
        **pipeline_data,
        "records": pipeline_data["records"].query("msPlayed < 30000"),
    }
    result = _update(data, "styles", "plays")
    assert "Coverage: Not available (no included plays)" in result
    assert "Unclassified" in result

    data["records"] = data["records"].assign(msPlayed=0)
    result = _update(data, "styles", "time")
    assert "Coverage: Not available (no included listening time)" in result
    assert "of included listening time" not in result


@pytest.mark.parametrize(
    ("milliseconds", "expected"),
    [(59999.4, "0 min 59.999 sec"), (59999.6, "1 min 0 sec")],
)
def test_time_format_rounds_before_splitting_minutes(
    classified_data: dict, milliseconds: float, expected: str
) -> None:
    records = classified_data["records"].iloc[:1].copy()
    records["msPlayed"] = milliseconds
    result = _update({**classified_data, "records": records}, "styles", "time")
    assert expected in result
    assert "60 sec" not in result


def test_coverage_excludes_overlong_records(history_dir) -> None:
    history = history_dir / "Streaming_History_Audio_2024.json"
    records = json.loads(history.read_text(encoding="utf-8"))
    records.append({**records[0], "ms_played": 3600001})
    history.write_text(json.dumps(records), encoding="utf-8")

    def enrich(albums: pd.DataFrame) -> pd.DataFrame:
        albums = albums.copy()
        albums["styles"] = [
            ["Indie"] if name == "Shared" else [] for name in albums["albumName"]
        ]
        return albums

    pipeline = RunPipeline(album_enricher=enrich)
    pipeline.run()
    result = _update(pipeline.get_all_data(), "styles", "time")
    assert "Coverage: 50.0% of included listening time" in result
    assert "Coverage excludes records longer than one hour." in result


def test_filtered_records_limit_numerator_and_denominator(
    classified_data: dict,
) -> None:
    data = {
        **classified_data,
        "records": classified_data["records"].query("year == 2024"),
    }
    result = _update(data, "styles", "time")
    assert "0.0%" in result
    assert "3 min 0 sec" in result
    earlier = {
        **classified_data,
        "records": classified_data["records"].query("year == 2023"),
    }
    assert "100.0%" in _update(earlier, "styles", "time")


def test_missing_and_stale_lookup_warnings_are_visible(classified_data: dict) -> None:
    data = {
        **classified_data,
        "discogs_warning": "Discogs classifications may be incomplete",
    }
    assert "incomplete" in _json(GenresTab(data).get_layout())
    records = classified_data["records"].copy()
    records["styles"] = None
    records["ambiguous"] = pd.NA
    result = _update({**data, "records": records}, "styles", "time")
    assert "0.0%" in result and "Unclassified" in result


def test_genres_navigation_is_visible(classified_data: dict) -> None:
    response = DashboardApp(classified_data).server.test_client().get("/_dash-layout")
    assert response.status_code == 200
    assert b"nav-genres" in response.data and b"landing-tile-genres" in response.data
