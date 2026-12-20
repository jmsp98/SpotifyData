"""Coverage and limitations shown for synthetic imported histories."""

import json
from pathlib import Path

import pandas as pd
import pytest
from dash.development.base_component import Component

from src.dashboard.app import DashboardApp
from src.dashboard.history_coverage import history_coverage
from src.pipeline.runner import RunPipeline


def _text(component: Component) -> str:
    children = getattr(component, "children", None)
    if isinstance(children, (list, tuple)):
        return " ".join(
            _text(child) if isinstance(child, Component) else str(child)
            for child in children
            if child is not None
        )
    return _text(children) if isinstance(children, Component) else str(children or "")


def _coverage_text(history_dir: Path, records: list[dict]) -> str:
    (history_dir / "Streaming_History_Audio_2024.json").write_text(
        json.dumps(records), encoding="utf-8"
    )
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    response = (
        DashboardApp(pipeline.get_all_data()).server.test_client().get("/_dash-layout")
    )
    assert response.status_code == 200

    def sections(node: object) -> list[dict]:
        if isinstance(node, list):
            return [section for child in node for section in sections(child)]
        if not isinstance(node, dict):
            return []
        props = node.get("props", {})
        if props.get("id") == "history-coverage":
            return [node]
        return sections(props.get("children"))

    def text(node: object) -> str:
        if isinstance(node, list):
            return " ".join(text(child) for child in node)
        if isinstance(node, dict):
            return text(node.get("props", {}).get("children"))
        return str(node) if node is not None else ""

    matches = sections(response.get_json())
    assert len(matches) == 1
    return text(matches[0])


def _record(timestamp: str | None, duration: object) -> dict:
    return {
        "ts": timestamp,
        "ms_played": duration,
        "conn_country": "GB",
        "master_metadata_track_name": "Synthetic song",
        "master_metadata_album_artist_name": "Synthetic artist",
        "master_metadata_album_album_name": "Synthetic album",
    }


def test_coverage_reports_observed_dates_and_existing_play_definitions(
    history_dir: Path,
) -> None:
    text = _coverage_text(
        history_dir,
        [
            _record("2023-12-31T23:30:00Z", 29999),
            _record("2024-01-01T00:15:00+01:00", 30000),
            _record("2024-07-01T23:30:00Z", 3600000),
            _record("2025-01-01T00:00:00Z", 3600001),
            _record("2020-01-01T00:00:00Z", None),
            _record(None, 60000),
            {
                "episode_name": "Synthetic podcast",
                "ts": "2010-01-01T00:00:00Z",
                "ms_played": 60000,
            },
            {"ts": "2011-01-01T00:00:00Z", "ms_played": 60000},
            {"ts": None, "ms_played": 60000},
        ],
    )
    assert "31 December 2023" in text and "1 July 2024" in text
    assert "3 included records" in text and "2 plays" in text
    assert "1 overlong record" in text
    assert "2 records with unknown duration" in text
    assert "1 undated record is excluded from listening statistics" in text
    assert "part of the unknown-duration count, not an additional exclusion" in text
    assert "does not prove complete coverage" in text
    assert "30 seconds" in text and "Listening time" in text
    assert "partial observed span" in text
    assert "not available" in text


def test_multi_year_observed_span_does_not_claim_complete_years(
    history_dir: Path,
) -> None:
    text = _coverage_text(
        history_dir,
        [
            _record("2019-01-01T00:00:00Z", 30000),
            _record("2023-12-31T23:59:59Z", 30000),
        ],
    )

    assert "Observed end dates (UTC): 1 January 2019 to 31 December 2023." in text
    assert (
        "does not prove complete coverage, even for calendar years between its boundaries"
        in text
    )


def test_coverage_parses_mixed_datetime_formats_and_utc_offsets() -> None:
    text = _text(
        history_coverage(
            {
                "records": pd.DataFrame(
                    {
                        "timestamp": [
                            "2024-06-15T12:00:00Z",
                            "2024-01-01 00:30:00+01:00",
                            "2024-12-31T23:30:00-02:00",
                        ]
                    }
                ),
                "unknown_duration_timestamps": pd.DataFrame(
                    {
                        "timestamp": [
                            "2024-06-15T12:00:00Z",
                            "2024-01-01 00:30:00+01:00",
                            "bad date",
                        ]
                    }
                ),
            }
        )
    )
    assert "Observed end dates (UTC): 31 December 2023 to 1 January 2025." in text
    assert "1 undated record is excluded from listening statistics" in text


@pytest.mark.parametrize(
    "records, unknown, undated",
    [
        ([], 0, 0),
        ([_record(None, 60000), _record("bad date", 1000)], 2, 2),
        ([_record("2024-01-01T00:00:00Z", None)], 1, 0),
    ],
)
def test_coverage_handles_empty_and_undated_histories(
    history_dir: Path, records: list[dict], unknown: int, undated: int
) -> None:
    text = _coverage_text(history_dir, records)
    assert "No usable observed dates in included records." in text
    assert "0 included records" in text and "0 plays" in text
    unknown_label = (
        "record with unknown duration"
        if unknown == 1
        else "records with unknown duration"
    )
    assert f"{unknown} {unknown_label}." in text
    assert f"{undated} undated records are excluded from listening statistics" in text
    assert "When available, the earliest and latest usable end dates" in text
    assert "Observed end dates (UTC):" not in text


@pytest.mark.parametrize(
    "missing", ["unknown_duration_timestamps", "unknown_timestamp_column"]
)
def test_missing_unknown_timestamps_are_not_reported_as_zero(
    pipeline_data: dict, missing: str
) -> None:
    if missing == "unknown_timestamp_column":
        pipeline_data["unknown_duration_timestamps"] = pipeline_data[
            "unknown_duration_timestamps"
        ].drop(columns="timestamp")
    else:
        del pipeline_data["unknown_duration_timestamps"]
    text = _text(history_coverage(pipeline_data))
    assert "Undated records: not available" in text
    assert "undated records are excluded" not in text
    if missing == "unknown_duration_timestamps":
        assert "Records with unknown duration: not available" in text
        assert "part of the unknown-duration count" not in text


def test_undated_count_available_without_other_exclusion_data(
    history_dir: Path,
) -> None:
    (history_dir / "Streaming_History_Audio_2024.json").write_text(
        json.dumps([_record(None, 60000)]), encoding="utf-8"
    )
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    del data["overlong_records"]
    del data["records"]
    text = _text(history_coverage(data))
    assert "Observed end dates: not available" in text
    assert "Included records: not available" in text
    assert "Overlong records: not available" in text
    assert "1 undated record is excluded from listening statistics" in text
    assert "part of the unknown-duration count" in text
