# scripts/load_streaming_history.py
import json
import time
import logging
from pathlib import Path
import pandas as pd
import sys

# Add repo root to sys.path so Python can find src/
sys.path.append(str(Path(__file__).resolve().parent.parent))
from src.constants import MIN_PLAY_MS

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

DATA_DIR = Path("data/raw/SpotifyExtendedStreamingHistory")
PROCESSED_DIR = Path("data/processed")
PROCESSED_DIR.mkdir(exist_ok=True)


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
    # Filter short plays
    df = df[df["msPlayed"] >= MIN_PLAY_MS]

    # Add datetime helper columns
    df['ts'] = pd.to_datetime(df['ts'], utc=True)
    df['date'] = df['ts'].dt.date
    df['month'] = df['ts'].dt.to_period('M')
    df['year'] = df['ts'].dt.year

    return df


def aggregate_total_plays(df):
    total = len(df)
    logger.info(f"Total plays: {total}")
    return total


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



def main():
    logger.info("Starting aggregation step")
    df = load_streaming_history()

    # Call aggregation functions
    aggregate_total_plays(df)
    aggregate_plays_per_song(df)
    aggregate_plays_per_day(df)
    aggregate_plays_per_month(df)
    aggregate_plays_per_year(df)

    logger.info("All aggregation complete")


if __name__ == "__main__":
    main()
