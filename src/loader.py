# src/loader.py
import json
import time
import logging
from pathlib import Path
import pandas as pd
from src.constants import MIN_PLAY_MS, MAX_PLAY_MS
from src.column_map import COLUMN_MAP
from src.text_utils import normalise_remix_delimiters, extract_featured_artist

logger = logging.getLogger(__name__)

DATA_DIR = Path("data/raw/SpotifyExtendedStreamingHistory")
CONFIG_FILE = Path("inputs/config.csv")

class Loader:
    """Loads and processes Spotify streaming history from JSON files.

    Reads JSON files from specified directory, normalises column names, fixes invalid
    play durations, normalises track names for grouping, and prepares filtered datasets.
    Artifacts stored on instance attributes.
    
    Attributes after calling load():
      - _raw_records: List of raw JSON records
      - _df: Final DataFrame after fixes, normalisation, and timezone handling
      - _df_filtered: DataFrame filtered by MIN_PLAY_MS
      - _normalisation_changes: Sorted list of unique track names that were normalised
    """

    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        """Initialise loader with data directory.
        
        :param data_dir: Path to directory containing streaming history JSON files
        """
        self._data_dir = data_dir
        self._raw_records = None
        self._all_plays = None
        self._valid_plays = None
        self._config = {}
        self._normalisation_changes = None

    def load_config(self, config_file: Path = CONFIG_FILE) -> 'Loader':
        """Load analysis configuration from CSV file.
        
        :param config_file: Path to configuration CSV file
        :return: Self for method chaining
        """
        if not config_file.exists():
            logger.warning(f"Config file not found: {config_file}. Using defaults.")
            return self
        
        config_df = pd.read_csv(config_file)
        self._config = dict(zip(config_df["toggle_name"], config_df["value"]))
        return self

    def load(self) -> 'Loader':
        """Load streaming history JSON files and prepare datasets.
        
        :return: Self for method chaining
        """
        start_time = time.time()
        
        all_records = self._read_json_files()
        
        elapsed_time = time.time() - start_time
        logger.info(f"Finished loading files in {elapsed_time:.2f} seconds")
        logger.info(f"Total records loaded: {len(all_records)}")

        df = pd.DataFrame(all_records)
        df = self._normalise_columns(df)
        df = self._parse_timestamps(df)
        df = self._normalise_track_names(df)
        df = self._add_featured_artist(df)
        
        df = self._fix_invalid_durations(df)
        
        df = self._normalise_timezone(df)
        df = self._add_date_columns(df)
        df_filtered = self._filter_by_minimum_duration(df)

        self._raw_records = all_records
        self._all_plays = df
        self._valid_plays = df_filtered

        return self
    
    def _read_json_files(self) -> list[dict]:
        """Read all streaming history JSON files from data directory.
        
        :return: List of all records from JSON files
        """
        all_records = []
        
        json_files = self._data_dir.glob("Streaming_History_Audio_*.json")
        for json_file in json_files:
            with open(json_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                all_records.extend(data)
        
        return all_records
    
    def _normalise_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """Rename columns and drop rows with missing critical data.
        
        :param df: Raw DataFrame from JSON
        :return: DataFrame with normalised columns
        """
        df = df.rename(columns=COLUMN_MAP)
        df = df.dropna(subset=["artistName", "trackName"])
        return df
    
    def _parse_timestamps(self, df: pd.DataFrame) -> pd.DataFrame:
        """Parse timestamp strings to datetime objects.
        
        :param df: DataFrame with timestamp column
        :return: DataFrame with parsed timestamps
        """
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
        return df
    
    def _normalise_track_names(self, df: pd.DataFrame) -> pd.DataFrame:
        """Normalise remix delimiter formats in trackName column.
        
        :param df: DataFrame with trackName column
        :return: DataFrame with normalised trackName values
        """
        original_track_names = df['trackName'].copy()
        df['trackName'] = df['trackName'].apply(normalise_remix_delimiters)
        
        changed_mask = original_track_names != df['trackName']
        changed_tracks = original_track_names[changed_mask].unique().tolist()
        self._normalisation_changes = sorted(changed_tracks) if changed_tracks else []
        
        return df
    
    def _add_featured_artist(self, df: pd.DataFrame) -> pd.DataFrame:
        """Extract and add featuredArtist column from trackName.
        
        :param df: DataFrame with trackName column
        :return: DataFrame with featuredArtist column added
        """
        df['featuredArtist'] = df['trackName'].apply(extract_featured_artist)
        return df
    
    def _fix_invalid_durations(self, df: pd.DataFrame) -> pd.DataFrame:
        """Fix play durations that exceed maximum threshold.
        
        :param df: DataFrame with msPlayed and timestamp columns
        :return: DataFrame with corrected play durations
        """
        df = df.sort_values("timestamp").reset_index(drop=True)
        
        df = self._calculate_derived_durations(df)
        df = self._replace_invalid_with_derived(df)
        df = self._clip_remaining_invalid_durations(df)
        
        df = df.drop(columns=["next_timestamp", "derived_msPlayed"])
        return df
    
    def _calculate_derived_durations(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate play duration from time between consecutive plays.
        
        :param df: Sorted DataFrame with timestamp column
        :return: DataFrame with derived_msPlayed column
        """
        df["next_timestamp"] = df["timestamp"].shift(-1)
        time_difference = (df["next_timestamp"] - df["timestamp"]).dt.total_seconds() * 1000
        df["derived_msPlayed"] = time_difference
        return df
    
    def _replace_invalid_with_derived(self, df: pd.DataFrame) -> pd.DataFrame:
        """Replace invalid play durations with derived durations where possible.
        
        :param df: DataFrame with msPlayed and derived_msPlayed columns
        :return: DataFrame with corrected msPlayed values
        """
        invalid_mask = df["msPlayed"] > MAX_PLAY_MS
        logger.info(f"Found {invalid_mask.sum()} plays over {MAX_PLAY_MS / 60000:.0f} minutes")
        
        can_replace_mask = (
            invalid_mask
            & df["derived_msPlayed"].notna()
            & (df["derived_msPlayed"] > 0)
        )
        
        df.loc[can_replace_mask, "msPlayed"] = df.loc[can_replace_mask, "derived_msPlayed"]
        return df
    
    def _clip_remaining_invalid_durations(self, df: pd.DataFrame) -> pd.DataFrame:
        """Clip play durations that are still invalid after replacement attempt.
        
        :param df: DataFrame with corrected msPlayed column
        :return: DataFrame with clipped msPlayed values
        """
        still_invalid_mask = df["msPlayed"] > MAX_PLAY_MS
        clipped_values = df.loc[still_invalid_mask, "msPlayed"].clip(upper=5*60000)
        df.loc[still_invalid_mask, "msPlayed"] = clipped_values
        return df
    
    def _normalise_timezone(self, df: pd.DataFrame) -> pd.DataFrame:
        """Convert timestamps to UTC and remove timezone info for grouping.
        
        :param df: DataFrame with timezone-aware timestamps
        :return: DataFrame with timezone-naive UTC timestamps
        """
        df["timestamp"] = df["timestamp"].dt.tz_convert("UTC").dt.tz_localize(None)
        return df
    
    def _add_date_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add date, month, and year columns derived from timestamp.
        
        :param df: DataFrame with timestamp column
        :return: DataFrame with date columns
        """
        df["date"] = df["timestamp"].dt.date
        df["month"] = df["timestamp"].dt.to_period("M")
        df["year"] = df["timestamp"].dt.year
        return df
    
    def _filter_by_minimum_duration(self, df: pd.DataFrame) -> pd.DataFrame:
        """Filter to plays meeting minimum duration threshold.
        
        :param df: DataFrame with msPlayed column
        :return: Filtered DataFrame copy
        """
        df_filtered = df[df["msPlayed"] >= MIN_PLAY_MS].copy()
        return df_filtered
    