# scripts/load_streaming_history.py
import json
import time
import logging
from pathlib import Path
import pandas as pd
import sys

# Add repo root to sys.path so Python can find src/
sys.path.append(str(Path(__file__).resolve().parent.parent))
from src.constants import MIN_PLAY_MS, MAX_PLAY_MS
from scripts.remix_utils import add_remix_metadata, aggregate_most_played_remix_artists

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

DATA_DIR = Path("data/raw/SpotifyExtendedStreamingHistory")
PROCESSED_DIR = Path("data/processed")
PROCESSED_DIR.mkdir(exist_ok=True)


def main(include_remixes=True):
    logger.info("Starting aggregation step")
    df, dfFiltered = load_streaming_history()

    if include_remixes:
        dfFiltered = add_remix_metadata(dfFiltered)
        aggregate_most_played_remix_artists(dfFiltered, PROCESSED_DIR)
    else:
        df = df[~df["is_remix"]]

    # Summary
    play_summary(df)

    # Song-level aggregations
    aggregate_plays_per_song(dfFiltered)
    aggregate_plays_per_day(dfFiltered)
    aggregate_plays_per_month(dfFiltered)
    aggregate_plays_per_year(dfFiltered)

    # Artist-level aggregations
    aggregate_plays_per_artist(dfFiltered)
    aggregate_plays_per_artist_day(dfFiltered)
    aggregate_plays_per_artist_month(dfFiltered)
    aggregate_plays_per_artist_year(dfFiltered)

    logger.info("All aggregation complete")


def load_streaming_history():
    start_time = time.time()
    all_records = []

    logger.info("Starting to load Spotify streaming history files")
    for json_file in DATA_DIR.glob("Streaming_History_Audio_*.json"):
        with open(json_file, "r", encoding="utf-8") as f:
            data = json.load(f)
            all_records.extend(data)
        logger.info(f"Loaded {len(data)} records from {json_file.name}")

    elapsed_time = time.time() - start_time
    logger.info(f"Finished loading all files in {elapsed_time:.2f} seconds")
    logger.info(f"Total records loaded: {len(all_records)}")

    df = pd.DataFrame(all_records)

    # --- Rename columns ---
    column_map = {
        "master_metadata_track_name": "trackName",
        "master_metadata_album_artist_name": "artistName",
        "ms_played": "msPlayed",
    }
    df = df.rename(columns=column_map)

    # Drop rows without artist/track
    df = df.dropna(subset=["artistName", "trackName"])

    # Parse timestamps (timezone-aware)
    df["ts"] = pd.to_datetime(df["ts"], utc=True)

    # Fix broken durations BEFORE filtering
    df = fix_invalid_play_durations(df)

    # Normalize timestamps for grouping (remove timezone explicitly)
    df["ts"] = df["ts"].dt.tz_convert("UTC").dt.tz_localize(None)

    # Add datetime helper columns
    df["date"] = df["ts"].dt.date
    df["month"] = df["ts"].dt.to_period("M")
    df["year"] = df["ts"].dt.year

    # Filter short plays
    dfFiltered = df[df["msPlayed"] >= MIN_PLAY_MS].copy()

    return df, dfFiltered


def fix_invalid_play_durations(df):
    """
    Fix plays where msPlayed > MAX_PLAY_MS by using the
    time difference to the next track start.
    """
    logger.info("Checking for invalid play durations")

    df = df.sort_values("ts").reset_index(drop=True)

    # Next track start time
    df["next_ts"] = df["ts"].shift(-1)

    # Derived duration in ms
    df["derived_msPlayed"] = (
        (df["next_ts"] - df["ts"]).dt.total_seconds() * 1000
    )

    invalid_mask = df["msPlayed"] > MAX_PLAY_MS
    invalid_count = invalid_mask.sum()

    logger.info(f"Found {invalid_count} plays over {MAX_PLAY_MS / 60000:.0f} minutes")

    # Replace only where derived value exists and is positive
    df.loc[
        invalid_mask & df["derived_msPlayed"].notna() & (df["derived_msPlayed"] > 0),
        "msPlayed"
    ] = df.loc[
        invalid_mask & df["derived_msPlayed"].notna() & (df["derived_msPlayed"] > 0),
        "derived_msPlayed"
    ]

    # Cap anything still insane
    df["msPlayed"] = df["msPlayed"].clip(upper=MAX_PLAY_MS)

    # Cleanup
    df = df.drop(columns=["next_ts", "derived_msPlayed"])

    return df


