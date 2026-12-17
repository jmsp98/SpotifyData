"""Data caching with hash-based invalidation for the dashboard.

Hashes raw data files and stores processed DataFrames to disk so the
pipeline only re-runs when the underlying data changes (or when the
user passes ``--reprocess``).

Cached output is only trusted when its metadata carries the current
``CACHE_SCHEMA_VERSION`` and matches the raw-data hash. Caches written by
older versions (which may hold IP addresses) are therefore rebuilt, and
IP fields are removed from any frame before it is written or returned.
"""

import hashlib
import json
import logging
import pickle
from pathlib import Path
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)

RAW_DATA_DIR = Path("data/raw/SpotifyExtendedStreamingHistory")
CACHE_DIR = Path("data/cache")
CACHE_FILE = CACHE_DIR / "pipeline_cache.pkl"
HASH_FILE = CACHE_DIR / "data_hash.txt"

# Bump whenever the shape, counting or privacy rules of cached output change.
CACHE_SCHEMA_VERSION = 8
# Column names that must never be stored in the cache.
IP_FIELDS = ("ipAddress", "ip_addr")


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


def _read_metadata(cache_dir: Path) -> Optional[dict]:
    """Read the cache metadata file, returning None if absent or unreadable.

    :param cache_dir: Directory containing cache files
    :return: Parsed metadata dictionary, or None
    """
    hash_file = cache_dir / HASH_FILE.name
    if not hash_file.exists():
        return None
    try:
        metadata = json.loads(hash_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return metadata if isinstance(metadata, dict) else None


def is_cache_valid(
    data_dir: Path = RAW_DATA_DIR,
    cache_dir: Path = CACHE_DIR,
    enrichment_fingerprint: str | None = None,
) -> bool:
    """Check whether the cached pipeline output is still valid.

    :param data_dir: Directory containing raw data files
    :param cache_dir: Directory containing cache files
    :param enrichment_fingerprint: Non-sensitive digest or revision of the exact
        enrichment input, if enabled; change it whenever that input changes
    :return: True if cache exists, uses the current schema and data has not changed
    """
    if not (cache_dir / CACHE_FILE.name).exists():
        return False

    metadata = _read_metadata(cache_dir)
    if metadata is None or metadata.get("schema_version") != CACHE_SCHEMA_VERSION:
        return False

    return (
        metadata.get("data_hash") == compute_raw_data_hash(data_dir)
        and metadata.get("enrichment_fingerprint") == enrichment_fingerprint
    )


def _without_ip_fields(pipeline_data: dict) -> dict:
    """Return a copy of the pipeline output with IP columns removed from frames.

    :param pipeline_data: Dictionary of name -> DataFrame / object pairs
    :return: New dictionary safe to persist
    """
    cleaned = {}
    for name, value in pipeline_data.items():
        if isinstance(value, pd.DataFrame):
            present = [field for field in IP_FIELDS if field in value.columns]
            value = value.drop(columns=present) if present else value
        cleaned[name] = value
    return cleaned


def _contains_ip_fields(pipeline_data: dict) -> bool:
    """Report whether any DataFrame in the cached output exposes an IP column.

    :param pipeline_data: Dictionary of name -> DataFrame / object pairs
    :return: True if an IP field is present
    """
    return any(
        isinstance(value, pd.DataFrame)
        and any(field in value.columns for field in IP_FIELDS)
        for value in pipeline_data.values()
    )


def save_cache(
    pipeline_data: dict,
    data_dir: Path = RAW_DATA_DIR,
    cache_dir: Path = CACHE_DIR,
    enrichment_fingerprint: str | None = None,
) -> None:
    """Persist pipeline results and the corresponding metadata.

    Metadata is removed before the pickle is written, so an interrupted save
    leaves no cache that could be mistaken for a valid one.

    :param pipeline_data: Dictionary of name -> DataFrame / object pairs
    :param data_dir: Directory containing raw data files (for hashing)
    :param cache_dir: Directory in which to store cache files
    :param enrichment_fingerprint: Non-sensitive digest or revision of the exact
        enrichment input, if enabled; use the same value when checking validity
    """
    cache_dir.mkdir(parents=True, exist_ok=True)
    current_hash = compute_raw_data_hash(data_dir)
    cache_file = cache_dir / CACHE_FILE.name
    hash_file = cache_dir / HASH_FILE.name

    hash_file.unlink(missing_ok=True)
    with open(cache_file, "wb") as f:
        pickle.dump(
            _without_ip_fields(pipeline_data), f, protocol=pickle.HIGHEST_PROTOCOL
        )

    metadata = {
        "schema_version": CACHE_SCHEMA_VERSION,
        "data_hash": current_hash,
        "enrichment_fingerprint": enrichment_fingerprint,
    }
    hash_file.write_text(json.dumps(metadata), encoding="utf-8")
    logger.info("Pipeline cache saved to %s", cache_file)


def load_cache(cache_dir: Path = CACHE_DIR) -> Optional[dict]:
    """Load cached pipeline results from disk.

    Call is_cache_valid with the current inputs before using the result.

    :param cache_dir: Directory containing cache files
    :return: Dictionary of cached DataFrames / objects, or None on failure
    """
    cache_file = cache_dir / CACHE_FILE.name
    if not cache_file.exists():
        return None

    # Check the schema before unpickling so legacy files are never deserialised.
    metadata = _read_metadata(cache_dir)
    if metadata is None or metadata.get("schema_version") != CACHE_SCHEMA_VERSION:
        logger.warning("Cache rejected: outdated or missing metadata")
        return None

    try:
        with open(cache_file, "rb") as f:
            data = pickle.load(f)
    except Exception as exc:
        logger.warning("Failed to load cache: %s", exc)
        return None

    if not isinstance(data, dict) or _contains_ip_fields(data):
        logger.warning("Cache rejected: unexpected contents; it will be rebuilt")
        return None

    logger.info("Loaded pipeline cache from %s", cache_file)
    return data
