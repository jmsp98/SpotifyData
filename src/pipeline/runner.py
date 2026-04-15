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

sys.path.append(str(Path(__file__).resolve().parent.parent.parent))

from src.pipeline.time_aggregation import TimeAggregator
from src.pipeline.loader import Loader
from src.pipeline.preprocessor import DataPreprocessor
from src.pipeline.aggregations import Aggregator
from src.pipeline.outputs import save_csv
from src.pipeline.constants import MIN_PLAYS
from src.pipeline.remix import Remixer
from src.pipeline.listeningpattern_song import compute_song_listening_patterns

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


class RunPipeline:
    """Pipeline runner that stores intermediate results on `self._*` attributes."""

    def __init__(self, save_dir: Optional[Path] = None) -> None:
        self._save_dir = Path(save_dir) if save_dir else Path("data/processed")
        self._save_dir.mkdir(parents=True, exist_ok=True)
        self._all_plays = None
        self._valid_plays = None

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

        preprocessor = DataPreprocessor(config=loader.config)
        preprocessor.process(loader.raw_dataframe)

        self._loader = loader
        self._preprocessor = preprocessor
        self._all_plays = preprocessor.all_plays
        self._valid_plays = preprocessor.valid_plays
        self._raw_records = loader.raw_records
        self._config = loader.config

        return self._all_plays

    def aggregate(self) -> None:
        """Run all aggregation computations.

        Computes play statistics, time patterns, remix analysis, and song listening patterns.
        """
        self._compute_play_aggregations()
        self._compute_time_aggregations()
        self._build_catalogs()

        if self._config.get("calculate_remix_data", False):
            self._compute_remix_aggregations()

        self._compute_song_listening_patterns()

    def _compute_play_aggregations(self) -> None:
        """Compute play counts and statistics aggregations."""
        logger.info("Running aggregations")
        aggregator = Aggregator(
            self._all_plays, self._valid_plays, self._config
        ).compute_all()

        self._aggregator = aggregator
        self._play_summary = aggregator.play_summary_df
        self._plays_per_song = aggregator.plays_per_song_df
        self._plays_per_day = aggregator.plays_per_day_df
        self._plays_per_month = aggregator.plays_per_month_df
        self._plays_per_year = aggregator.plays_per_year_df

        self._plays_per_artist = aggregator.plays_per_artist_df
        self._plays_per_artist_day = aggregator.plays_per_artist_day_df
        self._plays_per_artist_month = aggregator.plays_per_artist_month_df
        self._plays_per_artist_year = aggregator.plays_per_artist_year_df

        self._plays_per_album = aggregator.plays_per_album_df
        self._plays_per_album_year = aggregator.plays_per_album_year_df
        self._expanded_valid_plays = aggregator.expanded_valid_plays_df

    def _build_catalogs(self) -> None:
        """Build artist and song catalog entities from aggregations."""
        from src.pipeline.catalog import CatalogBuilder

        # Build artist catalog from aggregated data
        self._artist_catalog = CatalogBuilder.build_artist_catalog(
            plays_df=self._aggregator.plays_per_artist_df,
            monthly_df=self._aggregator.plays_per_artist_month_df,
            yearly_df=self._aggregator.plays_per_artist_year_df,
            all_plays_df=self._valid_plays,
            songs_df=self._aggregator.songs_per_artist_df,
        )

    def _compute_time_aggregations(self) -> None:
        """Compute hourly and daily listening time distributions."""
        logger.info("Computing listening distribution")
        time_aggregator = TimeAggregator(self._all_plays, config=self._config)
        time_aggregator.compute_listeningpattern_hourly()
        time_aggregator.compute_listeningpattern_daily()

        self._time_aggregator = time_aggregator
        self._listeningpattern_hourly = time_aggregator.listeningpattern_hourly
        self._listeningpattern_daily = time_aggregator.listeningpattern_daily

    def _compute_remix_aggregations(self) -> None:
        """Compute remix matches and filtered-out remixes."""
        logger.info("Computing remix aggregations")
        remixer = Remixer()
        remixer.compute_matches(self._valid_plays)
        remixer.compute_filtered_out(self._valid_plays)
        remixer.compute_plays(min_plays=MIN_PLAYS)

        self._remix_matches = remixer.remix_matches
        self._remix_filtered_out = remixer.remix_filtered_out
        self._remix_plays = remixer.remix_plays_df

    def _compute_song_listening_patterns(self) -> None:
        """Compute song listening completion patterns."""
        logger.info("Computing song listening patterns")
        (
            self._song_listening_per_song,
            self._song_listening_overall,
            self._song_listening_length,
        ) = compute_song_listening_patterns(self._all_plays)

    def _save_artist_catalog(self) -> None:
        """Save artist catalog to JSON."""
        if hasattr(self, "_artist_catalog") and self._artist_catalog:
            catalog_path = self._save_dir / "artist_catalog.json"
            logger.info("Saving artist catalog to %s", catalog_path)
            self._artist_catalog.save_json(str(catalog_path))

    def save_all(self) -> None:
        """Save all computed results to CSV files."""
        logger.info("Saving outputs to %s", self._save_dir)

        self._save_play_aggregations()
        self._save_time_aggregations()

        if self._config.get("calculate_remix_data", False):
            self._save_remix_aggregations()

        self._save_song_listening_patterns()
        self._save_artist_catalog()

    def _save_play_aggregations(self) -> None:
        """Save play count and artist aggregations."""
        save_csv(self._play_summary, "play_summary.csv", output_dir=self._save_dir)

        self._frequent_songs = self._filter_by_min_plays(self._plays_per_song)
        save_csv(self._frequent_songs, "plays_per_song.csv", output_dir=self._save_dir)

        save_csv(
            self._plays_per_day, "plays_per_song_day.csv", output_dir=self._save_dir
        )
        save_csv(
            self._plays_per_month, "plays_per_song_month.csv", output_dir=self._save_dir
        )
        save_csv(
            self._plays_per_year, "plays_per_song_year.csv", output_dir=self._save_dir
        )

        self._frequent_artists = self._filter_by_min_plays(self._plays_per_artist)
        save_csv(
            self._frequent_artists, "plays_per_artist.csv", output_dir=self._save_dir
        )

        save_csv(
            self._plays_per_artist_day,
            "plays_per_artist_day.csv",
            output_dir=self._save_dir,
        )
        save_csv(
            self._plays_per_artist_month,
            "plays_per_artist_month.csv",
            output_dir=self._save_dir,
        )
        save_csv(
            self._plays_per_artist_year,
            "plays_per_artist_year.csv",
            output_dir=self._save_dir,
        )

    def _filter_by_min_plays(self, plays_df: pd.DataFrame) -> pd.DataFrame:
        """Filter plays DataFrame to only include songs with minimum play count.

        :param plays_df: DataFrame with play_count column
        :return: Filtered DataFrame
        """
        filtered_df = plays_df[plays_df["play_count"] >= MIN_PLAYS]
        return filtered_df

    def _save_time_aggregations(self) -> None:
        """Save hourly and daily listening patterns."""
        save_csv(
            self._listeningpattern_hourly,
            "listeningpattern_hourly.csv",
            output_dir=self._save_dir,
        )
        save_csv(
            self._listeningpattern_daily,
            "listeningpattern_daily.csv",
            output_dir=self._save_dir,
        )

    def _save_remix_aggregations(self) -> None:
        """Save remix analysis results."""
        save_csv(self._remix_plays, "remix_plays.csv", output_dir=self._save_dir)
        save_csv(
            self._remix_filtered_out,
            "remix_filtered_out.csv",
            output_dir=self._save_dir,
        )

    def _save_song_listening_patterns(self) -> None:
        """Save song listening completion patterns."""
        save_csv(
            self._song_listening_per_song,
            "song_listening_per_song.csv",
            output_dir=self._save_dir,
        )
        save_csv(
            self._song_listening_overall,
            "song_listening_overall.csv",
            output_dir=self._save_dir,
        )
        save_csv(
            self._song_listening_length,
            "song_listening_length.csv",
            output_dir=self._save_dir,
        )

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

    # ── Public data accessors (used by dashboard) ────────────────────────

    @property
    def all_plays(self) -> pd.DataFrame:
        """All plays after preprocessing (including sub-threshold)."""
        return self._all_plays

    @property
    def valid_plays(self) -> pd.DataFrame:
        """Plays that pass the minimum-duration threshold."""
        return self._valid_plays

    @property
    def play_summary(self) -> pd.DataFrame:
        """Single-row DataFrame with overall listening statistics."""
        return self._play_summary

    @property
    def plays_per_song(self) -> pd.DataFrame:
        """Play counts per song sorted by popularity."""
        return self._plays_per_song

    @property
    def plays_per_day(self) -> pd.DataFrame:
        """Play counts per song per day."""
        return self._plays_per_day

    @property
    def plays_per_month(self) -> pd.DataFrame:
        """Play counts per song per month."""
        return self._plays_per_month

    @property
    def plays_per_year(self) -> pd.DataFrame:
        """Play counts per song per year."""
        return self._plays_per_year

    @property
    def plays_per_artist(self) -> pd.DataFrame:
        """Play counts and time per artist."""
        return self._plays_per_artist

    @property
    def plays_per_artist_day(self) -> pd.DataFrame:
        """Play counts per artist per day."""
        return self._plays_per_artist_day

    @property
    def plays_per_artist_month(self) -> pd.DataFrame:
        """Play counts per artist per month."""
        return self._plays_per_artist_month

    @property
    def plays_per_artist_year(self) -> pd.DataFrame:
        """Play counts per artist per year."""
        return self._plays_per_artist_year

    @property
    def plays_per_album(self) -> pd.DataFrame:
        """Play counts per album."""
        return self._plays_per_album

    @property
    def plays_per_album_year(self) -> pd.DataFrame:
        """Play counts per album per year."""
        return self._plays_per_album_year

    @property
    def listeningpattern_hourly(self) -> pd.DataFrame:
        """Average listening minutes per hour of day per month."""
        return self._listeningpattern_hourly

    @property
    def listeningpattern_daily(self) -> pd.DataFrame:
        """Total hours listened per day."""
        return self._listeningpattern_daily

    @property
    def artist_catalog(self):
        """ArtistCatalog with rich per-artist temporal statistics."""
        return self._artist_catalog

    @property
    def song_listening_per_song(self) -> pd.DataFrame:
        """Per-song listening completion distributions."""
        return self._song_listening_per_song

    @property
    def song_listening_overall(self) -> pd.DataFrame:
        """Aggregated song listening completion distributions by group."""
        return self._song_listening_overall

    @property
    def config(self) -> dict:
        """Pipeline configuration dictionary."""
        return self._config

    def get_all_data(self) -> dict:
        """Return all computed pipeline data as a dictionary.

        Used for cache serialisation and dashboard data loading.

        :return: Dictionary of all pipeline outputs keyed by name
        """
        data = {
            "all_plays": self._all_plays,
            "valid_plays": self._valid_plays,
            "play_summary": self._play_summary,
            "plays_per_song": self._plays_per_song,
            "plays_per_day": self._plays_per_day,
            "plays_per_month": self._plays_per_month,
            "plays_per_year": self._plays_per_year,
            "plays_per_artist": self._plays_per_artist,
            "plays_per_artist_day": self._plays_per_artist_day,
            "plays_per_artist_month": self._plays_per_artist_month,
            "plays_per_artist_year": self._plays_per_artist_year,
            "plays_per_album": self._plays_per_album,
            "plays_per_album_year": self._plays_per_album_year,
            "expanded_valid_plays": self._expanded_valid_plays,
            "listeningpattern_hourly": self._listeningpattern_hourly,
            "listeningpattern_daily": self._listeningpattern_daily,
            "artist_catalog": self._artist_catalog,
            "song_listening_per_song": self._song_listening_per_song,
            "song_listening_overall": self._song_listening_overall,
            "config": self._config,
        }
        return data


def main() -> None:
    """Main entry point for running the Spotify data pipeline."""
    pipeline = RunPipeline()
    pipeline.run(save=True)


if __name__ == "__main__":
    main()
