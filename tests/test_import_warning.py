"""Synthetic tests for the import overlap warning."""

import json
from pathlib import Path

import pytest
from dash import html
from dash.development.base_component import Component
from plotly.utils import PlotlyJSONEncoder

from src.dashboard.app import DashboardApp
from src.dashboard.import_warning import import_warning
from src.pipeline.runner import RunPipeline


def _render(component: object) -> str:
    return json.dumps(component, cls=PlotlyJSONEncoder, ensure_ascii=False)


def test_warning_describes_overlap_without_private_fields(pipeline_data: dict) -> None:
    """Home diagnostics explain findings without exposing source details."""
    summary = {
        "files": [
            {"file": 1, "unassessed_rows": 2, "unparseable_timestamps": 1},
            {"file": 2, "unassessed_rows": 0, "unparseable_timestamps": 0},
            {"file": 3, "unassessed_rows": 0, "unparseable_timestamps": 0},
        ],
        "identical_groups": [[1, 2]],
        "overlapping_pairs": [
            {
                "files": [1, 3],
                "start_utc": "2024-07-01T12:30:00+00:00",
                "end_utc": "2024-07-02T13:00:00+00:00",
                "candidate_rows": 3,
                "filename": "private-history.json",
                "digest": "private-digest",
                "row": "private-track",
            },
            {
                "files": [2, 3],
                "start_utc": "2024-07-02T13:00:00+00:00",
                "end_utc": "2024-07-02T13:00:00+00:00",
                "candidate_rows": 0,
            },
        ],
    }
    layout = DashboardApp({**pipeline_data, "import_overlap": summary})._app.layout
    output = _render(layout)
    assert '"id": "import-overlap-warning"' in output
    assert '"aria-labelledby": "import-overlap-heading"' in output
    assert '"role": "alert"' not in output
    assert "alert-warning" not in output
    assert "File 1, File 2" in output
    assert "File 1 and File 3" in output
    assert "1 July 2024 12:30:00 UTC" in output
    assert "2 July 2024 13:00:00 UTC" in output
    assert "3 records with matching details" in output
    assert "0 records with matching details" in output
    assert "2 records could not be compared" in output
    assert "1 missing or unparseable timestamp." in output
    assert "With two or more imported files" in output
    assert "does not perform these checks for a single file" in output
    assert "Each count compares only the two files named beside it" in output
    assert "ordered by their names at import" in output
    assert "processed import" in output
    assert "not a live check" in output
    assert "Relaunch after making changes" in output
    assert "genuine" in output
    assert "Finder" in output
    assert "Stop" in output
    assert all(
        secret not in output
        for secret in ("private-history", "private-digest", "private-track")
    )


@pytest.mark.parametrize("summary", [None, {}, [], {"files": []}, "bad"])
def test_missing_or_invalid_summary_has_no_warning(summary: object) -> None:
    assert import_warning(summary) is None


def test_no_findings_has_no_warning(pipeline_data: dict) -> None:
    summary = {
        "files": [{"file": 1, "unassessed_rows": 0, "unparseable_timestamps": 0}],
        "identical_groups": [],
        "overlapping_pairs": [],
    }
    assert import_warning(summary) is None
    data = {
        key: value for key, value in pipeline_data.items() if key != "import_overlap"
    }
    assert "import-overlap-warning" not in _render(DashboardApp(data)._app.layout)


def test_unassessed_rows_alone_trigger_warning() -> None:
    summary = {
        "files": [{"file": 1, "unassessed_rows": 4, "unparseable_timestamps": 2}],
        "identical_groups": [],
        "overlapping_pairs": [],
    }
    panel = import_warning(summary)
    assert isinstance(panel, html.Section)
    assert getattr(panel, "role", None) is None
    assert getattr(panel, "aria-labelledby") == panel.children[0].id
    assert isinstance(panel.children[0], html.H2)
    output = _render(panel)
    assert "4 records could not be compared" in output
    assert "2 missing or unparseable timestamps" in output


