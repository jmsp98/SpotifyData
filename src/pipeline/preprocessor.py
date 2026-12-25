# src/preprocessor.py
import logging
import numpy as np
import pandas as pd
from src.pipeline.constants import MIN_PLAY_MS, MAX_PLAY_MS
from src.pipeline.column_map import COLUMN_MAP, EXCLUDED_RAW_COLUMNS
from src.pipeline.genre_snapshot import GenreDecisions
from src.pipeline.text_utils import (
    normalise_remix_delimiters,
    extract_featured_artist,
    extract_remix_artist,
    remove_remaster_parentheses,
    normalise_quotes,
)

logger = logging.getLogger(__name__)

NON_MUSIC_FIELDS = (
    "episode_name",
    "episode_show_name",
    "spotify_episode_uri",
    "audiobook_title",
    "audiobook_uri",
    "audiobook_chapter_uri",
    "audiobook_chapter_title",
)


def non_music_mask(df: pd.DataFrame) -> pd.Series:
    """Identify known nonmusic rows without a nonblank track name.

    :param df: DataFrame containing raw history fields
    :return: Boolean mask aligned to the input rows
    """
    present = [field for field in NON_MUSIC_FIELDS if field in df.columns]
    if not present:
        return pd.Series(False, index=df.index)
    fields = df[present].astype("string").apply(lambda col: col.str.strip())
    has_non_music = fields.ne("").fillna(False).any(axis=1)
    if "master_metadata_track_name" in df:
        track = df["master_metadata_track_name"].astype("string").str.strip()
        has_track = track.ne("").fillna(False)
    else:
        has_track = pd.Series(False, index=df.index)
    return has_non_music & ~has_track


