"""Observed song returns, using synthetic data only."""

import json

import pandas as pd

from src.dashboard.tabs.returns import observed_returns


def test_observed_returns_order_boundaries_ties_and_multiple_gaps():
    records = pd.DataFrame(
        [
            ("Artist", "Song", "2022-01-01T00:00:00Z", 30000),
            ("Artist", "Song", "2020-01-01T00:00:00Z", 30000),
            ("Artist", "Song", "2021-01-01T00:00:00Z", 30000),
            ("Artist", "Song", "2021-01-01T00:00:00Z", 30000),
            ("Artist", "Song", "2021-06-01T00:00:00Z", 29999),
            ("Artist", "Song", None, 30000),
            ("Artist", "Almost", "2020-01-01T00:00:00Z", 30000),
            ("Artist", "Almost", "2020-12-30T23:59:59Z", 30000),
            ("Artist", "Long", "2020-01-01T00:00:00Z", 30000),
            ("Artist", "Long", "2022-01-01T00:00:00Z", 3600001),
        ],
        columns=["artistName", "trackName", "timestamp", "msPlayed"],
    )
    result = observed_returns(records)
    assert result[["trackName", "before_plays", "after_plays"]].values.tolist() == [
        ["Song", 1, 3],
    ]
    assert result["before"].dt.strftime("%Y-%m-%d").tolist() == [
        "2020-01-01",
    ]
    assert result["after"].dt.strftime("%Y-%m-%d").tolist() == [
        "2021-01-01",
    ]


def test_returns_journey_and_safe_navigation(history_dir):
    from src.dashboard.app import DashboardApp
    from src.pipeline.runner import RunPipeline

    template = {
        "ms_played": 30000,
        "conn_country": "GB",
        "master_metadata_track_name": "Return",
        "master_metadata_album_artist_name": "Artist",
        "master_metadata_album_album_name": "Album",
    }
    records = [
        {**template, "ts": "2020-01-01T00:00:00Z"},
        {**template, "ts": "2022-01-01T00:00:00Z"},
        {
            **template,
            "ts": "2021-01-01T00:00:00Z",
            "ms_played": 29999,
            "master_metadata_track_name": "Different",
        },
        {**template, "ts": "2021-02-01T00:00:00Z", "ms_played": 3600001},
        {
            **template,
            "ts": "2020-01-01T00:00:00Z",
            "master_metadata_track_name": "Unsafe",
            "master_metadata_album_artist_name": "Bad|||Name",
        },
        {
            **template,
            "ts": "2022-01-01T00:00:00Z",
            "master_metadata_track_name": "Unsafe",
            "master_metadata_album_artist_name": "Bad|||Name",
        },
    ]
    (history_dir / "Streaming_History_Audio_2024.json").write_text(json.dumps(records))
    pipeline = RunPipeline(data_dir=history_dir)
    pipeline.run()
    dashboard = DashboardApp(pipeline.get_all_data())
    tab = dashboard._tabs["returns"]
    layout = json.dumps(tab.get_layout().to_plotly_json(), default=str)
    assert "incomplete" in layout
    assert "365" in layout
    client = dashboard.server.test_client()

    def post(output, inputs, state=()):
        component, prop = output.split(".")
        return client.post(
            "/_dash-update-component",
            json={
                "output": output,
                "outputs": {"id": component, "property": prop},
                "inputs": inputs,
                "state": list(state),
                "changedPropIds": [f"{inputs[0]['id']}.{inputs[0]['property']}"],
            },
        )

    def field(identifier, prop, value):
        return {"id": identifier, "property": prop, "value": value}

    rows = tab._returns
    good = str(rows.index[rows.trackName == "Return"][0])
    bad = str(rows.index[rows.trackName == "Unsafe"][0])
    detail = post("returns-detail.children", [field("returns-selected", "value", good)])
    assert detail.status_code == 200
    text = json.dumps(detail.get_json())
    assert "01 January 2020" in text and "01 January 2022" in text
    assert "1 qualifying play" in text
    assert "View song profile" in text
    assert "731 complete days" in text
    bad_detail = post(
        "returns-detail.children", [field("returns-selected", "value", bad)]
    )
    assert '"disabled": true' in json.dumps(bad_detail.get_json())
    identity = None
    for selected, status in [
        (good, 200),
        (bad, 204),
        (True, 204),
        (-1, 204),
        ("-1", 204),
    ]:
        opened = post(
            "returns-lookup.data",
            [field("returns-open-lookup", "n_clicks", 1)],
            [field("returns-selected", "value", selected)],
        )
        assert opened.status_code == status
        if status == 200:
            identity = opened.get_json()["response"]["returns-lookup"]["data"]
    assert identity["artist"] == "Artist" and identity["track"] == "Return"
    assert identity["event"]

    nav_output = next(
        key
        for key, callback in dashboard._app.callback_map.items()
        if {"id": "returns-lookup", "property": "data"} in callback["inputs"]
        and "tab-panel-lookup.children" in key
    )
    outputs = [
        field("active-tab", "data", None),
        field("tab-panel-lookup", "children", None),
        field("rendered-tabs", "data", None),
        field("genres-period", "value", None),
    ]
    for rendered in (["home", "returns"], ["home", "lookup", "returns"]):
        navigation = client.post(
            "/_dash-update-component",
            json={
                "output": nav_output,
                "outputs": outputs,
                "inputs": [field("returns-lookup", "data", identity)],
                "state": [field("rendered-tabs", "data", rendered)],
                "changedPropIds": ["returns-lookup.data"],
            },
        )
        assert navigation.status_code == 200
        response = navigation.get_json()["response"]
        assert response["active-tab"]["data"] == "lookup"
        assert response["genres-period"]["value"] == "all"
        assert "Artist|||Return" in json.dumps(response["tab-panel-lookup"])
    navigation = client.post(
        "/_dash-update-component",
        json={
            "output": nav_output,
            "outputs": outputs,
            "inputs": [
                field("returns-lookup", "data", {"artist": [], "track": "Return"})
            ],
            "state": [field("rendered-tabs", "data", ["home"])],
            "changedPropIds": ["returns-lookup.data"],
        },
    )
    assert navigation.status_code == 204


