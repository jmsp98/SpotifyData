"""Synthetic public Dash behaviour for first artist appearances."""

import json

import pandas as pd

from src.dashboard.app import DashboardApp
from src.pipeline.runner import RunPipeline


def test_discoveries_use_complete_history_before_selecting_period(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]

    def record(timestamp, artist, duration, song="Song"):
        return {
            **template,
            "ts": timestamp,
            "ms_played": duration,
            "master_metadata_album_artist_name": artist,
            "master_metadata_track_name": song,
        }

    path.write_text(
        json.dumps(
            [
                record("2023-12-31T23:59:59Z", "Earlier", 0),
                record("2024-01-02T00:00:00Z", "Earlier", 60000),
                record("2024-01-01T00:15:00+01:00", "Offset", 60000),
                record("2024-01-01T00:00:00Z", "Short", 1000),
                record("2024-01-02T23:59:59Z", "Main", 60000, "Duet (feat. Guest)"),
                record("2024-01-02T14:00:00Z", "Main", 60000, "Dance - Mixer Remix"),
                record("2024-02-01T14:00:00Z", "Mixer", 60000),
                record("2023-01-01T00:00:00Z", "Uncertain", None),
                record("2024-01-02T13:00:00Z", "Uncertain", 60000),
                record("2023-01-01T00:00:00Z", "Case", 60000),
                record("2024-01-02T13:00:00Z", "case", 60000),
                record("2024-01-01T12:00:00Z", "Unknown", None),
                record("2024-01-01T12:00:00Z", "Overlong", 3600001),
                record(None, "Undated", 60000),
            ]
        ),
        encoding="utf-8",
    )
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    client = DashboardApp(pipeline.get_all_data()).server.test_client()

    def discoveries(period, start=None, end=None, year=None):
        response = client.post(
            "/_dash-update-component",
            json={
                "output": "..artist-discoveries.children...artist-discovery-page.value..",
                "outputs": [
                    {"id": "artist-discoveries", "property": "children"},
                    {"id": "artist-discovery-page", "property": "value"},
                ],
                "inputs": [
                    {"id": "genres-period", "property": "value", "value": period},
                    {"id": "genres-year", "property": "value", "value": year},
                    {"id": "genres-dates", "property": "start_date", "value": start},
                    {"id": "genres-dates", "property": "end_date", "value": end},
                    {"id": "artist-discovery-search", "property": "value", "value": ""},
                    {"id": "artist-discovery-page", "property": "value", "value": 1},
                ],
                "state": [],
                "changedPropIds": ["genres-period.value"],
            },
        )
        assert response.status_code == 200
        return json.dumps(response.get_json()["response"]["artist-discoveries"])

    selected = discoveries("custom", "2024-01-01", "2024-01-02")
    assert "First appearances in selected period" in selected
    assert all(
        name in selected
        for name in ("Short", "Main", "Guest", "Mixer", "Uncertain", '"case"')
    )
    assert all(
        name not in selected
        for name in ("Earlier", "Offset", "Unknown", "Overlong", "Undated")
    )
    assert "01 January 2024" in selected and "02 January 2024" in selected
    assert "unknown duration" in selected and "incomplete" in selected
    assert "Featured and remix credits are inferred from song titles" in selected
    assert "Short" in discoveries("custom", "2024-01-01", "2024-01-01")
    assert "Earlier" not in discoveries("year", year=2024)
    all_time = discoveries("all")
    assert "First appearances across all imported history" in all_time
    assert all(name in all_time for name in ("Earlier", "Offset", "Short", "Guest"))
    assert "Undated" not in all_time
    assert "No artist first appearances" in discoveries(
        "custom", "2025-01-01", "2025-01-02"
    )
    assert "Choose a valid date range" in discoveries("custom")


