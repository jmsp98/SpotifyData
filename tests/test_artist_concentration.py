"""Synthetic tests for artist-credit concentration."""

import json

import pandas as pd

from src.dashboard.artist_concentration import build_artist_concentration
from src.dashboard.tabs.artists import ArtistsTab
from src.pipeline.aggregations import Aggregator
from src.pipeline.period import select_period
from src.pipeline.preprocessor import DataPreprocessor


def _text(component):
    return json.dumps(component, default=lambda value: value.to_plotly_json())


def test_concentration_counts_expanded_credit_rows_and_includes_cutoff_ties():
    expanded = pd.DataFrame(
        {
            "artistName": ["Alpha"] * 4
            + ["Beta"] * 3
            + ["Gamma"] * 2
            + ["Delta"] * 2
            + ["Epsilon"] * 2
            + ["Zeta"] * 2
            + [f"Artist {i}" for i in range(6)]
        }
    )
    text = _text(build_artist_concentration(expanded))
    assert "15 of 21 artist-credit rows (71.4%)" in text
    assert "leading 6 artists" in text
    assert "21 of 21 artist-credit rows (100.0%)" in text
    assert "leading 12 artists" in text
    assert "not a share of distinct plays or listening time" in text


def test_empty_and_sparse_ranked_credits():
    empty = _text(build_artist_concentration(pd.DataFrame({"artistName": []})))
    assert "shares are unavailable" in empty
    assert "0.0%" not in empty

    sparse = _text(
        build_artist_concentration(pd.DataFrame({"artistName": ["A", "A", None]}))
    )
    assert sparse.count("2 of 2 artist-credit rows (100.0%)") == 2
    assert "leading 1 artist," in sparse


def test_concentration_section_has_an_accessible_name():
    section = build_artist_concentration(pd.DataFrame({"artistName": ["A"]}))
    assert getattr(section, "aria-labelledby") == section.children[0].id
    assert section.children[0].children == "Artist concentration"


def test_ties_do_not_include_artists_below_the_cutoff():
    expanded = pd.DataFrame(
        {
            "artistName": [f"Artist {i}" for i in range(11) for _ in range(2)]
            + ["Less played"]
        }
    )
    text = _text(build_artist_concentration(expanded))
    assert text.count("22 of 23 artist-credit rows (95.7%)") == 2
    assert text.count("leading 11 artists") == 2


def test_five_and_ten_use_separate_rank_cutoffs():
    expanded = pd.DataFrame(
        {"artistName": [f"Artist {i}" for i in range(12) for _ in range(12 - i)]}
    )
    text = _text(build_artist_concentration(expanded))
    assert "Top 5: 50 of 78 artist-credit rows (64.1%)" in text
    assert "Top 10: 75 of 78 artist-credit rows (96.2%)" in text


def test_existing_featured_and_remix_expansion_is_not_deduplicated():
    collaboration = {
        "timestamp": pd.Timestamp("2024-01-01"),
        "date": pd.Timestamp("2024-01-01").date(),
        "year": 2024,
        "artistName": "A",
        "trackName": "Collaboration",
        "albumName": "Album",
        "featuredArtist": "B & C",
        "remixArtist": "B",
        "msPlayed": 60000,
    }
    records = pd.DataFrame(
        [collaboration, collaboration.copy()]
        + [
            {
                **collaboration,
                "artistName": name,
                "featuredArtist": "",
                "remixArtist": None,
            }
            for name in ("D", "E", "F", "G")
        ]
    )
    agg = Aggregator(records, records).compute_all()
    assert len(records) == 6
    assert agg.expanded_valid_plays_df.groupby("artistName").size().to_dict() == {
        "A": 2,
        "B": 8,
        "C": 2,
        "D": 1,
        "E": 1,
        "F": 1,
        "G": 1,
    }
    text = _text(build_artist_concentration(agg.expanded_valid_plays_df))
    assert "16 of 16 artist-credit rows (100.0%)" in text
    assert "leading 7 artists" in text


def _pipeline_data(records):
    preprocessor = DataPreprocessor().process(pd.DataFrame(records))
    all_records = preprocessor.all_plays
    included = all_records.loc[all_records["msPlayed"].notna()].copy()
    valid = preprocessor.valid_plays
    agg = Aggregator(included, valid).compute_all()
    return {
        "records": included,
        "valid_plays": valid,
        "expanded_records": agg.expanded_records_df,
        "expanded_valid_plays": agg.expanded_valid_plays_df,
        "overlong_records": preprocessor.overlong_records,
        "unknown_duration_timestamps": all_records.loc[
            all_records["msPlayed"].isna(), ["timestamp"]
        ],
        "plays_per_artist": agg.plays_per_artist_df,
        "plays_per_artist_day": agg.plays_per_artist_day_df,
        "plays_per_artist_year": agg.plays_per_artist_year_df,
        "plays_per_song": agg.plays_per_song_df,
        "plays_per_year": agg.plays_per_year_df,
        "plays_per_album": agg.plays_per_album_df,
        "plays_per_album_year": agg.plays_per_album_year_df,
    }