def test_sparse_and_empty_returns():
    from src.dashboard.tabs.returns import ReturnsTab

    columns = ["artistName", "trackName", "timestamp", "msPlayed"]
    assert observed_returns(pd.DataFrame(columns=columns)).empty
    assert observed_returns(
        pd.DataFrame([("A", "S", None, 30000)], columns=columns)
    ).empty
    # Neither a single observed play nor an unobserved future creates a return.
    assert observed_returns(
        pd.DataFrame([("A", "S", "2020-01-01", 30000)], columns=columns)
    ).empty
    tab = ReturnsTab({"records": pd.DataFrame(columns=columns)}, None)
    text = json.dumps(tab.get_layout().to_plotly_json(), default=str)
    assert "No observed returns found" in text
    assert "incomplete" in text


def test_exact_gap_and_tied_play_counts():
    columns = ["artistName", "trackName", "timestamp", "msPlayed"]
    records = pd.DataFrame(
        [
            ("A", "Edge", "2021-01-01T00:00:00Z", 30000),
            ("A", "Edge", "2022-01-01T01:00:00+01:00", 30000),
            ("A", "Edge", "2022-01-01T00:00:00Z", 30000),
            ("A", "Almost", "2021-01-01T00:00:00Z", 30000),
            ("A", "Almost", "2021-12-31T23:59:59Z", 30000),
        ],
        columns=columns,
    )
    result = observed_returns(records)
    assert result["trackName"].tolist() == ["Edge"]
    assert result["gap"].tolist() == [pd.Timedelta(days=365)]
    assert result["before_plays"].tolist() == [1]
    assert result["after_plays"].tolist() == [2]


