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
