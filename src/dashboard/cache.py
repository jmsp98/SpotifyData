"""Data caching with hash-based invalidation for the dashboard.

Hashes raw data files and stores processed DataFrames to disk so the
pipeline only re-runs when the underlying data changes (or when the
user passes ``--reprocess``).
"""

import hashlib
import logging
import pickle
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

RAW_DATA_DIR = Path("data/raw/SpotifyExtendedStreamingHistory")
CACHE_DIR = Path("data/cache")
CACHE_FILE = CACHE_DIR / "pipeline_cache.pkl"
HASH_FILE = CACHE_DIR / "data_hash.txt"
CACHE_VERSION = "listening-rules-v4"


def compute_raw_data_hash(data_dir: Path = RAW_DATA_DIR) -> str:
    """Compute a single SHA-256 hash over all raw JSON files.

    Files are sorted by name to guarantee a deterministic order.

    :param data_dir: Directory containing the Spotify JSON exports
    :return: Hex-encoded SHA-256 digest
    """
    hasher = hashlib.sha256()
    json_files = sorted(data_dir.glob("Streaming_History_Audio_*.json"))

    for json_file in json_files:
        hasher.update(json_file.name.encode())
        hasher.update(json_file.read_bytes())

    return hasher.hexdigest()


def is_cache_valid(data_dir: Path = RAW_DATA_DIR) -> bool:
    """Check whether the cached pipeline output is still valid.

    :param data_dir: Directory containing raw data files
    :return: True if cache exists and data has not changed
    """
    if not CACHE_FILE.exists() or not HASH_FILE.exists():
        return False

    stored_hash = HASH_FILE.read_text().strip()
    current_hash = compute_raw_data_hash(data_dir)
    return stored_hash == f"{CACHE_VERSION}:{current_hash}"


def save_cache(pipeline_data: dict, data_dir: Path = RAW_DATA_DIR) -> None:
    """Persist pipeline results and the corresponding data hash.

    :param pipeline_data: Dictionary of name -> DataFrame / object pairs
    :param data_dir: Directory containing raw data files (for hashing)
    """
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    current_hash = compute_raw_data_hash(data_dir)

    with open(CACHE_FILE, "wb") as f:
        pickle.dump(pipeline_data, f, protocol=pickle.HIGHEST_PROTOCOL)

    HASH_FILE.write_text(f"{CACHE_VERSION}:{current_hash}")
    logger.info("Pipeline cache saved to %s", CACHE_FILE)


def load_cache() -> Optional[dict]:
    """Load cached pipeline results from disk.

    :return: Dictionary of cached DataFrames / objects, or None on failure
    """
    if not CACHE_FILE.exists():
        return None

    try:
        with open(CACHE_FILE, "rb") as f:
            data = pickle.load(f)
        logger.info("Loaded pipeline cache from %s", CACHE_FILE)
        return data
    except Exception as exc:
        logger.warning("Failed to load cache: %s", exc)
        return None
