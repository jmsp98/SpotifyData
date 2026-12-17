import pandas as pd

from src.pipeline.constants import MIN_PLAY_MS, OUTPUT_DECIMAL_PLACES


class Aggregator:
    """Stateful aggregator that computes play-count DataFrames for the dashboard.

    Usage::

        agg = Aggregator(df, df_filtered).compute_all()
        agg.plays_per_song_df  # access results via properties
    """

    def __init__(self, all_plays: pd.DataFrame, valid_plays: pd.DataFrame) -> None:
        """Initialise aggregator with full and filtered datasets.

        :param all_plays: Full DataFrame with all plays for summary statistics
        :param valid_plays: DataFrame with valid plays (≥MIN_PLAY_MS) for detailed aggregations
        """
        self._all_plays = all_plays
        self._valid_plays = valid_plays

        self._play_summary = None
        self._plays_per_song = None
        self._plays_per_year = None

        self._plays_per_artist = None
        self._plays_per_artist_day = None
        self._plays_per_artist_year = None

        self._plays_per_album = None
        self._plays_per_album_year = None

        self._expanded_valid_plays = None

    def _compute_play_summary(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate overall listening statistics.

        :param df: DataFrame with msPlayed, artistName, and trackName columns
        :return: Single-row DataFrame with summary statistics
        """
        total_milliseconds = df["msPlayed"].sum()
        total_minutes = total_milliseconds / 60000
        total_hours = total_milliseconds / 3600000
        plays = self._valid_plays
        unique_songs = plays[["artistName", "trackName"]].drop_duplicates().shape[0]

        return pd.DataFrame(
            [
                {
                    "total_plays": len(plays),
                    "unknown_durations": int(df["msPlayed"].isna().sum()),
                    "total_time_minutes": round(total_minutes, OUTPUT_DECIMAL_PLACES),
                    "total_time_hours": round(total_hours, OUTPUT_DECIMAL_PLACES),
                    "unique_artists": plays["artistName"].nunique(),
                    "unique_songs": unique_songs,
                }
            ]
        )

    def _compute_plays_per_song(self, df: pd.DataFrame) -> pd.DataFrame:
        """Count plays per song sorted by popularity.

        :param df: DataFrame with artistName and trackName columns
        :return: DataFrame with artistName, trackName, and play_count columns
        """
        plays = (
            df.groupby(["artistName", "trackName"])
            .size()
            .reset_index(name="play_count")
        )
        sorted_plays = plays.sort_values("play_count", ascending=False)
        return sorted_plays

    def _compute_plays_per_year(self, df: pd.DataFrame) -> pd.DataFrame:
        """Count plays per song per year.

        :param df: DataFrame with artistName, trackName, and year columns
        :return: DataFrame sorted by year then play count descending
        """
        plays = (
            df.groupby(["artistName", "trackName", "year"])
            .size()
            .reset_index(name="plays")
        )
        sorted_plays = plays.sort_values(["year", "plays"], ascending=[True, False])
        return sorted_plays

    def _compute_plays_per_album(self, df: pd.DataFrame) -> pd.DataFrame:
        """Aggregate play counts and listening time per album.

        :param df: DataFrame with albumName, artistName, trackName, and msPlayed columns
        :return: DataFrame with album stats sorted by play count descending
        """
        if "albumName" not in df.columns:
            return pd.DataFrame()

        df_with_album = df[df["albumName"].notna() & (df["albumName"] != "")].copy()
        if df_with_album.empty:
            return pd.DataFrame()

        aggregated = (
            df_with_album.groupby(["albumName", "artistName"])
            .agg(
                play_count=("msPlayed", "size"),
                time_played_mins=("msPlayed", self._sum_milliseconds_to_minutes),
                unique_tracks=("trackName", "nunique"),
            )
            .reset_index()
        )

        sorted_df = aggregated.sort_values("play_count", ascending=False).reset_index(
            drop=True
        )
        return sorted_df

    def _compute_plays_per_album_year(self, df: pd.DataFrame) -> pd.DataFrame:
        """Aggregate play counts per album per year.

        :param df: DataFrame with albumName, artistName, year, and msPlayed columns
        :return: DataFrame sorted by year then play count descending
        """
        if "albumName" not in df.columns:
            return pd.DataFrame()

        df_with_album = df[df["albumName"].notna() & (df["albumName"] != "")].copy()
        if df_with_album.empty:
            return pd.DataFrame()

        aggregated = (
            df_with_album.groupby(["albumName", "artistName", "year"])
            .agg(
                plays=("msPlayed", "size"),
                time_played_mins=("msPlayed", self._sum_milliseconds_to_minutes),
            )
            .reset_index()
        )

        sorted_df = aggregated.sort_values(["year", "plays"], ascending=[True, False])
        return sorted_df

    def _reorder_artist_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """Reorder columns for artist aggregations.

        Orders columns as: artistName, play_count, role columns, time_played_mins, then top songs.

        :param df: DataFrame with artist aggregation columns
        :return: DataFrame with reordered columns
        """
        base_cols = ["artistName", "play_count"]
        role_cols = []
        if "main_artist_plays" in df.columns:
            role_cols.append("main_artist_plays")
        if "featured_artist_plays" in df.columns:
            role_cols.append("featured_artist_plays")
        if "remix_artist_plays" in df.columns:
            role_cols.append("remix_artist_plays")

        time_cols = ["time_played_mins"]
        top_cols = [col for col in df.columns if col.startswith("top")]

        ordered_cols = base_cols + role_cols + time_cols + top_cols
        return df[ordered_cols]

    def _sum_milliseconds_to_minutes(self, ms_series: pd.Series) -> float:
        """Convert sum of milliseconds to minutes.

        :param ms_series: Series of millisecond values
        :return: Total minutes rounded to OUTPUT_DECIMAL_PLACES
        """
        total_milliseconds = ms_series.sum()
        total_minutes = total_milliseconds / 60000
        return round(total_minutes, OUTPUT_DECIMAL_PLACES)

    def _expand_dataframe(self, df: pd.DataFrame) -> pd.DataFrame:
        """Expand DataFrame for featured and remix artists based on config.

        :param df: DataFrame to potentially expand
        :return: Expanded DataFrame if features enabled, otherwise original DataFrame
        """
        # Mark all original rows as 'main' artist plays
        df = df.copy()
        df["artist_role"] = "main"

        df_expanded = self._expand_for_featured_artists(df)
        df_expanded = self._expand_for_remix_artists(df_expanded)

        return df_expanded

    def _expand_for_featured_artists(self, df: pd.DataFrame) -> pd.DataFrame:
        """Expand DataFrame to include rows for featured artists.

        For each row with a featuredArtist, creates additional rows where the
        featured artists are treated as the main artist. This allows plays to
        be counted for both main and featured artists without duplication.

        :param df: DataFrame with artistName and featuredArtist columns
        :return: Expanded DataFrame with additional rows for featured artists
        """
        from src.pipeline.text_utils import split_featured_artists

        # Preserve original artist name before expansion
        df = df.copy()
        df["originalArtistName"] = df["artistName"]

        # Get set of known artists (all main artists in the data)
        known_artists = set(df["artistName"].unique())

        # Cache for repeated featured artist strings
        featured_cache = {}

        def get_featured_artists(featured_str):
            if pd.isna(featured_str) or not featured_str:
                return []
            if featured_str not in featured_cache:
                featured_cache[featured_str] = split_featured_artists(
                    featured_str, known_artists
                )
            return featured_cache[featured_str]

        # Extract featured artists for all rows
        df["_featured_list"] = df["featuredArtist"].apply(get_featured_artists)

        # Filter to rows that have featured artists and explode
        rows_with_featured = df[df["_featured_list"].apply(len) > 0].copy()

        if not rows_with_featured.empty:
            # Explode the featured artist lists into separate rows
            featured_rows = rows_with_featured.explode("_featured_list")
            featured_rows["artistName"] = featured_rows["_featured_list"]
            featured_rows["artist_role"] = "featured"
            featured_rows = featured_rows.drop(columns=["_featured_list"])

            # Drop the temporary column from original df
            df = df.drop(columns=["_featured_list"])

            # Combine original and featured rows
            expanded_df = pd.concat([df, featured_rows], ignore_index=True)
        else:
            expanded_df = df.drop(columns=["_featured_list"])

        return expanded_df

    def _expand_for_remix_artists(self, df: pd.DataFrame) -> pd.DataFrame:
        """Expand DataFrame to include rows for remix artists.

        Uses the pre-computed remixArtist column from preprocessing to create
        additional rows where remix artists are treated as the main artist.

        :param df: DataFrame with artistName and remixArtist columns
        :return: Expanded DataFrame with additional rows for remix artists
        """
        # Preserve original artist name before expansion
        df = df.copy()
        if "originalArtistName" not in df.columns:
            df["originalArtistName"] = df["artistName"]

        # Filter to rows that have remix artists
        remix_rows = df[df["remixArtist"].notna()].copy()

        if not remix_rows.empty:
            # Create additional rows for remix artists
            remix_rows["artistName"] = remix_rows["remixArtist"]
            remix_rows["artist_role"] = "remix"
            # Combine original and remix rows
            expanded_df = pd.concat([df, remix_rows], ignore_index=True)
        else:
            expanded_df = df

        return expanded_df

    def _add_all_top_songs(
        self, artist_df: pd.DataFrame, plays_df: pd.DataFrame
    ) -> pd.DataFrame:
        """Add top 3 songs columns for all artists efficiently.

        :param artist_df: DataFrame with artist aggregations
        :param plays_df: DataFrame with all plays (expanded for featured/remix)
        :return: DataFrame with top song columns added
        """
        # Determine which artist column to use
        artist_col = (
            "originalArtistName"
            if "originalArtistName" in plays_df.columns
            else "artistName"
        )

        # Count plays per artist-track combination
        track_counts = (
            plays_df.groupby(["artistName", "trackName", artist_col])
            .size()
            .reset_index(name="plays")
        )

        # Get top 3 songs per artist
        top_songs = (
            track_counts.sort_values(["artistName", "plays"], ascending=[True, False])
            .groupby("artistName")
            .head(3)
        )

        # Pivot to create columns for each top song
        for i in range(1, 4):
            # Get the i-th song for each artist
            rank_songs = top_songs.groupby("artistName").nth(i - 1).reset_index()
            rank_songs[f"top{i}_title"] = (
                rank_songs["trackName"] + " - " + rank_songs[artist_col]
            )
            rank_songs[f"top{i}_plays"] = rank_songs["plays"]

            # Merge into artist_df
            artist_df = artist_df.merge(
                rank_songs[["artistName", f"top{i}_title", f"top{i}_plays"]],
                on="artistName",
                how="left",
            )

        return artist_df

    def compute_all(self, expanded_records: pd.DataFrame | None = None) -> "Aggregator":
        """Compute all aggregations and store results as attributes.

        :param expanded_records: Optional records with artist credits already resolved
        :return: Self for method chaining
        """
        self._play_summary = self._compute_play_summary(self._all_plays)

        self._plays_per_song = self._compute_plays_per_song(self._valid_plays)
        self._plays_per_year = self._compute_plays_per_year(self._valid_plays)

        # Resolve artist names once using the same context for plays and skips.
        self.expanded_records_df = (
            self._expand_dataframe(self._all_plays[self._all_plays["msPlayed"].notna()])
            if expanded_records is None
            else expanded_records.copy()
        )
        df_expanded = self.expanded_records_df[
            self.expanded_records_df["msPlayed"] >= MIN_PLAY_MS
        ].copy()
        self._expanded_valid_plays = df_expanded

        self._plays_per_artist = self._plays_per_artist_from_expanded(df_expanded)
        self._plays_per_artist_day = self._plays_per_artist_day_from_expanded(
            df_expanded
        )
        self._plays_per_artist_year = self._plays_per_artist_year_from_expanded(
            df_expanded
        )

        self._plays_per_album = self._compute_plays_per_album(self._valid_plays)
        self._plays_per_album_year = self._compute_plays_per_album_year(
            self._valid_plays
        )

        for result, source, keys in [
            (self._plays_per_artist, self.expanded_records_df, ["artistName"]),
            (
                self._plays_per_artist_day,
                self.expanded_records_df,
                ["artistName", "date"],
            ),
            (
                self._plays_per_artist_year,
                self.expanded_records_df,
                ["artistName", "year"],
            ),
            (self._plays_per_album, self._all_plays, ["albumName", "artistName"]),
            (
                self._plays_per_album_year,
                self._all_plays,
                ["albumName", "artistName", "year"],
            ),
        ]:
            if result.empty:
                continue
            totals = (
                source.groupby(keys)["msPlayed"]
                .sum()
                .div(60000)
                .round(OUTPUT_DECIMAL_PLACES)
            )
            result["time_played_mins"] = (
                pd.MultiIndex.from_frame(result[keys]).map(totals)
                if len(keys) > 1
                else result[keys[0]].map(totals)
            )

        return self

    # ── Pre-expanded artist aggregation helpers ──────────────────────────

    def _plays_per_artist_from_expanded(
        self, df_expanded: pd.DataFrame
    ) -> pd.DataFrame:
        """Aggregate play counts and time per artist from pre-expanded DataFrame.

        :param df_expanded: Already-expanded DataFrame
        :return: DataFrame with artist stats sorted by play count
        """
        aggregated = (
            df_expanded.groupby("artistName")
            .agg(
                play_count=("msPlayed", "size"),
                time_played_mins=("msPlayed", self._sum_milliseconds_to_minutes),
            )
            .reset_index()
        )

        # Aggregate by artist role for separate counts
        role_counts = (
            df_expanded.groupby(["artistName", "artist_role"])
            .size()
            .unstack(fill_value=0)
        )
        role_counts = role_counts.reset_index()

        role_column_map = {
            "main": "main_artist_plays",
            "featured": "featured_artist_plays",
            "remix": "remix_artist_plays",
        }
        role_counts = role_counts.rename(columns=role_column_map)

        aggregated = aggregated.merge(role_counts, on="artistName", how="left")

        result_df = self._add_all_top_songs(aggregated, df_expanded)

        for i in range(1, 4):
            col = f"top{i}_plays"
            if col in result_df.columns:
                result_df[col] = result_df[col].astype("Int64")

        for col in ["main_artist_plays", "featured_artist_plays", "remix_artist_plays"]:
            if col in result_df.columns:
                result_df[col] = result_df[col].astype("Int64")

        has_featured = "featured_artist_plays" in result_df.columns
        has_remix = "remix_artist_plays" in result_df.columns
        if not (has_featured or has_remix) and "main_artist_plays" in result_df.columns:
            result_df = result_df.drop(columns=["main_artist_plays"])

        result_df = self._reorder_artist_columns(result_df)

        sorted_df = result_df.sort_values("play_count", ascending=False).reset_index(
            drop=True
        )
        return sorted_df

    def _plays_per_artist_day_from_expanded(
        self, df_expanded: pd.DataFrame
    ) -> pd.DataFrame:
        """Aggregate plays per artist per day from pre-expanded DataFrame.

        :param df_expanded: Already-expanded DataFrame
        :return: DataFrame sorted by date then play count descending
        """
        aggregated = (
            df_expanded.groupby(["artistName", "date"])
            .agg(
                plays=("msPlayed", "size"),
                time_played_mins=("msPlayed", self._sum_milliseconds_to_minutes),
            )
            .reset_index()
        )
        return aggregated.sort_values(["date", "plays"], ascending=[True, False])

    def _plays_per_artist_year_from_expanded(
        self, df_expanded: pd.DataFrame
    ) -> pd.DataFrame:
        """Aggregate plays per artist per year from pre-expanded DataFrame.

        :param df_expanded: Already-expanded DataFrame
        :return: DataFrame sorted by year then play count descending
        """
        aggregated = (
            df_expanded.groupby(["artistName", "year"])
            .agg(
                plays=("msPlayed", "size"),
                time_played_mins=("msPlayed", self._sum_milliseconds_to_minutes),
                unique_songs=("trackName", "nunique"),
            )
            .reset_index()
        )
        return aggregated.sort_values(["year", "plays"], ascending=[True, False])

    @property
    def play_summary_df(self) -> pd.DataFrame | None:
        """Overall play summary DataFrame."""
        return self._play_summary

    @property
    def plays_per_song_df(self) -> pd.DataFrame | None:
        """Plays per song DataFrame."""
        return self._plays_per_song

    @property
    def plays_per_year_df(self) -> pd.DataFrame | None:
        """Plays per year DataFrame."""
        return self._plays_per_year

    @property
    def plays_per_artist_df(self) -> pd.DataFrame | None:
        """Plays per artist DataFrame."""
        return self._plays_per_artist

    @property
    def plays_per_artist_day_df(self) -> pd.DataFrame | None:
        """Plays per artist per day DataFrame."""
        return self._plays_per_artist_day

    @property
    def plays_per_artist_year_df(self) -> pd.DataFrame | None:
        """Plays per artist per year DataFrame."""
        return self._plays_per_artist_year

    @property
    def plays_per_album_df(self) -> pd.DataFrame | None:
        """Plays per album DataFrame."""
        return self._plays_per_album

    @property
    def plays_per_album_year_df(self) -> pd.DataFrame | None:
        """Plays per album per year DataFrame."""
        return self._plays_per_album_year

    @property
    def expanded_valid_plays_df(self) -> pd.DataFrame | None:
        """Expanded valid plays with featured/remix artist rows duplicated."""
        return self._expanded_valid_plays
