# src/aggregations.py
import pandas as pd


def play_summary(df):
    return pd.DataFrame(
        [{
            "total_plays": len(df),
            "total_time_minutes": round(df["msPlayed"].sum() / 60000, 2),
            "total_time_hours": round(df["msPlayed"].sum() / 3600000, 2),
            "unique_artists": df["artistName"].nunique(),
            "unique_songs": df[["artistName", "trackName"]]
                .drop_duplicates()
                .shape[0],
        }]
    )


def plays_per_song(df):
    return (
        df.groupby(["artistName", "trackName"])
        .size()
        .reset_index(name="play_count")
        .sort_values("play_count", ascending=False)
    )


def plays_per_day(df):
    return (
        df.groupby(["artistName", "trackName", "date"])
        .size()
        .reset_index(name="plays")
        .sort_values(["date", "plays"], ascending=[True, False])
    )


def plays_per_month(df):
    return (
        df.groupby(["artistName", "trackName", "month"])
        .size()
        .reset_index(name="plays")
        .sort_values(["month", "plays"], ascending=[True, False])
    )


def plays_per_year(df):
    return (
        df.groupby(["artistName", "trackName", "year"])
        .size()
        .reset_index(name="plays")
        .sort_values(["year", "plays"], ascending=[True, False])
    )


def plays_per_artist(df):
    return (
        df.groupby("artistName")
        .agg(
            play_count=("msPlayed", "size"),
            time_played_mins=("msPlayed", lambda x: x.sum() / 60000),
        )
        .reset_index()
        .sort_values("play_count", ascending=False)
    )


def plays_per_artist_day(df):
    return (
        df.groupby(["artistName", "date"])
        .agg(
            plays=("msPlayed", "size"),
            time_played_mins=("msPlayed", lambda x: x.sum() / 60000),
        )
        .reset_index()
        .sort_values(["date", "plays"], ascending=[True, False])
    )


def plays_per_artist_month(df):
    return (
        df.groupby(["artistName", "month"])
        .agg(
            plays=("msPlayed", "size"),
            time_played_mins=("msPlayed", lambda x: x.sum() / 60000),
        )
        .reset_index()
        .sort_values(["month", "plays"], ascending=[True, False])
    )


def plays_per_artist_year(df):
    return (
        df.groupby(["artistName", "year"])
        .agg(
            plays=("msPlayed", "size"),
            time_played_mins=("msPlayed", lambda x: x.sum() / 60000),
        )
        .reset_index()
        .sort_values(["year", "plays"], ascending=[True, False])
    )


class Aggregator:
    """Stateful aggregator that stores computed DataFrames on `self._*` attributes.

    Usage:
        agg = Aggregator(df, df_filtered)
        agg.compute_all()
        # results available as agg._plays_per_song, etc.
    """

    def __init__(self, df: pd.DataFrame, df_filtered: pd.DataFrame):
        self._df = df
        self._df_filtered = df_filtered

        self._play_summary = None
        self._plays_per_song = None
        self._plays_per_day = None
        self._plays_per_month = None
        self._plays_per_year = None

        self._plays_per_artist = None
        self._plays_per_artist_day = None
        self._plays_per_artist_month = None
        self._plays_per_artist_year = None

    def compute_all(self):
        self._play_summary = play_summary(self._df)

        self._plays_per_song = plays_per_song(self._df_filtered)
        self._plays_per_day = plays_per_day(self._df_filtered)
        self._plays_per_month = plays_per_month(self._df_filtered)
        self._plays_per_year = plays_per_year(self._df_filtered)

        self._plays_per_artist = plays_per_artist(self._df_filtered)
        self._plays_per_artist_day = plays_per_artist_day(self._df_filtered)
        self._plays_per_artist_month = plays_per_artist_month(self._df_filtered)
        self._plays_per_artist_year = plays_per_artist_year(self._df_filtered)

        return self

    def compute_plays_per_song(self):
        self._plays_per_song = plays_per_song(self._df_filtered)
        return self._plays_per_song