@pytest.mark.parametrize("count", [0, 1])
def test_single_fractional_instant_and_candidate_count(count: int) -> None:
    summary = {
        "files": [],
        "identical_groups": [],
        "overlapping_pairs": [
            {
                "files": [1, 2],
                "start_utc": "2024-07-02T13:00:00.123456789+00:00",
                "end_utc": "2024-07-02T14:00:00.123456789+01:00",
                "candidate_rows": count,
            }
        ],
    }
    output = _render(import_warning(summary))
    assert output.count("2 July 2024 13:00:00.123456789 UTC") == 1
    assert (
        f"{count} {'record' if count == 1 else 'records'} with matching details"
        in output
    )
    assert ("Zero matches do not rule out overlap" in output) == (count == 0)


def test_malformed_findings_are_ignored_without_exposing_values() -> None:
    summary = {
        "files": [{"file": "secret-file", "unassessed_rows": 1}],
        "identical_groups": [[1, "secret-name"], [1, 1]],
        "overlapping_pairs": [
            {
                "files": [1, 2],
                "start_utc": "secret",
                "end_utc": None,
                "candidate_rows": 1,
            },
            {
                "files": [1, 2],
                "start_utc": "2024-01-01",
                "end_utc": "2024-01-02",
                "candidate_rows": True,
            },
        ],
    }
    assert import_warning(summary) is None


def test_real_synthetic_import_renders_identical_files(history_dir: Path) -> None:
    original = history_dir / "Streaming_History_Audio_2024.json"
    duplicate = history_dir / "Streaming_History_Audio_copy.json"
    duplicate.write_bytes(original.read_bytes())
    pipeline = RunPipeline()
    pipeline.run()
    output = _render(DashboardApp(pipeline.get_all_data())._app.layout)
    assert "Identical files" in output
    assert "File 1, File 2" in output
    assert original.name not in output
    assert duplicate.name not in output
    assert "Some imported files are identical" in output
    assert "nothing has been removed" in output


def test_disclosure_is_closed_below_tiles_and_contains_diagnostics(
    pipeline_data: dict,
) -> None:
    summary = {
        "files": [],
        "identical_groups": [],
        "overlapping_pairs": [
            {
                "files": [1, 2],
                "start_utc": "2024-01-01T00:00:00Z",
                "end_utc": "2024-01-01T00:00:00Z",
                "candidate_rows": 0,
            }
        ],
    }
    layout = DashboardApp({**pipeline_data, "import_overlap": summary})._app.layout

    def find(node: object, component_id: str) -> Component | None:
        if isinstance(node, Component):
            if getattr(node, "id", None) == component_id:
                return node
            return find(getattr(node, "children", None), component_id)
        if isinstance(node, (list, tuple)):
            return next(
                (found for child in node if (found := find(child, component_id))), None
            )
        return None

    home = find(layout, "tab-panel-home")
    disclosure = find(home, "imported-history")
    assert isinstance(disclosure, html.Details)
    assert not getattr(disclosure, "open", False)
    assert isinstance(disclosure.children[0], html.Summary)
    assert disclosure.children[0].children == "Imported history"
    assert find(disclosure, "history-coverage") is not None
    assert find(disclosure, "import-overlap-warning") is not None
    assert find(layout, "identical-files-notice") is None
    assert _render(home).index("landing-tile-lookup") < _render(home).index(
        '"id": "imported-history"'
    )
    assert "Zero matches do not rule out overlap" in _render(disclosure)


def test_overview_omits_redundant_unknown_notice(pipeline_data: dict) -> None:
    pipeline_data["play_summary"].loc[0, "unknown_durations"] = 2
    overview = DashboardApp(pipeline_data)._tabs["overview"].get_layout()
    assert "music records have missing or invalid durations" not in _render(overview)
