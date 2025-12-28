# scripts/run_pipeline.py
import logging
from pathlib import Path
import sys

sys.path.append(str(Path(__file__).resolve().parent.parent))

from src.loader import load_streaming_history
from src.aggregations import *
from src.outputs import save_csv

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


def main():
    logger.info("Starting Spotify data pipeline")

    df, df_filtered = load_streaming_history()

    save_csv(play_summary(df), "play_summary.csv")

    save_csv(plays_per_song(df_filtered), "plays_per_song.csv")
    save_csv(plays_per_day(df_filtered), "plays_per_day.csv")
    save_csv(plays_per_month(df_filtered), "plays_per_month.csv")
    save_csv(plays_per_year(df_filtered), "plays_per_year.csv")
    logger.info("Saved plays per song aggregation")

    save_csv(plays_per_artist(df_filtered), "plays_per_artist.csv")
    save_csv(plays_per_artist_day(df_filtered), "plays_per_artist_day.csv")
    save_csv(plays_per_artist_month(df_filtered), "plays_per_artist_month.csv")
    save_csv(plays_per_artist_year(df_filtered), "plays_per_artist_year.csv")
    logger.info("Saved plays per artist aggregation")


if __name__ == "__main__":
    main()
