# src/loader.py
import json
import time
import logging
from pathlib import Path
import pandas as pd

logger = logging.getLogger(__name__)

DATA_DIR = Path("data/raw/SpotifyExtendedStreamingHistory")


class Loader:
    """Loads Spotify streaming history from JSON files.

    Reads JSON files from specified directory.
    Does not perform any data transformation - use DataPreprocessor for that.

    Attributes after calling load():
      - _raw_records: List of all raw JSON records
      - _raw_dataframe: Raw DataFrame from JSON records
    """

    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        """Initialise loader with data directory.

        :param data_dir: Path to directory containing streaming history JSON files
        """
        self._data_dir = data_dir
        self._raw_records = None
        self._raw_dataframe = None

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

        json_files = sorted(self._data_dir.glob("Streaming_History_Audio_*.json"))
        if not json_files:
            raise FileNotFoundError(
                "No Spotify listening history found. Copy your "
                "Streaming_History_Audio_*.json files into "
                f"{self._data_dir.resolve()}"
            )
        for json_file in json_files:
            with open(json_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                all_records.extend(data)

        return all_records

    @property
    def raw_records(self) -> list[dict] | None:
        """Raw records loaded from JSON files."""
        return self._raw_records

    @property
    def raw_dataframe(self) -> pd.DataFrame | None:
        """Raw DataFrame built from loaded records."""
        return self._raw_dataframe
