"""Pipeline runner — loads data, preprocesses, aggregates, and exposes results.

Stripped to only what the dashboard needs. No CSV output, no remix pipeline,
no catalog building, no song listening patterns.
"""

import logging
from collections.abc import Callable
from pathlib import Path

import pandas as pd

from src.pipeline.time_aggregation import TimeAggregator
from src.pipeline.loader import DATA_DIR, Loader
from src.pipeline.sources import SourceChangedError
from src.pipeline.preprocessor import DataPreprocessor
from src.pipeline.aggregations import Aggregator
from src.pipeline.constants import MIN_PLAY_MS
from src.pipeline.genre_snapshot import GenreDecisions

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

    def __init__(
        self,
        data_dir: Path = DATA_DIR,
        album_enricher: Callable[[pd.DataFrame], pd.DataFrame] | None = None,
        expected_source_hash: str | None = None,
        genre_decisions: GenreDecisions | None = None,
    ) -> None:
        """Configure the input and optional album enrichment.

        The enricher receives distinct non-empty (albumName, artistName) keys
        and returns at most one row per key with additional metadata columns.
        Unmatched albums retain missing metadata. It must not return private
        listening fields or alter existing or artist-expansion columns.

        :param data_dir: Directory containing streaming history JSON files
        :param album_enricher: Optional function returning album metadata
        :param expected_source_hash: Required source identity before enrichment, if set
        :param genre_decisions: Saved broad genres for original listening contexts
        """
        self._data_dir = data_dir
        self._album_enricher = album_enricher
        self._expected_source_hash = expected_source_hash
        self._genre_decisions = genre_decisions
        self.source_hash: str | None = None
        self._enrichment_columns: list[str] = []
        self._all_plays: pd.DataFrame | None = None
        self._valid_plays: pd.DataFrame | None = None
        self._overlong_records: pd.DataFrame | None = None
        self._import_overlap: dict | None = None

    def load(self) -> pd.DataFrame:
        """Load streaming history data.

        :return: All plays DataFrame (including sub-threshold)
        """
        logger.info("Loading streaming history")
        self.source_hash = None
        self._import_overlap = None
        loader = Loader(self._data_dir)
        loader.load()
        self.source_hash = loader.source_hash
        if (
            self._expected_source_hash is not None
            and self.source_hash != self._expected_source_hash
        ):
            raise SourceChangedError()

        preprocessor = DataPreprocessor()
        preprocessor.process(loader.raw_dataframe, self._genre_decisions)

        self._all_plays = preprocessor.all_plays
        self._valid_plays = preprocessor.valid_plays
        self._overlong_records = preprocessor.overlong_records
        self._import_overlap = loader.import_overlap
        self._enrichment_columns = []

        if self._album_enricher is not None and "albumName" in self._all_plays:
            keys = ["albumName", "artistName"]
            albums = self._all_plays.loc[
                self._all_plays["albumName"].notna()
                & self._all_plays["albumName"].ne(""),
                keys,
            ].drop_duplicates()
            metadata = self._album_enricher(albums.copy())
            missing_keys = [k for k in keys if k not in metadata.columns]
            if missing_keys:
                raise ValueError(
                    "Album enrichment must return columns: " + ", ".join(missing_keys)
                )
            if metadata.duplicated(keys).any():
                raise ValueError(
                    "Album enrichment must have unique album and artist keys"
                )
            self._enrichment_columns = [c for c in metadata.columns if c not in keys]
            if set(self._enrichment_columns) & (
                set(self._all_plays.columns)
                | set(_RECORD_COLUMNS)
                | {
                    "ipAddress",
                    "ip_addr",
                    "incognitoMode",
                    "artist_role",
                    "originalArtistName",
                }
            ):
                raise ValueError("Album enrichment must only add non-private columns")
            metadata = metadata[
                metadata["albumName"].notna() & metadata["albumName"].ne("")
            ]
            self._all_plays = self._all_plays.merge(
                metadata, on=keys, how="left", validate="many_to_one", sort=False
            )

        if "_genre_decision" in self._all_plays:
            # A saved decision for the exact original context (artist, track, album)
            # wins over album lookup genres. Other rows keep album lookup genres.
            # Styles are never changed here, so they do not transfer to related
            # recordings.
            decisions = self._all_plays.pop("_genre_decision")
            if "genres" not in self._all_plays:
                self._all_plays["genres"] = None
                self._enrichment_columns.append("genres")
            genres = self._all_plays["genres"]
            has_genres = [
                isinstance(labels, (list, tuple, set)) and bool(labels)
                for labels in genres
            ]
            self._all_plays["genres"] = [
                decision[0] if decision is not None else labels
                for decision, labels in zip(decisions, genres, strict=True)
            ]
            self._all_plays["genreSource"] = [
                (
                    decision[1]
                    if decision is not None
                    else "album_lookup" if present else None
                )
                for decision, present in zip(decisions, has_genres, strict=True)
            ]
            self._enrichment_columns.append("genreSource")

        if self._album_enricher is not None or self._genre_decisions:
            self._valid_plays = self._all_plays[
                self._all_plays["msPlayed"] >= MIN_PLAY_MS
            ].copy()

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

        ``overlong_records`` retains the reported duration and identifying fields
        for review, separately from all analytical datasets.

        :return: Dictionary of pipeline outputs keyed by name
        """
        records = self._all_plays.loc[
            self._all_plays["msPlayed"].notna(),
            self._all_plays.columns.intersection(
                _RECORD_COLUMNS + ["spotifyTrackURI"] + self._enrichment_columns,
                sort=False,
            ),
        ].copy()
        expanded = self._aggregator.expanded_records_df
        return {
            "import_overlap": self._import_overlap,
            "valid_plays": self._valid_plays,
            "overlong_records": self._overlong_records.loc[
                :,
                self._overlong_records.columns.intersection(
                    _RECORD_COLUMNS, sort=False
                ),
            ].copy(),
            "records": records,
            "unknown_duration_timestamps": self._all_plays.loc[
                self._all_plays["msPlayed"].isna(), ["timestamp"]
            ].copy(),
            "expanded_records": expanded.loc[
                :,
                expanded.columns.intersection(
                    _RECORD_COLUMNS
                    + self._enrichment_columns
                    + ["originalArtistName", "artist_role"],
                    sort=False,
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
