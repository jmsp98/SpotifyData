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
from src.pipeline.constants import MIN_PLAY_MS

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

_RECORD_COLUMNS = [
    "timestamp",
    "msPlayed",
    "country",
    "platform",
    "trackName",
    "artistName",
    "albumName",
    "featuredArtist",
    "remixArtist",
    "reasonStart",
    "reasonEnd",
    "shuffle",
    "offline",
    "date",
    "month",
    "year",
]


class RunPipeline:
    """Pipeline runner that loads, preprocesses, and aggregates listening data."""

    def __init__(self) -> None:
        self._all_plays: pd.DataFrame | None = None
        self._valid_plays: pd.DataFrame | None = None

    def load(self) -> pd.DataFrame:
        """Load streaming history data.

        :return: All plays DataFrame (including sub-threshold)
        """
        logger.info("Loading streaming history")
        loader = Loader()
        loader.load()

        preprocessor = DataPreprocessor()
        preprocessor.process(loader.raw_dataframe)

        self._all_plays = preprocessor.all_plays
        self._valid_plays = preprocessor.valid_plays

        return self._all_plays

    def aggregate(self) -> None:
        """Run all aggregation computations needed by the dashboard."""
        self._compute_play_aggregations()
        self._compute_time_aggregations()

    def _compute_play_aggregations(self) -> None:
        """Compute play counts and statistics aggregations."""
        logger.info("Running aggregations")
        aggregator = Aggregator(self._all_plays, self._valid_plays).compute_all()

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
        records = self._all_plays[self._all_plays["msPlayed"].notna()]
        if records.empty:
            self._listeningpattern_hourly = pd.DataFrame(
                columns=["month", "time_of_day", "avg_minutes_listened"]
            )
            self._listeningpattern_daily = pd.DataFrame(
                columns=["date", "hours_listened"]
            )
            return
        time_agg = TimeAggregator(records)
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
        records = self._all_plays.loc[
            self._all_plays["msPlayed"].notna(),
            self._all_plays.columns.intersection(_RECORD_COLUMNS, sort=False),
        ].copy()
        expanded = self._aggregator.expanded_records_df
        return {
            "valid_plays": self._valid_plays,
            "records": records,
            "expanded_records": expanded.loc[
                :,
                expanded.columns.intersection(
                    _RECORD_COLUMNS + ["originalArtistName", "artist_role"], sort=False
                ),
            ].copy(),
            "skips": records[records["msPlayed"] < MIN_PLAY_MS].copy(),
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
