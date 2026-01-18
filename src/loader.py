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
CONFIG_FILE = Path("inputs/config.csv")

class Loader:
    """Loader that parses Streaming History JSON files and stores
    intermediate artifacts on `self._*`.

    After calling `load()` the following attributes are available:
      - self._raw_records: list of raw JSON records
      - self._df: final DataFrame after fixes and timezone normalization
      - self._df_before_fix: DataFrame before fixing invalid play durations
      - self._df_filtered: DataFrame filtered by MIN_PLAY_MS
    """

    def __init__(self, data_dir: Path = DATA_DIR):
        self._data_dir = data_dir
        self._raw_records = None
        self._df = None
        self._df_before_fix = None
        self._df_filtered = None
        
        # Config controls
        self._config = {}

    def load_config(self, config_file: Path = CONFIG_FILE):
        """Load analysis configuration from CSV file.
        
        Reads toggle settings from the config file and stores them in self._config
        as a dictionary mapping toggle_name -> value.
        """
        if not config_file.exists():
            logger.warning(f"Config file not found: {config_file}. Using defaults.")
            return self
        
        config_df = pd.read_csv(config_file)
        self._config = dict(zip(config_df["toggle_name"], config_df["value"]))
        return self

    def load(self):
        start_time = time.time()
        all_records = []

        for json_file in self._data_dir.glob("Streaming_History_Audio_*.json"):
            with open(json_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                all_records.extend(data)

        logger.info(
            f"Finished loading files in {time.time() - start_time:.2f} seconds"
        )
        logger.info(f"Total records loaded: {len(all_records)}")

        df = pd.DataFrame(all_records)

        df = df.rename(columns=COLUMN_MAP)
        df = df.dropna(subset=["artistName", "trackName"])

        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)

        # Keep a copy of the DataFrame before fixing invalid play durations
        df_before_fix = df.copy()
        df = fix_invalid_play_durations(df)

        # Normalize timezone for grouping
        df["timestamp"] = df["timestamp"].dt.tz_convert("UTC").dt.tz_localize(None)

        df["date"] = df["timestamp"].dt.date
        df["month"] = df["timestamp"].dt.to_period("M")
        df["year"] = df["timestamp"].dt.year
        df_filtered = df[df["msPlayed"] >= MIN_PLAY_MS].copy()

        # Mutate self with parsed artifacts
        self._raw_records = all_records
        self._df_before_fix = df_before_fix
        self._df = df
        self._df_filtered = df_filtered

        return self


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

    # Replace invalid plays with derived time if available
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

    # Clip only the remaining invalid plays (those that couldn't be fixed with derived time)
    still_invalid_mask = df["msPlayed"] > MAX_PLAY_MS
    df.loc[still_invalid_mask, "msPlayed"] = df.loc[still_invalid_mask, "msPlayed"].clip(upper=5*60000)

    return df.drop(columns=["next_timestamp", "derived_msPlayed"])