"""Library browsing uses generated records only."""

import json

import pandas as pd
import pytest
from dash import Dash

from src.dashboard.components import rank_top_albums
from src.dashboard.tabs.library import LibraryTab, browse_library
from src.pipeline.period import select_period_records
from src.pipeline.runner import RunPipeline


def test_browse_all_observed_albums_with_exact_identity_and_skip_time():
    records = pd.DataFrame(
        [
            {
                "artistName": "A",
                "albumName": "Shared",
                "trackName": "One",
                "msPlayed": 30000,
            },
            {
                "artistName": "A",
                "albumName": "Shared",
                "trackName": "One",
                "msPlayed": 10000,
            },
            {
                "artistName": "B",
                "albumName": "Shared",
                "trackName": "Two",
                "msPlayed": 10000,
            },
        ]
    )
    result = browse_library(records, "albums", "shared", "plays", 0)
    assert result.total == 2
    assert [
        (row["artistName"], row["plays"], row["msPlayed"]) for row in result.rows
    ] == [
        ("A", 1, 40000),
        ("B", 0, 10000),
    ]


@pytest.mark.parametrize("kind", ["artists", "songs", "albums"])
def test_pagination_ties_literal_search_and_order(kind):
    records = pd.DataFrame(
        [
            {
                "artistName": f"Artist {i:02}",
                "albumName": f"Album {i:02}",
                "trackName": f"Song {i:02}",
                "msPlayed": 30000,
            }
            for i in range(45)
        ]
        + [
            {
                "artistName": "Artist 44",
                "albumName": "Album 44",
                "trackName": "Song 44",
                "msPlayed": 29000,
            }
        ]
    )
    first = browse_library(records, kind, "", "plays", 0)
    second = browse_library(records, kind, "", "plays", 1)
    last = browse_library(records, kind, "", "plays", 99)
    assert (
        first.total,
        len(first.rows),
        len(second.rows),
        len(last.rows),
        last.page,
    ) == (45, 20, 20, 5, 2)
    assert first.rows[0]["artistName"] == "Artist 00"
    assert second.rows[0]["artistName"] == "Artist 20"
    assert (
        browse_library(records, kind, "ARTIST 44", "time", 0).rows[0]["msPlayed"]
        == 59000
    )
    assert browse_library(records, kind, "[", "name", 0).total == 0
    assert (
        browse_library(records, kind, "", "time", 0).rows[0]["artistName"]
        == "Artist 44"
    )


def test_selected_utc_dates_and_empty(pipeline_data):
    records = select_period_records(pipeline_data["records"], "year", year=2023)
    result = browse_library(records, "albums", "Shared", "name", 0)
    assert result.total == 1
    assert result.rows[0]["artistName"] == "Artist A"
    assert result.rows[0]["plays"] == 1
    assert result.rows[0]["msPlayed"] == 59999
    empty = select_period_records(pipeline_data["records"], "year", year=1900)
    assert browse_library(empty, "songs", "", "plays", 0).total == 0


@pytest.mark.parametrize("kind", ["artists", "songs", "albums"])
def test_order_search_and_sparse_identity(kind):
    records = pd.DataFrame(
        [
            {
                "artistName": "Zed",
                "trackName": "Z",
                "albumName": "Z",
                "msPlayed": 30000,
            },
            {
                "artistName": "Alpha",
                "trackName": "A",
                "albumName": "A",
                "msPlayed": 30000,
            },
            {
                "artistName": "Zed",
                "trackName": "Z",
                "albumName": "Z",
                "msPlayed": 30000,
            },
            {
                "artistName": "Alpha",
                "trackName": "A",
                "albumName": "A",
                "msPlayed": 29999,
            },
            {
                "artistName": "Alpha",
                "trackName": "A",
                "albumName": "A",
                "msPlayed": 29999,
            },
            {"artistName": None, "trackName": None, "albumName": None, "msPlayed": 1},
        ]
    )
    for order, expected in [
        ("plays", ["Zed", "Alpha", ""]),
        ("time", ["Alpha", "Zed", ""]),
        ("name", ["", "Alpha", "Zed"]),
    ]:
        assert [
            row["artistName"]
            for row in browse_library(records, kind, "", order, 0).rows
        ] == expected
    assert (
        browse_library(records, kind, " zED ", "name", 0).rows[0]["artistName"] == "Zed"
    )


def test_library_explains_browsing_and_ranking_eligibility():
    text = str(LibraryTab({}).get_layout())
    assert "all observed" in text
    assert "at least five different track names" in text
    assert "qualifying plays" in text
    assert "Yearly rankings in Albums use the year within the shared period" in text
    assert "Your Music in Full uses its own year selection" in text
    assert "missing values and empty strings as the same name" in text
    assert "Whitespace-only names are shown as missing but grouped separately" in text
    assert "null (missing) or exactly empty album titles and null artist values" in text
    assert "whitespace-only album title can still be ranked" in text
    assert "empty artist name" in text
    assert "cannot open profiles for such albums in Library" in text


