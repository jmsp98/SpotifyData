# src/outputs.py
from pathlib import Path
import logging

logger = logging.getLogger(__name__)

PROCESSED_DIR = Path("data/processed")
PROCESSED_DIR.mkdir(exist_ok=True)


def save_csv(df, filename):
    path = PROCESSED_DIR / filename
    df.to_csv(path, index=False)