def _record(timestamp, artist, title, duration, skipped=False):
    return {
        "ts": timestamp,
        "conn_country": "GB",
        "master_metadata_album_artist_name": artist,
        "master_metadata_track_name": title,
        "master_metadata_album_album_name": "Album",
        "ms_played": duration,
        "skipped": skipped,
    }


class _Callbacks:
    def __init__(self):
        self.callbacks = {}

    def callback(self, *args, **kwargs):
        def register(function):
            if isinstance(args[0].component_id, str):
                self.callbacks[args[0].component_id] = function
            return function

        return register


def test_artist_callback_uses_expanded_credits_and_utc_periods():
    records = [
        _record("2024-01-01T00:15:00+01:00", "Alpha", "Duet (feat. Beta)", 30000, True),
        _record("2024-01-01T00:00:00Z", "Alpha", "Solo", 3600000),
        _record("2024-01-02T00:00:00Z", "Beta", "Other", 29999),
        _record("2024-01-02T00:00:00Z", "Gamma", "Overlong", 3600001),
        _record("2024-01-02T00:00:00Z", "Gamma", "Unknown", None),
        _record("2024-02-01T00:00:00Z", "Beta", "Other", 30000),
    ]
    data = _pipeline_data(records)
    app = _Callbacks()
    tab = ArtistsTab(data)
    tab.register_callbacks(app)
    update = app.callbacks["artists-results"]

    all_time = _text(update("all", None, None, None))
    assert all_time.count("4 of 4 artist-credit rows (100.0%)") == 2
    assert "leading 2 artists" in all_time

    january = _text(update("custom", None, "2024-01-01", "2024-01-31"))
    assert january.count("1 of 1 artist-credit rows (100.0%)") == 2
    assert "leading 1 artist," in january
    previous = _text(update("year", 2023, None, None))
    assert previous.count("2 of 2 artist-credit rows (100.0%)") == 2
    assert "leading 2 artists" in previous
    assert "No included listening with qualifying plays" in _text(
        update("custom", None, "2024-01-02", "2024-01-02")
    )
    assert "Choose a valid date range" in _text(update("custom", None, None, None))


def test_shared_period_provider_refreshes_concentration():
    data = _pipeline_data(
        [
            _record("2023-01-01T00:00:00Z", "Alpha", "One", 30000),
            _record("2024-01-01T00:00:00Z", "Beta", "Two", 30000),
            _record("2024-01-02T00:00:00Z", "Beta", "Two", 30000),
        ]
    )
    app = _Callbacks()
    ArtistsTab(
        data,
        period_provider=lambda period, **kwargs: select_period(data, period, **kwargs),
    ).register_callbacks(app)
    update = app.callbacks["artists-results"]
    assert "3 of 3 artist-credit rows" in _text(update("all", None, None, None))
    assert "2 of 2 artist-credit rows" in _text(update("year", 2024, None, None))
    assert "1 of 1 artist-credit rows" in _text(update("year", 2023, None, None))


def test_all_time_without_qualifying_plays_displays_unavailable():
    data = _pipeline_data([_record("2024-01-01T00:00:00Z", "Alpha", "One", 29999)])
    tab = ArtistsTab(data)
    app = _Callbacks()
    tab.register_callbacks(app)
    for result in (
        tab.get_layout(),
        app.callbacks["artists-results"]("all", None, None, None),
    ):
        text = _text(result)
        assert "shares are unavailable" in text
        assert "No included listening with qualifying plays" in text


def test_empty_year_shows_unavailable_concentration_and_recovers():
    data = _pipeline_data(
        [
            _record("2023-01-01T00:00:00Z", "Alpha", "One", 29999),
            _record("2024-01-01T00:00:00Z", "Beta", "Two", 30000),
        ]
    )
    app = _Callbacks()
    ArtistsTab(data).register_callbacks(app)
    update = app.callbacks["artists-results"]

    for year in (2023, 2022):
        text = _text(update("year", year, None, None))
        assert "Artist concentration" in text
        assert (
            "No ranked artist-credit rows in this period; shares are unavailable"
            in text
        )
        assert "No included listening with qualifying plays" in text
        assert "Top 5:" not in text and "Top 10:" not in text
    assert "1 of 1 artist-credit rows (100.0%)" in _text(
        update("year", 2024, None, None)
    )