class DataPreprocessor:
    """Preprocesses raw Spotify streaming data.

    Handles data transformation, cleaning, feature extraction, and filtering.
    Stores intermediate artifacts on instance attributes.

    Attributes after calling process():
      - _all_plays: DataFrame with all plays after preprocessing
      - _valid_plays: DataFrame filtered by MIN_PLAY_MS
      - _overlong_records: Validated records longer than one hour, for review
      - _normalisation_changes: List of track names that were normalised
    """

    def __init__(self) -> None:
        """Initialise preprocessor."""
        self._all_plays = None
        self._valid_plays = None
        self._overlong_records = None
        self._normalisation_changes = None

    def process(
        self, df: pd.DataFrame, genre_decisions: GenreDecisions | None = None
    ) -> "DataPreprocessor":
        """Process raw DataFrame through all transformation steps.

        :param df: Raw DataFrame from JSON records
        :param genre_decisions: Optional broad genres keyed by original listening context
        :return: Self for method chaining
        """
        df = self._normalise_columns(df)
        df = self._parse_timestamps(df)
        df = self._validate_durations(df)
        overlong = df["msPlayed"] > MAX_PLAY_MS
        self._overlong_records = (
            self._normalise_timezone(df.loc[overlong].copy())
            .sort_values("timestamp", kind="stable")
            .reset_index(drop=True)
        )
        df = df.loc[~overlong].copy()
        if genre_decisions:
            albums = df.get("albumName", pd.Series(None, index=df.index, dtype=object))
            df["_genre_decision"] = [
                genre_decisions.get(
                    (
                        artist,
                        track,
                        album if isinstance(album, str) and album.strip() else None,
                    )
                )
                for artist, track, album in zip(
                    df["artistName"], df["trackName"], albums, strict=True
                )
            ]
        df = self._normalise_track_names(df)
        df = self._add_featured_artist(df)
        df = self._add_remix_artist(df)

        df = df.sort_values("timestamp", kind="stable").reset_index(drop=True)
        df = self._normalise_timezone(df)
        df = self._add_date_columns(df)
        df_filtered = self._filter_by_minimum_duration(df)

        self._all_plays = df
        self._valid_plays = df_filtered

        return self

    def _normalise_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """Rename columns and drop rows with missing critical data.

        :param df: Raw DataFrame from JSON
        :return: DataFrame with normalised columns
        """
        df = df.loc[~non_music_mask(df)]
        excluded = [c for c in EXCLUDED_RAW_COLUMNS if c in df.columns]
        df = df.drop(columns=excluded).rename(columns=COLUMN_MAP)
        df = df.drop(columns=["incognitoMode"], errors="ignore")
        for column in ("artistName", "trackName"):
            if column not in df:
                df[column] = pd.Series(index=df.index, dtype="object")
        df = df.dropna(subset=["artistName", "trackName"])
        return df

    def _parse_timestamps(self, df: pd.DataFrame) -> pd.DataFrame:
        """Parse timestamp strings to datetime objects.

        :param df: DataFrame with timestamp column
        :return: DataFrame with parsed timestamps
        """
        if "timestamp" not in df:
            df["timestamp"] = None
        df["timestamp"] = pd.to_datetime(
            df["timestamp"], utc=True, format="mixed", errors="coerce"
        )
        return df

    def _normalise_track_names(self, df: pd.DataFrame) -> pd.DataFrame:
        """Normalise remix delimiter formats in trackName column.

        :param df: DataFrame with trackName column
        :return: DataFrame with normalised trackName values
        """
        original_track_names = df["trackName"].copy()

        # First normalize remix delimiters (converts dashes to parentheses)
        df["trackName"] = df["trackName"].apply(normalise_remix_delimiters)
        # Standardize quotes (straight vs curly) and other punctuation
        df["trackName"] = df["trackName"].apply(normalise_quotes)
        # Then remove remastered parentheses (must be done after normalization)
        df["trackName"] = df["trackName"].apply(remove_remaster_parentheses)

        # Unify casing: find the most frequent casing for each song and use it for all instances
        # This prevents "Song A" and "song A" being counted separately
        df["track_lower"] = df["trackName"].str.lower()

        # Find canonical name (most frequent spelling) for each (artist, lower_track) tuple.
        # Using value_counts is faster than groupby-transform-mode.
        name_counts = (
            df.groupby(["artistName", "track_lower", "trackName"])
            .size()
            .reset_index(name="_count")
        )
        canonical = (
            name_counts.sort_values("_count", ascending=False)
            .drop_duplicates(subset=["artistName", "track_lower"], keep="first")
            .drop(columns=["_count"])
            .rename(columns={"trackName": "_canonical"})
        )
        df = df.merge(canonical, on=["artistName", "track_lower"], how="left")
        df["trackName"] = df["_canonical"]
        df = df.drop(columns=["track_lower", "_canonical"])

        changed_mask = original_track_names.values != df["trackName"].values
        changed_tracks = original_track_names[changed_mask].unique().tolist()
        self._normalisation_changes = sorted(changed_tracks) if changed_tracks else []

        return df

    def _add_featured_artist(self, df: pd.DataFrame) -> pd.DataFrame:
        """Extract and add featuredArtist column from trackName.

        :param df: DataFrame with trackName column
        :return: DataFrame with featuredArtist column added
        """
        df["featuredArtist"] = df["trackName"].apply(extract_featured_artist)
        return df

    def _add_remix_artist(self, df: pd.DataFrame) -> pd.DataFrame:
        """Extract and add remixArtist column from trackName.

        :param df: DataFrame with trackName column
        :return: DataFrame with remixArtist column added
        """
        # Get list of known artists and pre-sort with lowercased versions (once)
        known_artists = df["artistName"].unique().tolist()
        sorted_artists_with_lower = [
            (a, a.lower()) for a in sorted(known_artists, key=len, reverse=True)
        ]

        # Cache for repeated track names
        remix_cache = {}

        def get_remix_artist(track_name):
            if pd.isna(track_name) or not track_name:
                return None
            if track_name not in remix_cache:
                remix_cache[track_name] = extract_remix_artist(
                    track_name, sorted_artists_with_lower
                )
            return remix_cache[track_name]

        # Vectorized extraction of remix artists
        df["remixArtist"] = df["trackName"].apply(get_remix_artist)
        return df

    def _validate_durations(self, df: pd.DataFrame) -> pd.DataFrame:
        """Reject durations that cannot fit between the Unix epoch and the timestamp.

        :param df: DataFrame with optional msPlayed column
        :return: DataFrame with validated numeric durations
        """
        if "msPlayed" not in df:
            df["msPlayed"] = float("nan")
        durations = pd.to_numeric(df["msPlayed"].astype("str"), errors="coerce").astype(
            "float64"
        )
        durations = durations.mask(
            df["msPlayed"].map(lambda value: isinstance(value, bool))
        )
        # Preserve sub-millisecond precision without converting to nanoseconds,
        # which can overflow for otherwise representable timestamps.
        timestamps = df["timestamp"]
        epoch_ms = (
            timestamps.astype("int64").astype("float64")
            / {
                "s": 0.001,
                "ms": 1,
                "us": 1000,
                "ns": 1000000,
            }[timestamps.dt.unit]
        )
        valid = timestamps.notna() & (epoch_ms >= 0)
        df["msPlayed"] = durations.where(
            valid & (durations >= 0) & np.isfinite(durations) & (durations <= epoch_ms)
        )
        unknown_count = df["msPlayed"].isna().sum()
        if unknown_count:
            logger.warning("Excluded %d records with unknown duration", unknown_count)
        return df

    def _normalise_timezone(self, df: pd.DataFrame) -> pd.DataFrame:
        """Convert timestamps to UTC and remove timezone info for grouping.

        :param df: DataFrame with timezone-aware timestamps
        :return: DataFrame with timezone-naive UTC timestamps
        """
        df["timestamp"] = df["timestamp"].dt.tz_convert("UTC").dt.tz_localize(None)
        return df

    def _add_date_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add date, month, and year columns derived from timestamp.

        :param df: DataFrame with timestamp column
        :return: DataFrame with date columns
        """
        df["date"] = df["timestamp"].dt.date
        df["month"] = df["timestamp"].dt.to_period("M")
        df["year"] = df["timestamp"].dt.year
        return df

    def _filter_by_minimum_duration(self, df: pd.DataFrame) -> pd.DataFrame:
        """Filter to plays meeting minimum duration threshold.

        :param df: DataFrame with msPlayed column
        :return: Filtered DataFrame copy
        """
        df_filtered = df[df["msPlayed"] >= MIN_PLAY_MS].copy()
        return df_filtered

    @property
    def all_plays(self) -> pd.DataFrame | None:
        """All preprocessed plays before minimum-duration filtering."""
        return self._all_plays

    @property
    def valid_plays(self) -> pd.DataFrame | None:
        """Preprocessed plays that pass minimum-duration filtering."""
        return self._valid_plays

    @property
    def overlong_records(self) -> pd.DataFrame | None:
        """Validated records longer than one hour, excluded from analysis."""
        return self._overlong_records

    @property
    def normalisation_changes(self) -> list[str] | None:
        """Track names changed during normalisation."""
        return self._normalisation_changes
