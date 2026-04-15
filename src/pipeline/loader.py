# src/loader.py
import json
import time
import logging
from pathlib import Path
import pandas as pd

logger = logging.getLogger(__name__)

DATA_DIR = Path("data/raw/SpotifyExtendedStreamingHistory")
CONFIG_FILE = Path("inputs/config.csv")

DEFAULT_CONFIG = {
    "adjust_timezone": False,
    "include_featured_artists": False,
    "include_remix_artists": False,
    "calculate_remix_data": False,
}


class Loader:
    """Loads Spotify streaming history from JSON files and configuration.

    Reads JSON files from specified directory and loads configuration settings.
    Does not perform any data transformation - use DataPreprocessor for that.

    Attributes after calling load():
      - _raw_records: List of all raw JSON records
      - _raw_dataframe: Raw DataFrame from JSON records
      - _config: Dictionary of configuration toggles
    """

    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        """Initialise loader with data directory.

        :param data_dir: Path to directory containing streaming history JSON files
        """
        self._data_dir = data_dir
        self._raw_records = None
        self._raw_dataframe = None
        self._config = DEFAULT_CONFIG.copy()

    def load_config(self, config_file: Path = CONFIG_FILE) -> "Loader":
        """Load analysis configuration from CSV file.

        :param config_file: Path to configuration CSV file
        :return: Self for method chaining
        """
        self._config = DEFAULT_CONFIG.copy()

        if not config_file.exists():
            logger.warning(f"Config file not found: {config_file}. Using defaults.")
            return self

        config_df = pd.read_csv(config_file)
        for _, row in config_df.iterrows():
            toggle_name = str(row["toggle_name"])
            raw_value = row["value"]

            if toggle_name not in self._config:
                logger.warning("Unknown config toggle '%s' ignored", toggle_name)
                continue

            self._config[toggle_name] = self._parse_bool_toggle(raw_value)

        return self

    def _parse_bool_toggle(self, value: object) -> bool:
        """Parse config toggle values to booleans.

        Accepts common boolean/int/string representations.

        :param value: Raw config value from CSV
        :return: Parsed boolean value
        """
        if isinstance(value, bool):
            return value

        if pd.isna(value):
            return False

        if isinstance(value, (int, float)):
            return bool(int(value))

        text = str(value).strip().lower()
        if text in {"1", "true", "yes", "y", "on"}:
            return True
        if text in {"0", "false", "no", "n", "off", ""}:
            return False

        logger.warning("Unrecognised toggle value '%s'; defaulting to False", value)
        return False

    def load(self) -> "Loader":
        """Load streaming history JSON files.

        :return: Self for method chaining
        """
        start_time = time.time()

        all_records = self._read_json_files()

        elapsed_time = time.time() - start_time
        logger.info(f"Finished loading files in {elapsed_time:.2f} seconds")
        logger.info(f"Total records loaded: {len(all_records)}")

        self._raw_records = all_records
        self._raw_dataframe = pd.DataFrame(all_records)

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

    @property
    def config(self) -> dict[str, bool]:
        """Loaded configuration dictionary."""
        return self._config

    @property
    def raw_records(self) -> list[dict] | None:
        """Raw records loaded from JSON files."""
        return self._raw_records

    @property
    def raw_dataframe(self) -> pd.DataFrame | None:
        """Raw DataFrame built from loaded records."""
        return self._raw_dataframe
