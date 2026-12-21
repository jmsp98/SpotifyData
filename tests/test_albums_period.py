"""Synthetic Dash requests for the Albums period slice."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pandas as pd
import pytest
from dash import Dash

from src.dashboard.tabs.albums import AlbumsTab
from src.dashboard.theme import ACCENT, CARD_BG
from src.pipeline import period as period_module
from src.pipeline.runner import RunPipeline


@pytest.fixture
def albums_app(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]

    def record(timestamp, album, artist, track, duration=60000):
        return {
            **template,
            "ts": timestamp,
            "master_metadata_album_album_name": album,
            "master_metadata_album_artist_name": artist,
            "master_metadata_track_name": track,
            "ms_played": duration,
        }

    records = [
        record("2024-01-01T10:00:00Z", "Shared", "Alpha", f"A{i}") for i in range(5)
    ]
    records += [
        record("2024-01-01T11:00:00Z", "Shared", "Beta", f"B{i}") for i in range(4)
    ]
    records += [
        record("2024-07-01T12:00:00Z", "Shared", "Alpha", "A5"),
        record("2024-07-01T12:00:00Z", "Shared", "Beta", "B4"),
        record("2024-01-01T00:15:00+01:00", "Outside", "Other", "Outside"),
    ]
    records += [
        record("2023-02-01T10:00:00Z", "Earlier", "Gamma", f"G{i}") for i in range(5)
    ]
    records += [record("2023-02-01T10:00:00Z", "Earlier", "Gamma", "G0")] * 8
    records += [
        record("2023-02-01T12:00:00Z", "Split", "Delta", f"D{i}") for i in range(3)
    ]
    records += [
        record("2024-01-01T12:00:00Z", "Split", "Delta", f"D{i}") for i in range(3, 5)
    ]
    records += [record("2024-01-02T12:00:00Z", "Shared", "Alpha", "Skip", 29999)] * 120
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    app = Dash(__name__)
    tab = AlbumsTab(pipeline.get_all_data())
    app.layout = tab.get_layout()
    tab.register_callbacks(app)
    return app


def _albums(client, period, year=None, start=None, end=None):
    response = client.post(
        "/_dash-update-component",
        json={
            "output": "albums-results-data.data",
            "outputs": {"id": "albums-results-data", "property": "data"},
            "inputs": [
                {"id": "genres-period", "property": "value", "value": period},
                {"id": "genres-year", "property": "value", "value": year},
                {"id": "genres-dates", "property": "start_date", "value": start},
                {"id": "genres-dates", "property": "end_date", "value": end},
                {"id": "albums-render-request", "property": "data", "value": "test"},
            ],
            "state": [],
            "changedPropIds": ["genres-period.value"],
        },
    )
    assert response.status_code == 200
    payload = response.get_json()["response"]["albums-results-data"]["data"]
    assert payload["selection"] == [period, year, start, end, "test"]
    return payload["children"]


def _components(node):
    if isinstance(node, dict):
        return ([node] if "type" in node and "props" in node else []) + [
            component for value in node.values() for component in _components(value)
        ]
    if isinstance(node, list):
        return [component for value in node for component in _components(value)]
    return []


def _rows(result):
    return [
        [
            value["props"]["children"] if isinstance(value, dict) else value
            for cell in component["props"]["children"]
            for value in [cell["props"]["children"]]
        ]
        for component in _components(result)
        if component["type"] == "Tr"
        and isinstance(component["props"].get("children"), list)
        and component["props"]["children"]
        and all(cell["type"] == "Td" for cell in component["props"]["children"])
    ]


def test_selected_rankings_and_years_use_only_selected_plays_and_all_record_time(
    albums_app,
):
    client = albums_app.server.test_client()
    assert '"id":"albums-results"' in client.get("/_dash-layout").get_data(as_text=True)
    all_time = _albums(client, "all")
    assert _rows(all_time)[0][:4] == ["1", "Earlier", "Gamma", "13"]
    assert _rows(all_time)[1][:6] == ["2", "Shared", "Alpha", "6", "1.1h", "6"]
    selected = _albums(client, "custom", start="2024-01-01", end="2024-01-02")
    assert _rows(selected) == [
        ["1", "Shared", "Alpha", "5", "1.1h", "5", "A0", "2024"],
        ["1", "Shared", "Alpha", "5", "1.1h", "5", "A0", "January 01"],
    ]
    assert "Beta" not in json.dumps(selected)
    assert "Earlier" not in json.dumps(selected)
    assert "Outside" not in json.dumps(selected)
    assert '"index": 2024' in json.dumps(selected)
    assert '"index": 2023' not in json.dumps(selected)
    year_rows = _rows(_albums(client, "year", 2024))
    assert year_rows[0][:6] == ["1", "Shared", "Alpha", "6", "1.1h", "6"]
    assert year_rows[1][:6] == ["2", "Shared", "Beta", "5", "0.1h", "5"]
    assert year_rows[2][:6] == year_rows[0][:6]
    assert year_rows[3][:6] == year_rows[1][:6]
    assert _albums(client, "all") == all_time


def test_same_title_year_rows_keep_each_artists_details(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]

    def record(day, artist, track, duration=60000):
        return {
            **template,
            "ts": f"2024-01-{day:02d}T12:00:00Z",
            "master_metadata_album_album_name": "Shared",
            "master_metadata_album_artist_name": artist,
            "master_metadata_track_name": track,
            "ms_played": duration,
        }

    records = [record(1, "Alpha", f"A{i}") for i in range(5)]
    records += [record(2, "Alpha", "A0")] * 6
    records += [record(3, "Beta", f"B{i}") for i in range(5)]
    records += [record(4, "Beta", "B0")] * 2
    records += [record(4, "Beta", "B0", 29999)] * 60
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    app = Dash(__name__)
    tab = AlbumsTab(pipeline.get_all_data())
    app.layout = tab.get_layout()
    tab.register_callbacks(app)
    results = _albums(app.server.test_client(), "all")
    panel = next(
        component
        for component in _components(results)
        if component["props"].get("id") == {"type": "albums-year-panel", "index": 2024}
    )
    assert _rows(panel) == [
        ["1", "Shared", "Alpha", "11", "0.2h", "5", "A0", "January 02"],
        ["2", "Shared", "Beta", "7", "0.6h", "5", "B0", "January 03"],
    ]


@pytest.mark.parametrize(
    ("period", "year", "start", "end"),
    [
        ("year", None, None, None),
        ("custom", None, "2024-01-01", None),
        ("custom", None, "2024-02-01", "2024-01-01"),
        ("bad", None, None, None),
    ],
)
def test_invalid_selection_replaces_results(albums_app, period, year, start, end):
    result = _albums(albums_app.server.test_client(), period, year, start, end)
    assert "Choose a valid date range" in json.dumps(result)
    assert not _rows(result)


def test_empty_and_skip_only_selections_have_no_rankings(albums_app):
    client = albums_app.server.test_client()
    for start, end in [("2022-01-01", "2022-12-31"), ("2024-01-02", "2024-01-02")]:
        result = _albums(client, "custom", start=start, end=end)
        assert "No album play data available in this period." in json.dumps(result)
        assert "No albums qualify for the rankings." not in json.dumps(result)
        assert not _rows(result)
    result = _albums(client, "custom", start="2024-01-01", end="2024-01-01")
    assert _rows(result)[0][1:6] == ["Shared", "Alpha", "5", "0.1h", "5"]


def test_short_only_history_reports_no_album_play_data(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    short_record = json.loads(path.read_text(encoding="utf-8"))[0]
    path.write_text(json.dumps([short_record] * 8), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    app = Dash(__name__)
    tab = AlbumsTab(pipeline.get_all_data())
    app.layout = tab.get_layout()
    tab.register_callbacks(app)
    result = _albums(app.server.test_client(), "all")
    assert "No album play data available." in json.dumps(result)
    assert "No albums qualify for the rankings." not in json.dumps(result)
    assert not _rows(result)


@pytest.mark.parametrize("count", [1, 4, 5])
def test_distinct_qualifying_track_boundaries(history_dir, count):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {
            **template,
            "ts": "2024-01-01T10:00:00Z",
            "master_metadata_album_album_name": "Boundary",
            "master_metadata_album_artist_name": "Artist",
            "master_metadata_track_name": f"Track {track}",
            "ms_played": 30000,
        }
        for track in range(count)
    ]
    records += [records[0]] * 3
    records += [
        {**records[0], "master_metadata_track_name": "Short", "ms_played": 29999}
    ] * 8
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    app = Dash(__name__)
    tab = AlbumsTab(pipeline.get_all_data())
    app.layout = tab.get_layout()
    tab.register_callbacks(app)
    client = app.server.test_client()

    for result in (_albums(client, "all"), _albums(client, "year", 2024)):
        if count < 5:
            assert "No albums qualify for the rankings." in json.dumps(result)
            assert "No album play data available" not in json.dumps(result)
            assert not _rows(result)
        else:
            assert [row[1:4] for row in _rows(result)] == [
                ["Boundary", "Artist", "8"],
                ["Boundary", "Artist", "8"],
            ]
            assert all(row[5] == "5" for row in _rows(result))


def test_five_tracks_across_years_qualify_only_for_the_period(albums_app):
    result = _albums(
        albums_app.server.test_client(),
        "custom",
        start="2023-02-01",
        end="2024-01-02",
    )
    split = [row for row in _rows(result) if row[1:3] == ["Split", "Delta"]]
    assert len(split) == 1
    assert split[0][3:6] == ["5", "0.1h", "5"]


def test_album_eligibility_is_explained_for_rankings_and_empty_results(albums_app):
    client = albums_app.server.test_client()
    for result in (
        _albums(client, "all"),
        _albums(client, "custom", start="2024-07-01", end="2024-07-01"),
    ):
        text = json.dumps(result)
        assert "at least five different track names" in text
        assert "30 seconds or more" in text
        assert "Yearly rankings use only plays in that year" in text
    assert "No albums qualify for the rankings." in json.dumps(
        _albums(client, "custom", start="2024-07-01", end="2024-07-01")
    )


def test_repeated_plays_and_short_records_do_not_add_distinct_tracks(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = []
    for artist, count, repeats in (("Alpha", 4, 25), ("Beta", 5, 1)):
        for track in range(count):
            records.extend(
                [
                    {
                        **template,
                        "ts": "2024-01-01T10:00:00Z",
                        "master_metadata_album_album_name": "Shared",
                        "master_metadata_album_artist_name": artist,
                        "master_metadata_track_name": f"Track {track}",
                        "ms_played": 60000,
                    }
                ]
                * repeats
            )
    records.append(
        {**records[0], "master_metadata_track_name": "Short", "ms_played": 29999}
    )
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    app = Dash(__name__)
    tab = AlbumsTab(pipeline.get_all_data())
    app.layout = tab.get_layout()
    tab.register_callbacks(app)

    result = _albums(app.server.test_client(), "year", 2024)
    assert [row[1:4] for row in _rows(result)] == [
        ["Shared", "Beta", "5"],
        ["Shared", "Beta", "5"],
    ]


def test_missing_dates_reported_by_callback(pipeline_data):
    data = dict(pipeline_data)
    data["expanded_records"] = data["expanded_records"].drop(columns="timestamp")
    app = Dash(__name__)
    tab = AlbumsTab(data)
    app.layout = tab.get_layout()
    tab.register_callbacks(app)
    result = _albums(app.server.test_client(), "year", 2024)
    assert "Dates are unavailable" in json.dumps(result)


def test_rolling_period_uses_utc_today(albums_app, monkeypatch):
    class Clock:
        @classmethod
        def now(cls, tz):
            assert tz is period_module.timezone.utc
            return pd.Timestamp(date(2024, 12, 31), tz="UTC")

    monkeypatch.setattr(period_module, "datetime", Clock)
    result = json.dumps(_albums(albums_app.server.test_client(), "rolling"))
    assert "Alpha" in result and "Beta" in result
    assert "Gamma" not in result


def test_concurrent_sessions_do_not_share_period(albums_app):
    def request(year):
        with albums_app.server.test_client() as client:
            return json.dumps(_albums(client, "year", year))

    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(request, [2023, 2024, 2024, 2023]))
    assert all("Gamma" in result and "Alpha" not in result for result in results[::3])
    assert all("Alpha" in result and "Gamma" not in result for result in results[1:3])


def test_dynamic_year_controls_only_target_present_years(albums_app):
    client = albums_app.server.test_client()

    def pattern(kind):
        return json.dumps(
            {"index": ["ALL"], "type": f"albums-year-{kind}"},
            separators=(",", ":"),
            sort_keys=True,
        )

    def identity(kind, year):
        return {"index": year, "type": f"albums-year-{kind}"}

    output = (
        f"..{pattern('panel')}.style...{pattern('btn')}.style..."
        f"{pattern('btn')}.aria-pressed.."
    )
    for years, selected in [([2023, 2024], 2023), ([2024], 2024), ([2023, 2024], 2024)]:
        clicked = json.dumps(
            identity("btn", selected), separators=(",", ":"), sort_keys=True
        )
        response = client.post(
            "/_dash-update-component",
            json={
                "output": output,
                "outputs": [
                    [{"id": identity("panel", y), "property": "style"} for y in years],
                    [{"id": identity("btn", y), "property": "style"} for y in years],
                    [
                        {"id": identity("btn", y), "property": "aria-pressed"}
                        for y in years
                    ],
                ],
                "inputs": [
                    {
                        "id": pattern("btn"),
                        "property": "n_clicks",
                        "value": [int(y == selected) for y in years],
                    }
                ],
                "state": [
                    {
                        "id": pattern("panel"),
                        "property": "id",
                        "value": [identity("panel", y) for y in years],
                    },
                    {
                        "id": pattern("btn"),
                        "property": "id",
                        "value": [identity("btn", y) for y in years],
                    },
                ],
                "changedPropIds": [f"{clicked}.n_clicks"],
            },
        )
        assert response.status_code == 200
        result = response.get_json()["response"]
        assert len(result) == len(years) * 2
        for year in years:
            panel = json.dumps(
                identity("panel", year), separators=(",", ":"), sort_keys=True
            )
            button = json.dumps(
                identity("btn", year), separators=(",", ":"), sort_keys=True
            )
            assert result[panel]["style"]["display"] == (
                "block" if year == selected else "none"
            )
            assert result[button]["style"]["backgroundColor"] == (
                ACCENT if year == selected else CARD_BG
            )
            assert result[button]["aria-pressed"] == (
                "true" if year == selected else "false"
            )