# ---------------- Aggregation functions ----------------
def play_summary(df):
    summary = pd.DataFrame(
        [{
            "total_plays": len(df),
            "total_time_minutes": round(df["msPlayed"].sum() / 60000, 2),
            "total_time_hours": round(df["msPlayed"].sum() / 3600000, 2),
            "unique_artists": df["artistName"].nunique(),
            "unique_songs": df[["artistName", "trackName"]].drop_duplicates().shape[0],
        }]
    )
    output_path = PROCESSED_DIR / "play_summary.csv"
    summary.to_csv(output_path, index=False)
    logger.info(f"Saved play summary to {output_path}")
    return summary


def aggregate_plays_per_song(df):
    result = (
        df.groupby(["artistName", "trackName"])
        .size()
        .reset_index(name="play_count")
        .sort_values("play_count", ascending=False)
    )
    output_path = PROCESSED_DIR / "plays_per_song.csv"
    result.to_csv(output_path, index=False)
    logger.info(f"Saved plays per song to {output_path}")
    return result


def aggregate_plays_per_day(df):
    result = (
        df.groupby(["artistName", "trackName", "date"])
        .size()
        .reset_index(name="plays")
        .sort_values(["date", "plays"], ascending=[True, False])
    )
    output_path = PROCESSED_DIR / "plays_per_day.csv"
    result.to_csv(output_path, index=False)
    logger.info(f"Saved plays per day per song to {output_path}")
    return result


def aggregate_plays_per_month(df):
    result = (
        df.groupby(["artistName", "trackName", "month"])
        .size()
        .reset_index(name="plays")
        .sort_values(["month", "plays"], ascending=[True, False])
    )
    output_path = PROCESSED_DIR / "plays_per_month.csv"
    result.to_csv(output_path, index=False)
    logger.info(f"Saved plays per month per song to {output_path}")
    return result


def aggregate_plays_per_year(df):
    result = (
        df.groupby(["artistName", "trackName", "year"])
        .size()
        .reset_index(name="plays")
        .sort_values(["year", "plays"], ascending=[True, False])
    )
    output_path = PROCESSED_DIR / "plays_per_year.csv"
    result.to_csv(output_path, index=False)
    logger.info(f"Saved plays per year per song to {output_path}")
    return result


def aggregate_plays_per_artist(df):
    result = (
        df.groupby(["artistName"])
        .agg(
            play_count=("msPlayed", "size"),
            time_played_mins=("msPlayed", lambda x: x.sum() / 60000),
        )
        .reset_index()
        .sort_values("play_count", ascending=False)
    )

    output_path = PROCESSED_DIR / "plays_per_artist.csv"
    result.to_csv(output_path, index=False)
    logger.info(f"Saved total plays per artist to {output_path}")
    return result


def aggregate_plays_per_artist_day(df):
    result = (
        df.groupby(["artistName", "date"])
        .agg(
            plays=("msPlayed", "size"),
            time_played_mins=("msPlayed", lambda x: x.sum() / 60000),
        )
        .reset_index()
        .sort_values(["date", "plays"], ascending=[True, False])
    )

    output_path = PROCESSED_DIR / "plays_per_artist_day.csv"
    result.to_csv(output_path, index=False)
    logger.info(f"Saved plays per artist per day to {output_path}")
    return result


def aggregate_plays_per_artist_month(df):
    result = (
        df.groupby(["artistName", "month"])
        .agg(
            plays=("msPlayed", "size"),
            time_played_mins=("msPlayed", lambda x: x.sum() / 60000),
        )
        .reset_index()
        .sort_values(["month", "plays"], ascending=[True, False])
    )

    output_path = PROCESSED_DIR / "plays_per_artist_month.csv"
    result.to_csv(output_path, index=False)
    logger.info(f"Saved plays per artist per month to {output_path}")
    return result


def aggregate_plays_per_artist_year(df):
    result = (
        df.groupby(["artistName", "year"])
        .agg(
            plays=("msPlayed", "size"),
            time_played_mins=("msPlayed", lambda x: x.sum() / 60000),
        )
        .reset_index()
        .sort_values(["year", "plays"], ascending=[True, False])
    )

    output_path = PROCESSED_DIR / "plays_per_artist_year.csv"
    result.to_csv(output_path, index=False)
    logger.info(f"Saved plays per artist per year to {output_path}")
    return result


if __name__ == "__main__":
    main()
