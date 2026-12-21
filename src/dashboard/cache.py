"""Data caching with hash-based invalidation for the dashboard.

Hashes raw data files and stores processed DataFrames to disk so the
pipeline only re-runs when the underlying data changes (or when the
user passes ``--reprocess``).

Cached output is only trusted when its metadata carries the current
``CACHE_SCHEMA_VERSION`` and matches the identity of the parsed source bytes.
Caches written by older versions (which may hold IP addresses) are therefore
rebuilt, and IP fields are removed before a frame is written or returned.
"""

import json
import logging
import os
import pickle
import tempfile
from pathlib import Path
from typing import BinaryIO, Optional

import pandas as pd

from src.pipeline.sources import SourceChangedError, compute_source_hash

logger = logging.getLogger(__name__)

RAW_DATA_DIR = Path("data/raw/SpotifyExtendedStreamingHistory")
CACHE_DIR = Path("data/cache")
CACHE_FILE = CACHE_DIR / "pipeline_cache.pkl"
HASH_FILE = CACHE_DIR / "data_hash.txt"

# Bump whenever the shape, counting or privacy rules of cached output change.
CACHE_SCHEMA_VERSION = 13
# Column names that must never be stored in the cache.
IP_FIELDS = ("ipAddress", "ip_addr")
_MAX_HEADER_BYTES = 8192
_UNSPECIFIED = object()


def compute_raw_data_hash(data_dir: Path = RAW_DATA_DIR) -> str:
    """Compute a single SHA-256 hash over all raw JSON files.

    Files are sorted by name; each name and content digest is framed into the
    aggregate. The bytes may be read at different times.

    :param data_dir: Directory containing the Spotify JSON exports
    :return: Hex-encoded SHA-256 digest
    """
    return compute_source_hash(data_dir)


def _read_header(handle: BinaryIO) -> Optional[dict]:
    """Read a bounded, newline-terminated metadata header from an open cache.

    :param handle: Binary cache file positioned at its beginning
    :return: Parsed metadata dictionary, or None
    """
    header = handle.readline(_MAX_HEADER_BYTES)
    if not header.endswith(b"\n"):
        return None
    try:
        metadata = json.loads(header)
    except ValueError:
        return None
    return metadata if isinstance(metadata, dict) else None


def _read_metadata(cache_dir: Path) -> Optional[dict]:
    """Read the cache metadata header, returning None if absent or unreadable.

    :param cache_dir: Directory containing cache files
    :return: Parsed metadata dictionary, or None
    """
    try:
        with (cache_dir / CACHE_FILE.name).open("rb") as handle:
            return _read_header(handle)
    except OSError:
        return None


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
    *,
    source_hash: str,
) -> None:
    """Persist pipeline results and the corresponding metadata.

    Metadata and pickle are written together to a temporary file before a
    same-directory replacement. The previous cache survives failed writes.

    :param pipeline_data: Dictionary of name -> DataFrame / object pairs
    :param data_dir: Directory containing raw data files (for validation)
    :param cache_dir: Directory in which to store cache files
    :param enrichment_fingerprint: Non-sensitive digest or revision of the exact
        enrichment input, if enabled; use the same value when checking validity
    :param source_hash: Identity of the exact source bytes parsed by the pipeline
    """
    if not isinstance(source_hash, str) or not source_hash:
        raise ValueError("A source identity from the pipeline is required")
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / CACHE_FILE.name
    metadata = {
        "schema_version": CACHE_SCHEMA_VERSION,
        "data_hash": source_hash,
        "enrichment_fingerprint": enrichment_fingerprint,
    }
    header = json.dumps(metadata).encode("utf-8") + b"\n"
    if len(header) > _MAX_HEADER_BYTES:
        raise ValueError("Cache metadata is too large")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", dir=cache_dir, delete=False) as f:
            temporary = Path(f.name)
            f.write(header)
            pickle.dump(
                _without_ip_fields(pipeline_data), f, protocol=pickle.HIGHEST_PROTOCOL
            )
        if compute_raw_data_hash(data_dir) != source_hash:
            raise SourceChangedError()
        os.replace(temporary, cache_file)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    logger.info("Pipeline cache saved to %s", cache_file)


def load_cache(
    cache_dir: Path = CACHE_DIR,
    *,
    source_hash: str | None = None,
    enrichment_fingerprint: str | None | object = _UNSPECIFIED,
) -> Optional[dict]:
    """Load cached pipeline results from disk.

    The launcher supplies the expected identity and enrichment fingerprint so
    that validation and loading refer to the same opened generation. Direct
    callers that omit the identity must not specify an enrichment fingerprint.
    A separate validity check cannot protect against a concurrent replacement;
    pass both expected values when the result must be current.

    :param cache_dir: Directory containing cache files
    :param source_hash: Expected identity of the source bytes, if checking
    :param enrichment_fingerprint: Expected enrichment fingerprint
    :return: Dictionary of cached DataFrames / objects, or None on failure
    :raises ValueError: If an enrichment fingerprint is given without a source identity
    """
    if source_hash is None and enrichment_fingerprint is not _UNSPECIFIED:
        raise ValueError("A source identity is required with an enrichment fingerprint")
    if enrichment_fingerprint is _UNSPECIFIED:
        enrichment_fingerprint = None
    cache_file = cache_dir / CACHE_FILE.name
    if not cache_file.exists():
        return None

    try:
        with open(cache_file, "rb") as f:
            # Validate the same generation that is unpickled, even with concurrent writers.
            metadata = _read_header(f)
            if (
                not isinstance(metadata, dict)
                or metadata.get("schema_version") != CACHE_SCHEMA_VERSION
            ):
                return None
            if source_hash is not None and (
                metadata.get("data_hash") != source_hash
                or metadata.get("enrichment_fingerprint") != enrichment_fingerprint
            ):
                return None
            data = pickle.load(f)
    except Exception as exc:
        logger.warning("Failed to load cache: %s", exc)
        return None

    if not isinstance(data, dict) or _contains_ip_fields(data):
        logger.warning("Cache rejected: unexpected contents; it will be rebuilt")
        return None

    logger.info("Loaded pipeline cache from %s", cache_file)
    return data
