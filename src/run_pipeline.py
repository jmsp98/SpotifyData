#!/usr/bin/env python3
"""Run pipeline module that stores intermediate data on `self._*` attributes.

This refactor makes debugging easier by keeping intermediate DataFrames available
on the pipeline instance (e.g. `pipeline._df`, `pipeline._plays_per_song`).
"""
import logging
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Optional

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parent.parent))

from src.time_aggregation import TimeAggregator
from src.core import PipelineConfig, PipelineContext
from src.outputs import save_csv, save_json
from src.constants import MIN_PLAYS
from src.steps import (
    AggregationStep,
    CatalogStep,
    LoadStep,
    RemixStep,
    SongPatternsStep,
    TimeAggregationStep,
)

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
        self._context = PipelineContext(save_dir=self._save_dir)

    def load(self) -> pd.DataFrame:
        """Load streaming history data and configuration.

        :return: Main DataFrame with all listening data
        """
        logger.info("Loading streaming history")
        self._context = LoadStep().run(self._context)

        self._loader = self._context.artifacts["loader"]
        self._preprocessor = self._context.artifacts["preprocessor"]
        self._all_plays = self._context.artifacts["all_plays"]
        self._valid_plays = self._context.artifacts["valid_plays"]
        self._raw_records = self._context.artifacts["raw_records"]
        self._config = self._context.config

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
        self._context = AggregationStep().run(self._context)

        self._aggregator = self._context.artifacts["aggregator"]
        self._play_summary = self._context.artifacts["play_summary"]
        self._plays_per_song = self._context.artifacts["plays_per_song"]
        self._plays_per_day = self._context.artifacts["plays_per_day"]
        self._plays_per_month = self._context.artifacts["plays_per_month"]
        self._plays_per_year = self._context.artifacts["plays_per_year"]

        self._plays_per_artist = self._context.artifacts["plays_per_artist"]
        self._plays_per_artist_day = self._context.artifacts["plays_per_artist_day"]
        self._plays_per_artist_month = self._context.artifacts["plays_per_artist_month"]
        self._plays_per_artist_year = self._context.artifacts["plays_per_artist_year"]

    def _build_catalogs(self) -> None:
        """Build artist and song catalog entities from aggregations."""
        self._context = CatalogStep().run(self._context)
        self._artist_catalog = self._context.artifacts["artist_catalog"]

    def _compute_time_aggregations(self) -> None:
        """Compute hourly and daily listening time distributions."""
        logger.info("Computing listening distribution")
        self._context = TimeAggregationStep().run(self._context)

        self._time_aggregator = self._context.artifacts["time_aggregator"]
        self._listeningpattern_hourly = self._context.artifacts[
            "listeningpattern_hourly"
        ]
        self._listeningpattern_daily = self._context.artifacts["listeningpattern_daily"]

    def _compute_remix_aggregations(self) -> None:
        """Compute remix matches and filtered-out remixes."""
        logger.info("Computing remix aggregations")
        self._context = RemixStep().run(self._context)
        self._remixer = self._context.artifacts["remixer"]
        self._remix_matches = self._context.artifacts["remix_matches"]
        self._remix_filtered_out = self._context.artifacts["remix_filtered_out"]
        self._remix_plays = self._context.artifacts["remix_plays"]

    def _compute_song_listening_patterns(self) -> None:
        """Compute song listening completion patterns."""
        logger.info("Computing song listening patterns")
        self._context = SongPatternsStep().run(self._context)
        self._song_listening_per_song = self._context.artifacts[
            "song_listening_per_song"
        ]
        self._song_listening_overall = self._context.artifacts["song_listening_overall"]
        self._song_listening_length = self._context.artifacts["song_listening_length"]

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
        self._save_run_manifest()

    def _save_run_manifest(self) -> None:
        """Save run metadata for reproducibility and debugging."""
        manifest = {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "save_dir": str(self._save_dir),
            "config": self._config.as_dict(),
            "outputs": self._collect_saved_outputs(),
        }
        save_json(manifest, "pipeline_run_manifest.json", output_dir=self._save_dir)

    def _collect_saved_outputs(self) -> list[str]:
        """Collect relative paths of known output files that exist."""
        expected_outputs = [
            "play_summary.csv",
            "plays_per_song.csv",
            "plays_per_song_day.csv",
            "plays_per_song_month.csv",
            "plays_per_song_year.csv",
            "plays_per_artist.csv",
            "plays_per_artist_day.csv",
            "plays_per_artist_month.csv",
            "plays_per_artist_year.csv",
            "listeningpattern_hourly.csv",
            "listeningpattern_daily.csv",
            "song_listening_per_song.csv",
            "song_listening_overall.csv",
            "song_listening_length.csv",
            "artist_catalog.json",
        ]

        if self._config.get("calculate_remix_data", False):
            expected_outputs.extend(["remix_plays.csv", "remix_filtered_out.csv"])

        output_paths = []
        for output_file in expected_outputs:
            output_path = self._save_dir / output_file
            if output_path.exists():
                output_paths.append(output_file)

        return output_paths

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

    def _build_context(self) -> PipelineContext:
        """Build a minimal pipeline context snapshot.

        This supports gradual migration to step-based orchestration without
        changing current runtime behavior.

        :return: Pipeline context with config and key artifacts
        """
        self._context.config = self._config or PipelineConfig()
        self._context.artifacts.update(
            {
                "all_plays": self._all_plays,
                "valid_plays": self._valid_plays,
                "play_summary": getattr(self, "_play_summary", None),
            }
        )
        return self._context

    @property
    def context(self) -> PipelineContext:
        """Current pipeline context snapshot."""
        return self._build_context()


def main() -> None:
    """Main entry point for running the Spotify data pipeline."""
    pipeline = RunPipeline()
    pipeline.run(save=True)


if __name__ == "__main__":
    main()
