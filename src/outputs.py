"""Output utilities for saving processed data to CSV files.

Provides centralised CSV saving functionality with consistent directory handling
and logging for all pipeline outputs.
"""

from pathlib import Path
import logging
import json
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)

PROCESSED_DIR = Path("data/processed")
PROCESSED_DIR.mkdir(exist_ok=True)


def save_csv(
    df: pd.DataFrame, filename: str, output_dir: Optional[Path] = None
) -> None:
    """Save DataFrame to CSV file in the processed data directory.

    :param df: DataFrame to save
    :param filename: Name of the output file (e.g. 'plays_per_song.csv')
    :param output_dir: Optional output directory, defaults to PROCESSED_DIR
    """
    target_dir = Path(output_dir) if output_dir else PROCESSED_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / filename
    df.to_csv(path, index=False)
    logger.debug(f"Saved {filename} to {path}")


def save_json(data: dict, filename: str, output_dir: Optional[Path] = None) -> None:
    """Save dictionary data as JSON in the processed data directory.

    :param data: Dictionary to serialize to JSON
    :param filename: Name of the output file (e.g. 'pipeline_manifest.json')
    :param output_dir: Optional output directory, defaults to PROCESSED_DIR
    """
    target_dir = Path(output_dir) if output_dir else PROCESSED_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / filename
    with open(path, "w", encoding="utf-8") as file_handle:
        json.dump(data, file_handle, indent=2, default=str)
    logger.debug(f"Saved {filename} to {path}")
