#!/usr/bin/env python3
"""Run pipeline module that stores intermediate data on `self._*` attributes.

This refactor makes debugging easier by keeping intermediate DataFrames available
on the pipeline instance (e.g. `pipeline._df`, `pipeline._plays_per_song`).
"""
import logging
from pathlib import Path
import sys
from typing import Optional

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parent.parent))

from src.time_aggregation import TimeAggregator
from src.loader import Loader
from src.aggregations import *
from src.aggregations import Aggregator
from src.outputs import save_csv
from src.constants import MIN_PLAYS
from src.remix import Remixer
from src.listeningpattern_song import compute_song_listening_patterns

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

        # Aggregator and Remixer instances
        self._aggregator: Optional[Aggregator] = None
        self._remixer: Optional[Remixer] = None

    def load(self) -> pd.DataFrame:
        """Load streaming history data and configuration.
        
        :return: Main DataFrame with all listening data
        """
        logger.info("Loading streaming history")
        loader = Loader()
        loader.load_config()
        loader.load()
        
        self._loader = loader
        self._df = loader._df
        self._df_filtered = loader._df_filtered
        self._raw_records = loader._raw_records
        self._config = loader._config
        
        return self._df

    def aggregate(self) -> None:
        """Run all aggregation computations.
        
        Computes play statistics, time patterns, remix analysis, and song listening patterns.
        """
        self._compute_play_aggregations()
        self._compute_time_aggregations()
        
        if self._config.get('calculate_remix_data', 0):
            self._compute_remix_aggregations()
        
        self._compute_song_listening_patterns()
    
    def _compute_play_aggregations(self) -> None:
        """Compute play counts and statistics aggregations."""
        logger.info("Running aggregations")
        aggregator = Aggregator(self._df, self._df_filtered).compute_all()

        self._play_summary = aggregator._play_summary
        self._plays_per_song = aggregator._plays_per_song
        self._plays_per_day = aggregator._plays_per_day
        self._plays_per_month = aggregator._plays_per_month
        self._plays_per_year = aggregator._plays_per_year

        self._plays_per_artist = aggregator._plays_per_artist
        self._plays_per_artist_day = aggregator._plays_per_artist_day
        self._plays_per_artist_month = aggregator._plays_per_artist_month
        self._plays_per_artist_year = aggregator._plays_per_artist_year
    
    def _compute_time_aggregations(self) -> None:
        """Compute hourly and daily listening time distributions."""
        logger.info("Computing listening distribution")
        time_aggregator = TimeAggregator(self._df, config=self._config)
        time_aggregator.compute_listeningpattern_hourly()
        time_aggregator.compute_listeningpattern_daily()
        
        self._time_aggregator = time_aggregator
        self._listeningpattern_hourly = time_aggregator._listeningpattern_hourly
        self._listeningpattern_daily = time_aggregator._listeningpattern_daily
    
    def _compute_remix_aggregations(self) -> None:
        """Compute remix matches and filtered-out remixes."""
        logger.info("Computing remix aggregations")
        remixer = Remixer()
        remixer.compute_matches(self._df_filtered)
        remixer.compute_filtered_out(self._df_filtered)
        remixer.compute_plays(min_plays=MIN_PLAYS)

        self._remix_matches = remixer._remix_matches
        self._remix_filtered_out = remixer._remix_filtered_out
        self._remix_plays = remixer._remix_plays
    
    def _compute_song_listening_patterns(self) -> None:
        """Compute song listening completion patterns."""
        logger.info("Computing song listening patterns")
        (
            self._song_listening_per_song,
            self._song_listening_overall,
            self._song_listening_length
        ) = compute_song_listening_patterns(self._df)

    def save_all(self) -> None:
        """Save all computed results to CSV files."""
        logger.info("Saving outputs to %s", self._save_dir)
        
        self._save_play_aggregations()
        self._save_time_aggregations()
        
        if self._config.get('calculate_remix_data', 0):
            self._save_remix_aggregations()
        
        self._save_song_listening_patterns()
    
    def _save_play_aggregations(self) -> None:
        """Save play count and artist aggregations."""
        save_csv(self._play_summary, "play_summary.csv")
        
        self._plays_per_song_min = self._filter_by_min_plays(self._plays_per_song)
        save_csv(self._plays_per_song_min, "plays_per_song.csv")
        
        save_csv(self._plays_per_day, "plays_per_song_day.csv")
        save_csv(self._plays_per_month, "plays_per_song_month.csv")
        save_csv(self._plays_per_year, "plays_per_song_year.csv")
        
        self._plays_per_artist_min = self._aggregate_artist_totals(self._plays_per_song_min)
        save_csv(self._plays_per_artist_min, "plays_per_artist.csv")
        
        save_csv(self._plays_per_artist_day, "plays_per_artist_day.csv")
        save_csv(self._plays_per_artist_month, "plays_per_artist_month.csv")
        save_csv(self._plays_per_artist_year, "plays_per_artist_year.csv")
    
    def _filter_by_min_plays(self, plays_df: pd.DataFrame) -> pd.DataFrame:
        """Filter plays DataFrame to only include songs with minimum play count.
        
        :param plays_df: DataFrame with play_count column
        :return: Filtered DataFrame
        """
        filtered_df = plays_df[plays_df["play_count"] >= MIN_PLAYS]
        return filtered_df
    
    def _aggregate_artist_totals(self, plays_df: pd.DataFrame) -> pd.DataFrame:
        """Aggregate play counts per artist from song-level data.
        
        :param plays_df: DataFrame with artistName and play_count columns
        :return: DataFrame with artist totals sorted by play count
        """
        artist_aggregated = plays_df.groupby("artistName").agg(
            play_count=("play_count", "sum")
        ).reset_index()
        
        sorted_artists = artist_aggregated.sort_values("play_count", ascending=False)
        return sorted_artists
    
    def _save_time_aggregations(self) -> None:
        """Save hourly and daily listening patterns."""
        save_csv(self._listeningpattern_hourly, "listeningpattern_hourly.csv")
        save_csv(self._listeningpattern_daily, "listeningpattern_daily.csv")
    
    def _save_remix_aggregations(self) -> None:
        """Save remix analysis results."""
        save_csv(self._remix_plays, "remix_plays.csv")
        save_csv(self._remix_filtered_out, "remix_filtered_out.csv")
    
    def _save_song_listening_patterns(self) -> None:
        """Save song listening completion patterns."""
        save_csv(self._song_listening_per_song, "song_listening_per_song.csv")
        save_csv(self._song_listening_overall, "song_listening_overall.csv")
        save_csv(self._song_listening_length, "song_listening_length.csv")

    def run(self, save: bool = True) -> None:
        """Execute the full pipeline.
        
        :param save: Whether to save outputs to CSV files
        """
        logger.info("Starting pipeline run")
        self.load()
        self.aggregate()
        if save:
            self.save_all()
        logger.info("Pipeline run complete")


def main() -> None:
    """Main entry point for running the Spotify data pipeline."""
    pipeline = RunPipeline()
    pipeline.run(save=True)


if __name__ == "__main__":
    main()
