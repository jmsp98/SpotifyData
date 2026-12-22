"""Synthetic cumulative milestone boundaries and Overview selection."""

import json

import pandas as pd

from src.dashboard.app import DashboardApp
from src.dashboard.milestones import milestone_section
from src.pipeline.milestones import calculate_milestones


def test_thresholds_use_full_dated_history_and_group_simultaneous_records():
    records = pd.DataFrame(
        [
            ("2024-01-02T00:00:00Z", 30000),
            ("2024-01-01T23:59:59Z", 29999),
            ("2024-01-02T00:00:00Z", 3590000),
            ("2024-01-03T00:00:00Z", 1),
            (None, 3600000),
            ("2024-01-01T00:00:00Z", None),
            ("2024-01-01T00:00:00Z", 3600001),
        ],
        columns=["timestamp", "msPlayed"],
    )
    result = calculate_milestones(records)
    assert result.to_dict("records") == [
        {
            "timestamp": pd.Timestamp("2024-01-02", tz="UTC"),
            "measure": "plays",
            "threshold": 1,
        },
        {
            "timestamp": pd.Timestamp("2024-01-02", tz="UTC"),
            "measure": "hours",
            "threshold": 1,
        },
    ]
    assert calculate_milestones(records.iloc[::-1]).equals(result)


def test_exact_and_just_below_threshold_and_empty_input():
    records = pd.DataFrame(
        [("2024-01-01", 3599999), ("2024-01-02", 1)] + [("2024-01-03", 30000)] * 9,
        columns=["timestamp", "msPlayed"],
    )
    result = calculate_milestones(records)
    assert list(
        zip(result["measure"], result["threshold"], result["timestamp"].dt.day)
    ) == [("plays", 1, 1), ("hours", 1, 2), ("plays", 10, 3)]
    assert calculate_milestones(pd.DataFrame()).empty
    assert calculate_milestones(pd.DataFrame({"timestamp": ["2024-01-01"]})).empty


def test_multiple_thresholds_at_same_timestamp_and_unknowns_are_not_counted():
    records = pd.DataFrame(
        [("2024-01-01", 30000)] * 100
        + [("2023-01-01", None), ("2023-01-01", True), ("invalid", 30000)],
        columns=["timestamp", "msPlayed"],
    )
    result = calculate_milestones(records)
    assert result["threshold"].tolist() == [1, 10, 100]
    assert result["timestamp"].dt.strftime("%Y-%m-%d").tolist() == ["2024-01-01"] * 3


def test_skips_can_cross_time_without_crossing_play_threshold():
    records = pd.DataFrame(
        [("2024-01-01", 29999)] * 120 + [("2024-01-02", 120)],
        columns=["timestamp", "msPlayed"],
    )
    result = calculate_milestones(records)
    assert list(
        zip(result["measure"], result["threshold"], result["timestamp"].dt.day)
    ) == [("hours", 1, 2)]


def test_missing_columns_are_distinct_from_no_crossings():
    missing = milestone_section(pd.DataFrame({"timestamp": ["2024-01-01"]}), None)
    assert (
        missing.children[-1].children == "Milestone dates or durations are unavailable."
    )
    empty = milestone_section(pd.DataFrame(columns=["timestamp", "msPlayed"]), None)
    assert empty.children[-1].children == "No milestones crossed in this period."


def test_overview_filters_crossing_dates_without_resetting_counters(history_dir):
    from src.pipeline.runner import RunPipeline

    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text())[1]
    records = [{**template, "ts": "2023-12-31T12:00:00Z", "ms_played": 30000}] * 9 + [
        {**template, "ts": "2024-01-01T12:00:00Z", "ms_played": 30000}
    ]
    path.write_text(json.dumps(records))
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()

    def request(period, year=None):
        response = client.post(
            "/_dash-update-component",
            json={
                "output": "overview-content.children",
                "outputs": {"id": "overview-content", "property": "children"},
                "inputs": [
                    {"id": "genres-period", "property": "value", "value": period},
                    {"id": "genres-year", "property": "value", "value": year},
                    {"id": "genres-dates", "property": "start_date", "value": None},
                    {"id": "genres-dates", "property": "end_date", "value": None},
                ],
                "state": [
                    {
                        "id": f"overview-selected-{kind}",
                        "property": "data",
                        "value": None,
                    }
                    for kind in ("artist", "song", "album")
                ],
                "changedPropIds": ["genres-period.value"],
            },
        )
        assert response.status_code == 200
        return json.dumps(response.get_json())

    selected = request("year", 2024)
    assert "10 plays" in selected and "01 January 2024" in selected
    assert "1 play - 31 December 2023" not in selected
    assert "do not reset" in selected
    assert "No milestones crossed" in request("year", 2022)
    all_history = request("all")
    assert "31 December 2023" in all_history and "01 January 2024" in all_history