def test_discoveries_disclose_exclusions_and_heuristic_credits(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]

    def record(timestamp, artist, duration=60000, song="Song"):
        return {
            **template,
            "ts": timestamp,
            "ms_played": duration,
            "master_metadata_album_artist_name": artist,
            "master_metadata_track_name": song,
        }

    path.write_text(
        json.dumps(
            [
                record("2022-01-01T12:00:00Z", "Unknown Earlier", None),
                record("2022-01-02T12:00:00Z", "Overlong Earlier", 3600001),
                record("2024-01-03T12:00:00Z", "Unknown Earlier"),
                record("2024-01-04T12:00:00Z", "Overlong Earlier"),
                record(
                    "2024-01-05T12:00:00Z", "Host", song="Duet (feat. North and South)"
                ),
                record(
                    "2024-01-06T12:00:00Z", "Host", song="Dance - Missing Mixer Remix"
                ),
                record(
                    "2024-01-07T12:00:00Z", "Host", song="Dance - Known Mixer Remix"
                ),
                record("2024-02-01T12:00:00Z", "Known Mixer"),
            ]
        ),
        encoding="utf-8",
    )
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    response = (
        DashboardApp(pipeline.get_all_data())
        .server.test_client()
        .post(
            "/_dash-update-component",
            json={
                "output": "..artist-discoveries.children...artist-discovery-page.value..",
                "outputs": [
                    {"id": "artist-discoveries", "property": "children"},
                    {"id": "artist-discovery-page", "property": "value"},
                ],
                "inputs": [
                    {"id": "genres-period", "property": "value", "value": "year"},
                    {"id": "genres-year", "property": "value", "value": 2024},
                    {"id": "genres-dates", "property": "start_date", "value": None},
                    {"id": "genres-dates", "property": "end_date", "value": None},
                    {"id": "artist-discovery-search", "property": "value", "value": ""},
                    {"id": "artist-discovery-page", "property": "value", "value": 1},
                ],
                "state": [],
                "changedPropIds": ["genres-year.value"],
            },
        )
    )
    assert response.status_code == 200
    result = response.get_json()["response"]["artist-discoveries"]["children"]

    def components(node):
        if isinstance(node, dict):
            yield node
            for value in node.values():
                yield from components(value)
        elif isinstance(node, list):
            for value in node:
                yield from components(value)

    rows = {
        cells[1]["props"]["children"]: cells[2]["props"]["children"]
        for component in components(result)
        if component.get("type") == "Tr"
        for cells in [component["props"]["children"]]
        if isinstance(cells, list)
        and len(cells) == 3
        and all(cell.get("type") == "Td" for cell in cells)
    }
    assert rows["Unknown Earlier"] == "03 January 2024"
    assert rows["Overlong Earlier"] == "04 January 2024"
    assert rows["North"] == rows["South"] == "05 January 2024"
    assert "North and South" not in rows
    assert "Missing Mixer" not in rows
    assert rows["Known Mixer"] == "07 January 2024"
    text = json.dumps(result)
    assert "unknown duration" in text and "overlong" in text
    assert "may have appeared earlier" in text
    assert "group names may be split" in text
    assert "remix artists are only recognised" in text
    assert "different names are not combined" not in text


def test_undated_expanded_records_do_not_create_artist_appearances(pipeline_data):
    data = pipeline_data.copy()
    records = data["expanded_records"].copy()
    sample = records.iloc[0].copy()
    undated_only = sample.copy()
    undated_only["artistName"] = "Undated Only"
    undated_only["timestamp"] = pd.NaT
    undated_also = sample.copy()
    undated_also["artistName"] = "Dated Too"
    undated_also["timestamp"] = pd.NaT
    dated = sample.copy()
    dated["artistName"] = "Dated Too"
    dated["timestamp"] = pd.Timestamp("2024-01-02T12:00:00")
    data["expanded_records"] = pd.concat(
        [records, pd.DataFrame([undated_only, undated_also, dated])], ignore_index=True
    )
    client = DashboardApp(data).server.test_client()
    for period, year in [("all", None), ("year", 2024)]:
        response = client.post(
            "/_dash-update-component",
            json={
                "output": "..artist-discoveries.children...artist-discovery-page.value..",
                "outputs": [
                    {"id": "artist-discoveries", "property": "children"},
                    {"id": "artist-discovery-page", "property": "value"},
                ],
                "inputs": [
                    {"id": "genres-period", "property": "value", "value": period},
                    {"id": "genres-year", "property": "value", "value": year},
                    {"id": "genres-dates", "property": "start_date", "value": None},
                    {"id": "genres-dates", "property": "end_date", "value": None},
                    {"id": "artist-discovery-search", "property": "value", "value": ""},
                    {"id": "artist-discovery-page", "property": "value", "value": 1},
                ],
                "state": [],
                "changedPropIds": ["genres-period.value"],
            },
        )
        assert response.status_code == 200
        content = response.get_json()["response"]["artist-discoveries"]

        def rows(node):
            if isinstance(node, dict):
                if node.get("type") == "Tr":
                    cells = node["props"]["children"]
                    if isinstance(cells, list) and all(
                        cell.get("type") == "Td" for cell in cells
                    ):
                        yield [cell["props"]["children"] for cell in cells]
                for value in node.values():
                    yield from rows(value)
            elif isinstance(node, list):
                for value in node:
                    yield from rows(value)

        displayed = {row[1]: row[2] for row in rows(content)}
        assert "Undated Only" not in displayed
        assert displayed["Dated Too"] == "02 January 2024"
