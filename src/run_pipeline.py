#!/usr/bin/env python3
"""Run pipeline module that stores intermediate data on `self._*` attributes.

This refactor makes debugging easier by keeping intermediate DataFrames available
on the pipeline instance (e.g. `pipeline._df`, `pipeline._plays_per_song`).
"""
import logging
from pathlib import Path
import sys
from typing import Optional

sys.path.append(str(Path(__file__).resolve().parent.parent))

from src.loader import load_streaming_history
from src.aggregations import *
from src.outputs import save_csv
from src.constants import MIN_PLAYS
from remix import remix_plays, remix_matches, remix_filtered_out

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


class RunPipeline:
    """Pipeline runner that stores intermediate results on `self._*` attributes."""

    def __init__(self, save_dir: Optional[Path] = None) -> None:
        self._save_dir = Path(save_dir) if save_dir else Path("data/processed")
        self._df = None
        self._df_filtered = None

        # Aggregations (populated after run())
        self._play_summary = None
        self._plays_per_song = None
        self._plays_per_day = None
        self._plays_per_month = None
        self._plays_per_year = None

        self._plays_per_artist = None
        self._plays_per_artist_day = None
        self._plays_per_artist_month = None
        self._plays_per_artist_year = None

        # Remix outputs
        self._remix_plays = None
        self._remix_matches = None
        self._remix_filtered_out = None

    def load(self):
        logger.info("Loading streaming history")
        self._df, self._df_filtered = load_streaming_history()
        return self._df

    def aggregate(self):
        logger.info("Running aggregations")
        self._play_summary = play_summary(self._df)

        self._plays_per_song = plays_per_song(self._df_filtered)
        self._plays_per_day = plays_per_day(self._df_filtered)
        self._plays_per_month = plays_per_month(self._df_filtered)
        self._plays_per_year = plays_per_year(self._df_filtered)

        self._plays_per_artist = plays_per_artist(self._df_filtered)
        self._plays_per_artist_day = plays_per_artist_day(self._df_filtered)
        self._plays_per_artist_month = plays_per_artist_month(self._df_filtered)
        self._plays_per_artist_year = plays_per_artist_year(self._df_filtered)

        # Remix outputs
        self._remix_matches = remix_matches(self._df_filtered)
        self._remix_filtered_out = remix_filtered_out(self._df_filtered)

        # Only include remix matches that have at least MIN_PLAYS plays
        self._remix_matches = self._remix_matches[self._remix_matches["plays"] >= MIN_PLAYS]

        self._remix_plays = remix_plays(matches_df=self._remix_matches)

    def save_all(self):
        logger.info("Saving outputs to %s", self._save_dir)
        save_csv(self._play_summary,"play_summary.csv")
        
        self._plays_per_song_min = self._plays_per_song[self._plays_per_song["play_count"] >= MIN_PLAYS]
        save_csv(self._plays_per_song_min,"plays_per_song.csv")
        
        save_csv(self._plays_per_day,"plays_per_day.csv")
        save_csv(self._plays_per_month,"plays_per_month.csv")
        save_csv(self._plays_per_year,"plays_per_year.csv")
        
        # For plays per artist, compute aggregated totals from the filtered songs
        self._plays_per_artist_min = (
            self._plays_per_song_min.groupby("artistName")
            .agg(play_count=("play_count", "sum"))
            .reset_index()
            .sort_values("play_count", ascending=False)
        )
        save_csv(self._plays_per_artist_min,"plays_per_artist.csv")
        
        save_csv(self._plays_per_artist_day,"plays_per_artist_day.csv")
        save_csv(self._plays_per_artist_month,"plays_per_artist_month.csv")
        save_csv(self._plays_per_artist_year,"plays_per_artist_year.csv")

        save_csv(self._remix_plays,"remix_plays.csv")
        
        save_csv(self._remix_matches,"remix_track_matches.csv")
        save_csv(self._remix_filtered_out,"remix_filtered_out.csv")

    def run(self, save: bool = True):
        logger.info("Starting pipeline run")
        self.load()
        self.aggregate()
        if save:
            self.save_all()
        logger.info("Pipeline run complete")


def main():
    pipeline = RunPipeline()
    pipeline.run(save=True)


if __name__ == "__main__":
    main()