def test_missing_album_names_are_grouped_without_changing_named_identities():
    records = pd.DataFrame(
        [
            {"artistName": None, "albumName": "Shared", "msPlayed": 30000},
            {"artistName": "", "albumName": "Shared", "msPlayed": 10000},
            {"artistName": "Artist A", "albumName": "Shared", "msPlayed": 30000},
            {"artistName": "Artist B", "albumName": "Shared", "msPlayed": 30000},
            {"artistName": "Artist A", "albumName": None, "msPlayed": 30000},
            {"artistName": "Artist A", "albumName": "", "msPlayed": 10000},
        ]
    )
    result = browse_library(records, "albums", "", "name", 0)
    assert result.total == 4
    assert {
        (row["artistName"], row["albumName"]): (row["plays"], row["msPlayed"])
        for row in result.rows
    } == {
        ("", "Shared"): (1, 40000),
        ("Artist A", "Shared"): (1, 30000),
        ("Artist B", "Shared"): (1, 30000),
        ("Artist A", ""): (1, 40000),
    }


def test_album_ranking_null_and_empty_artist_keys_differ(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {
            **template,
            "master_metadata_album_artist_name": artist,
            "master_metadata_album_album_name": "Shared",
            "master_metadata_track_name": f"Track {i}",
            "ms_played": 30000,
        }
        for artist in [None, "", "Named"]
        for i in range(5)
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    ranked = rank_top_albums(
        data["plays_per_album_year"], data["plays_per_album"], data["valid_plays"]
    )
    assert set(ranked.artistName) == {"", "Named"}
    assert len(data["records"]) == 10


def test_ranked_blank_title_or_artist_cannot_open_library_album_profile(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {
            **template,
            "master_metadata_album_artist_name": artist,
            "master_metadata_album_album_name": album,
            "master_metadata_track_name": f"Track {i}",
            "ms_played": 30000,
        }
        for album, artist in [("Shared", ""), ("   ", "Named")]
        for i in range(5)
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    ranked = rank_top_albums(
        data["plays_per_album_year"], data["plays_per_album"], data["valid_plays"]
    )
    assert set(zip(ranked.albumName, ranked.artistName, ranked.play_count)) == {
        ("Shared", "", 5),
        ("   ", "Named", 5),
    }
    app = Dash(__name__)
    tab = LibraryTab(data)
    app.layout = tab.get_layout()
    tab.register_callbacks(app)
    result = _library_request(
        app, "library-kind.value", **{"library-kind": "albums", "genres-period": "all"}
    )
    rows = result["library-results"]["children"]["props"]["children"]
    assert len(rows) == 2
    assert all("5 qualifying plays" in json.dumps(row) for row in rows)
    assert all("Album profile unavailable" in json.dumps(row) for row in rows)
    assert all("library-album-open" not in json.dumps(row) for row in rows)
    assert any(
        "Shared" in json.dumps(row) and "Artist: Missing name" in json.dumps(row)
        for row in rows
    )
    assert any(
        "Named" in json.dumps(row) and "Missing name" in json.dumps(row) for row in rows
    )


def test_browsing_includes_albums_below_the_unchanged_ranking_threshold(history_dir):
    path = history_dir / "Streaming_History_Audio_2024.json"
    template = json.loads(path.read_text(encoding="utf-8"))[0]
    records = [
        {
            **template,
            "ts": "2024-01-01T12:00:00Z",
            "master_metadata_album_artist_name": artist,
            "master_metadata_album_album_name": "Shared",
            "master_metadata_track_name": f"Track {i}",
            "ms_played": 30000,
        }
        for artist, count in [("Four", 4), ("Five", 5)]
        for i in range(count)
    ] + [
        {
            **template,
            "ts": "2024-01-01T12:00:00Z",
            "master_metadata_album_artist_name": "Four",
            "master_metadata_album_album_name": "Shared",
            "master_metadata_track_name": "Short fifth",
            "ms_played": 29999,
        }
    ]
    path.write_text(json.dumps(records), encoding="utf-8")
    pipeline = RunPipeline(history_dir)
    pipeline.run()
    data = pipeline.get_all_data()
    ranked = rank_top_albums(
        data["plays_per_album_year"], data["plays_per_album"], data["valid_plays"]
    )
    browsed = browse_library(data["records"], "albums", "shared", "plays", 0)
    assert [(row["artistName"], row["plays"]) for row in browsed.rows] == [
        ("Five", 5),
        ("Four", 4),
    ]
    assert list(zip(ranked.albumName, ranked.artistName, ranked.play_count)) == [
        ("Shared", "Five", 5)
    ]


@pytest.fixture
def library_app():
    records = pd.DataFrame(
        [
            {
                "artistName": f"Artist {i:02}",
                "trackName": f"Track {i:02}",
                "albumName": "Shared",
                "msPlayed": 30000 if i else 29999,
                "timestamp": "2024-01-01T00:00:00Z",
            }
            for i in range(25)
        ]
        + [
            {
                "artistName": "Outside",
                "trackName": "Outside",
                "albumName": "Outside",
                "msPlayed": 30000,
                "timestamp": "2023-12-31T23:59:59Z",
            }
        ]
    )
    app = Dash(__name__)
    tab = LibraryTab({"records": records, "expanded_records": records})
    app.layout = tab.get_layout()
    tab.register_callbacks(app)
    return app


def _library_request(app, changed, page=0, **overrides):
    output, callback = next(iter(app.callback_map.items()))
    values = {
        "library-kind": "artists",
        "library-search": "",
        "library-order": "name",
        "library-previous": 0,
        "library-next": 0,
        "genres-period": "year",
        "genres-year": 2024,
        "genres-dates.start_date": None,
        "genres-dates.end_date": None,
        "active-tab": "library",
        **overrides,
    }
    response = app.server.test_client().post(
        "/_dash-update-component",
        json={
            "output": output,
            "outputs": [
                {"id": component, "property": prop}
                for component, prop in [
                    ("library-results", "children"),
                    ("library-status", "children"),
                    ("library-page", "data"),
                    ("library-previous", "disabled"),
                    ("library-next", "disabled"),
                ]
            ],
            "inputs": [
                {
                    **item,
                    "value": values.get(
                        f"{item['id']}.{item['property']}", values.get(item["id"])
                    ),
                }
                for item in callback["inputs"]
            ],
            "state": [{"id": "library-page", "property": "data", "value": page}],
            "changedPropIds": [changed],
        },
    )
    assert response.status_code == 200
    return response.get_json()["response"]


def test_missing_names_are_labelled_and_profiles_unavailable():
    records = pd.DataFrame(
        [
            {
                "artistName": None,
                "albumName": "Shared",
                "trackName": "Song",
                "msPlayed": 30000,
            },
            {
                "artistName": "",
                "albumName": "Shared",
                "trackName": "Song",
                "msPlayed": 10000,
            },
            {
                "artistName": "Artist A",
                "albumName": None,
                "trackName": "Song",
                "msPlayed": 30000,
            },
            {
                "artistName": "Artist A",
                "albumName": "",
                "trackName": "Song",
                "msPlayed": 10000,
            },
            {
                "artistName": "   ",
                "albumName": " ",
                "trackName": " ",
                "msPlayed": 30000,
            },
        ]
    )
    app = Dash(__name__)
    tab = LibraryTab({"records": records, "expanded_records": records})
    app.layout = tab.get_layout()
    tab.register_callbacks(app)
    result = _library_request(
        app, "library-kind.value", **{"library-kind": "albums", "genres-period": "all"}
    )
    rows = result["library-results"]["children"]["props"]["children"]
    assert len(rows) == 3
    assert all("Album profile unavailable" in json.dumps(row) for row in rows)
    assert all("library-album-open" not in json.dumps(row) for row in rows)
    assert all("Missing name" in json.dumps(row) for row in rows)
    assert (
        sum("1 qualifying play; 0.67 minutes" in json.dumps(row) for row in rows) == 2
    )


def test_callback_pages_resets_and_selected_period(library_app):
    first = _library_request(library_app, "genres-period.value")
    assert first["library-status"]["children"] == (
        "UTC 2024-01-01 to 2024-12-31: Showing 1-20 of 25 observed artists."
    )
    assert first["library-previous"]["disabled"] is True
    assert first["library-next"]["disabled"] is False
    rows = str(first["library-results"]["children"])
    assert "Artist 00" in rows and "Lookup profile unavailable" in rows
    assert "Outside" not in rows
    second = _library_request(library_app, "library-next.n_clicks")
    assert "Showing 21-25 of 25" in second["library-status"]["children"]
    assert second["library-page"]["data"] == 1
    assert second["library-next"]["disabled"] is True
    previous = _library_request(library_app, "library-previous.n_clicks", page=1)
    assert previous["library-page"]["data"] == 0
    search = _library_request(
        library_app, "library-search.value", page=1, **{"library-search": "ARTIST 24"}
    )
    assert search["library-page"]["data"] == 0
    assert "Showing 1-1 of 1" in search["library-status"]["children"]
    assert "Artist 24" in str(search["library-results"]["children"])
    empty = _library_request(
        library_app, "library-search.value", page=1, **{"library-search": "absent"}
    )
    assert "No matching observed items" in empty["library-status"]["children"]
    assert empty["library-previous"]["disabled"] is True
    assert empty["library-next"]["disabled"] is True


def test_callback_invalid_period_clears_previous_results(library_app):
    result = _library_request(
        library_app,
        "genres-period.value",
        page=1,
        **{
            "genres-period": "custom",
            "genres-dates.start_date": "2024-02-01",
            "genres-dates.end_date": "2024-01-01",
        },
    )
    assert result["library-results"]["children"] == []
    assert result["library-status"]["children"] == "Choose a valid date range."
    assert result["library-page"]["data"] == 0
    assert result["library-next"]["disabled"] is True