def test_short_return_requires_qualifying_evidence_and_respects_identity():
    columns = ["artistName", "trackName", "timestamp", "msPlayed"]
    records = pd.DataFrame(
        [
            ("A", "Song", "2020-01-01T00:00:00Z", 30000),
            ("A", "Song", "2021-01-01T00:00:00Z", 1000),
            ("A", "Song", "2021-01-02T00:00:00Z", 30000),
            ("B", "Song", "2020-06-01T00:00:00Z", 1000),
            ("A ", "Song", "2020-06-01T00:00:00Z", 1000),
            ("A", "Other", "2020-06-01T00:00:00Z", 1000),
            ("A", "No later play", "2020-01-01T00:00:00Z", 30000),
            ("A", "No later play", "2021-01-01T00:00:00Z", 1000),
            ("A", "No earlier play", "2020-01-01T00:00:00Z", 1000),
            ("A", "No earlier play", "2021-01-01T00:00:00Z", 30000),
        ],
        columns=columns,
    )
    result = observed_returns(records)
    assert result["trackName"].tolist() == ["Song"]
    assert result.iloc[0]["after"] == pd.Timestamp("2021-01-01T00:00:00Z")
    assert result.iloc[0]["return_plays"] == 0
    assert result.iloc[0]["before_plays"] == 1
    assert result.iloc[0]["after_plays"] == 1


def test_unknown_duration_not_treated_as_known_activity():
    columns = ["artistName", "trackName", "timestamp", "msPlayed"]
    records = pd.DataFrame(
        [
            ("A", "Song", "2020-01-01", 30000),
            ("A", "Song", "2020-06-01", None),
            ("A", "Song", "2021-01-01", 30000),
        ],
        columns=columns,
    )
    assert len(observed_returns(records)) == 1


def test_short_record_interrupts_gap_or_becomes_its_before_boundary():
    columns = ["artistName", "trackName", "timestamp", "msPlayed"]
    records = pd.DataFrame(
        [
            ("A", "Interrupted", "2020-01-01", 30000),
            ("A", "Interrupted", "2020-07-01", 29999),
            ("A", "Interrupted", "2021-01-01", 30000),
            ("A", "Shifted", "2020-01-01", 30000),
            ("A", "Shifted", "2020-07-01", 29999),
            ("A", "Shifted", "2021-07-01", 30000),
        ],
        columns=columns,
    )
    result = observed_returns(records)
    assert result["trackName"].tolist() == ["Shifted"]
    assert result.iloc[0]["before"] == pd.Timestamp("2020-07-01", tz="UTC")
    assert result.iloc[0]["gap"] == pd.Timedelta(days=365)


def test_pipeline_short_return_and_unknown_duration(history_dir):
    from src.dashboard.app import DashboardApp
    from src.pipeline.runner import RunPipeline

    template = {
        "conn_country": "GB",
        "master_metadata_track_name": "Return",
        "master_metadata_album_artist_name": "Artist",
        "master_metadata_album_album_name": "Album",
    }
    records = [
        {**template, "ts": "2020-01-01T00:00:00Z", "ms_played": 30000},
        {**template, "ts": "2020-06-01T00:00:00Z"},
        {**template, "ts": "2021-01-01T00:00:00Z", "ms_played": 1000},
        {**template, "ts": "2021-01-02T00:00:00Z", "ms_played": 30000},
    ]
    (history_dir / "Streaming_History_Audio_2024.json").write_text(json.dumps(records))
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    assert len(data["unknown_duration_timestamps"]) == 1
    tab = DashboardApp(data)._tabs["returns"]
    assert len(tab._returns) == 1
    detail = str(tab._detail("0"))
    assert "01 January 2021" in detail
    assert "return record was short" in detail
    assert "later qualifying plays" in detail
    assert "From return record onwards: 1 qualifying play" in detail


def test_multiple_gaps_and_equal_gap_identity_order_are_deterministic():
    columns = ["artistName", "trackName", "timestamp", "msPlayed"]
    records = pd.DataFrame(
        [
            (artist, song, date, 30000)
            for artist, song in [("B", "Song"), ("A", "Song")]
            for date in ("2021-01-01", "2022-01-01", "2023-01-01")
        ],
        columns=columns,
    )
    result = observed_returns(records.iloc[::-1])
    assert list(zip(result["artistName"], result["after"].dt.year)) == [
        ("A", 2022),
        ("B", 2022),
        ("A", 2023),
        ("B", 2023),
    ]
