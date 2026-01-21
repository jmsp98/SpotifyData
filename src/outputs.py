"""Output utilities for saving processed data to CSV files.

Provides centralised CSV saving functionality with consistent directory handling
and logging for all pipeline outputs.
"""
from pathlib import Path
import logging

import pandas as pd

logger = logging.getLogger(__name__)

PROCESSED_DIR = Path("data/processed")
PROCESSED_DIR.mkdir(exist_ok=True)


def save_csv(df: pd.DataFrame, filename: str) -> None:
    """Save DataFrame to CSV file in the processed data directory.
    
    :param df: DataFrame to save
    :param filename: Name of the output file (e.g. 'plays_per_song.csv')
    """
    path = PROCESSED_DIR / filename
    df.to_csv(path, index=False)
    logger.debug(f"Saved {filename} to {path}")
