# src/loader.py
import json
import hashlib
import io
import time
import logging
from collections.abc import Iterator
from pathlib import Path
import pandas as pd

from src.pipeline.import_overlap import (
    _summarise_parsed_import_overlap,
    _validate_history_rows,
)
from src.pipeline.sources import SourceChangedError, source_files, update_source_hash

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
        self._source_hash: str | None = None
        self._source_digests: list[tuple[str, str]] = []
        self._import_overlap: dict | None = None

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

        self._source_hash = None
        self._source_digests = []
        self._import_overlap = None
        json_files = source_files(self._data_dir)
        if not json_files:
            raise FileNotFoundError(
                "No Spotify listening history found. Copy your "
                "Streaming_History_Audio_*.json files into "
                f"{self._data_dir.resolve()}"
            )
        hasher = hashlib.sha256()
        digests = []

        def read_contents() -> Iterator[tuple[str, object]]:
            for json_file in json_files:
                try:
                    contents = json_file.read_bytes()
                except FileNotFoundError:
                    if source_files(self._data_dir) != json_files:
                        raise SourceChangedError() from None
                    raise
                digest = update_source_hash(hasher, json_file, contents)
                digests.append((json_file.name, digest))
                # Preserve the loader's UTF-8 and JSON error semantics.
                data = json.load(io.StringIO(contents.decode("utf-8"), newline=None))
                del contents
                if len(json_files) == 1:
                    _validate_history_rows(data)
                yield digest, data
                all_records.extend(data)

        if len(json_files) == 1:
            for _ in read_contents():
                pass
            overlap = {"files": [], "identical_groups": [], "overlapping_pairs": []}
        else:
            overlap = _summarise_parsed_import_overlap(read_contents())

        if source_files(self._data_dir) != json_files:
            raise SourceChangedError()
        self._source_hash = hasher.hexdigest()
        self._source_digests = digests
        self._import_overlap = overlap

        return all_records

    @property
    def source_hash(self) -> str | None:
        """Identity of the filenames and exact bytes parsed by the last load."""
        return self._source_hash

    @property
    def source_digests(self) -> list[tuple[str, str]]:
        """Ordered filename and byte digest pairs from the last successful load."""
        return self._source_digests.copy()

    @property
    def import_overlap(self) -> dict | None:
        """Privacy-limited overlap summary from the last successful load."""
        return self._import_overlap

    @property
    def raw_records(self) -> list[dict] | None:
        """Raw records loaded from JSON files."""
        return self._raw_records

    @property
    def raw_dataframe(self) -> pd.DataFrame | None:
        """Raw DataFrame built from loaded records."""
        return self._raw_dataframe
