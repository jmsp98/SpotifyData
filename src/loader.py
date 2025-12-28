# src/loader.py
import json
import time
import logging
from pathlib import Path
import pandas as pd
from src.constants import MIN_PLAY_MS, MAX_PLAY_MS
from src.column_map import COLUMN_MAP

logger = logging.getLogger(__name__)

DATA_DIR = Path("data/raw/SpotifyExtendedStreamingHistory")


def load_streaming_history():
    start_time = time.time()
    all_records = []

    for json_file in DATA_DIR.glob("Streaming_History_Audio_*.json"):
        with open(json_file, "r", encoding="utf-8") as f:
            data = json.load(f)
            all_records.extend(data)

    logger.info(
        f"Finished loading files in {time.time() - start_time:.2f} seconds"
    )
    logger.info(f"Total records loaded: {len(all_records)}")

    df = pd.DataFrame(all_records)

    df = df.rename(
        columns=COLUMN_MAP
    )

    df = df.dropna(subset=["artistName", "trackName"])

    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)

    df = fix_invalid_play_durations(df)

    # Normalize timezone for grouping
    df["timestamp"] = df["timestamp"].dt.tz_convert("UTC").dt.tz_localize(None)

    df["date"] = df["timestamp"].dt.date
    df["month"] = df["timestamp"].dt.to_period("M")
    df["year"] = df["timestamp"].dt.year
    df_filtered = df[df["msPlayed"] >= MIN_PLAY_MS].copy()

    return df, df_filtered


def fix_invalid_play_durations(df):
    logger.info("Checking for invalid play durations")

    df = df.sort_values("timestamp").reset_index(drop=True)

    df["next_timestamp"] = df["timestamp"].shift(-1)
    df["derived_msPlayed"] = (
        (df["next_timestamp"] - df["timestamp"]).dt.total_seconds() * 1000
    )

    invalid_mask = df["msPlayed"] > MAX_PLAY_MS
    logger.info(
        f"Found {invalid_mask.sum()} plays over {MAX_PLAY_MS / 60000:.0f} minutes"
    )

    df.loc[
        invalid_mask
        & df["derived_msPlayed"].notna()
        & (df["derived_msPlayed"] > 0),
        "msPlayed",
    ] = df.loc[
        invalid_mask
        & df["derived_msPlayed"].notna()
        & (df["derived_msPlayed"] > 0),
        "derived_msPlayed",
    ]

    df["msPlayed"] = df["msPlayed"].clip(upper=MAX_PLAY_MS)

    return df.drop(columns=["next_timestamp", "derived_msPlayed"])