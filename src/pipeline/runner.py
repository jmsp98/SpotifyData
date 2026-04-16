"""Pipeline runner — loads data, preprocesses, aggregates, and exposes results.

Stripped to only what the dashboard needs. No CSV output, no remix pipeline,
no catalog building, no song listening patterns.
"""

import logging

import pandas as pd

from src.pipeline.time_aggregation import TimeAggregator
from src.pipeline.loader import Loader
from src.pipeline.preprocessor import DataPreprocessor
from src.pipeline.aggregations import Aggregator

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


class RunPipeline:
    """Pipeline runner that loads, preprocesses, and aggregates listening data."""

    def __init__(self) -> None:
        self._all_plays: Optional[pd.DataFrame] = None
        self._valid_plays: Optional[pd.DataFrame] = None
        self._config: Optional[dict] = None

    def load(self) -> pd.DataFrame:
        """Load streaming history data and configuration.

        :return: All plays DataFrame (including sub-threshold)
        """
        logger.info("Loading streaming history")
        loader = Loader()
        loader.load_config()
        loader.load()

        preprocessor = DataPreprocessor(config=loader.config)
        preprocessor.process(loader.raw_dataframe)

        self._all_plays = preprocessor.all_plays
        self._valid_plays = preprocessor.valid_plays
        self._config = loader.config

        return self._all_plays

    def aggregate(self) -> None:
        """Run all aggregation computations needed by the dashboard."""
        self._compute_play_aggregations()
        self._compute_time_aggregations()

    def _compute_play_aggregations(self) -> None:
        """Compute play counts and statistics aggregations."""
        logger.info("Running aggregations")
        aggregator = Aggregator(
            self._all_plays, self._valid_plays, self._config
        ).compute_all()

        self._aggregator = aggregator
        self._play_summary = aggregator.play_summary_df
        self._plays_per_song = aggregator.plays_per_song_df
        self._plays_per_year = aggregator.plays_per_year_df

        self._plays_per_artist = aggregator.plays_per_artist_df
        self._plays_per_artist_day = aggregator.plays_per_artist_day_df
        self._plays_per_artist_year = aggregator.plays_per_artist_year_df

        self._plays_per_album = aggregator.plays_per_album_df
        self._plays_per_album_year = aggregator.plays_per_album_year_df
        self._expanded_valid_plays = aggregator.expanded_valid_plays_df

    def _compute_time_aggregations(self) -> None:
        """Compute hourly and daily listening time distributions."""
        logger.info("Computing listening distribution")
        time_agg = TimeAggregator(self._all_plays, config=self._config)
        time_agg.compute_listeningpattern_hourly()
        time_agg.compute_listeningpattern_daily()

        self._listeningpattern_hourly = time_agg.listeningpattern_hourly
        self._listeningpattern_daily = time_agg.listeningpattern_daily

    def run(self) -> None:
        """Execute the full pipeline."""
        logger.info("Starting pipeline run")
        self.load()
        self.aggregate()
        logger.info("Pipeline run complete")

    def get_all_data(self) -> dict:
        """Return all computed pipeline data as a dictionary.

        Used for cache serialisation and dashboard data loading.

        :return: Dictionary of pipeline outputs keyed by name
        """
        return {
            "valid_plays": self._valid_plays,
            "expanded_valid_plays": self._expanded_valid_plays,
            "play_summary": self._play_summary,
            "plays_per_song": self._plays_per_song,
            "plays_per_year": self._plays_per_year,
            "plays_per_artist": self._plays_per_artist,
            "plays_per_artist_day": self._plays_per_artist_day,
            "plays_per_artist_year": self._plays_per_artist_year,
            "plays_per_album": self._plays_per_album,
            "plays_per_album_year": self._plays_per_album_year,
            "listeningpattern_hourly": self._listeningpattern_hourly,
            "listeningpattern_daily": self._listeningpattern_daily,
        }
