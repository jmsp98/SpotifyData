# src/listeningpattern_song.py
import pandas as pd
import numpy as np
from src.pipeline.constants import (
    MIN_LISTENS_FOR_PATTERN,
    MIN_PLAY_MS,
    MIN_DURATION_OCCURRENCES,
    MIN_PLAYS_FOR_PERCENTILE,
)


class SongListeningPatternAnalyser:
    """Analyses how much of each song is listened to on average.

    For songs with at least MIN_LISTENS_FOR_PATTERN valid listens, calculates what
    percentage of the song was played in each listen. Song length is determined using
    a tiered approach: mode (if appears 5+ times), 90th percentile (10+ plays), or max.
    """

    def __init__(self, df: pd.DataFrame) -> None:
        """Initialise analyser with raw listening data.

        :param df: DataFrame with columns artistName, trackName, msPlayed
        """
        self.df = df
        self.song_stats = None
        self.per_song_distribution = None
        self.overall_distribution = None
        self.length_distribution = None

    def analyse(self) -> "SongListeningPatternAnalyser":
        """Calculate all song listening pattern distributions.

        :return: Self for method chaining
        """
        self._calculate_song_stats()
        self._calculate_per_song_distribution()
        self._calculate_overall_distribution()
        self._calculate_length_distribution()
        return self

    def _calculate_song_stats(self) -> None:
        """Calculate statistics for each song including determined song length.

        Uses vectorized groupby operations instead of per-group iteration.
        """
        df_valid = self.df[self.df["msPlayed"] >= MIN_PLAY_MS].copy()

        # Count total plays (all) and valid plays per song
        all_counts = (
            self.df.groupby(["artistName", "trackName"])
            .size()
            .reset_index(name="listen_count")
        )
        valid_counts = (
            df_valid.groupby(["artistName", "trackName"])
            .agg(
                valid_plays=("msPlayed", "size"),
                avg_ms_played=("msPlayed", "mean"),
                max_ms_played=("msPlayed", "max"),
                p90_ms_played=("msPlayed", lambda x: x.quantile(0.90)),
            )
            .reset_index()
        )

        # Merge and filter by minimum listens
        stats = all_counts.merge(
            valid_counts, on=["artistName", "trackName"], how="inner"
        )
        stats = stats[stats["valid_plays"] >= MIN_LISTENS_FOR_PATTERN].copy()

        if len(stats) == 0:
            self.song_stats = pd.DataFrame()
            return

        # Determine song length using mode-based approach
        # Get the mode (most frequent msPlayed) per song from valid plays
        mode_df = self._compute_modes(df_valid, stats)
        stats = stats.merge(mode_df, on=["artistName", "trackName"], how="left")

        # Tiered approach: mode if occurrences >= MIN_DURATION_OCCURRENCES,
        # else p90 if valid_plays >= MIN_PLAYS_FOR_PERCENTILE, else max
        stats["song_length_ms"] = np.where(
            stats["mode_occurrences"] >= MIN_DURATION_OCCURRENCES,
            stats["mode_ms"],
            np.where(
                stats["valid_plays"] >= MIN_PLAYS_FOR_PERCENTILE,
                stats["p90_ms_played"],
                stats["max_ms_played"],
            ),
        )

        stats = stats[
            [
                "artistName",
                "trackName",
                "listen_count",
                "valid_plays",
                "song_length_ms",
                "mode_occurrences",
                "avg_ms_played",
            ]
        ].copy()

        self.song_stats = stats

        if len(self.song_stats) > 0:
            self._add_song_identifier()

    def _compute_modes(
        self, df_valid: pd.DataFrame, stats: pd.DataFrame
    ) -> pd.DataFrame:
        """Compute mode msPlayed and its occurrence count per song.

        :param df_valid: Valid plays DataFrame
        :param stats: Stats DataFrame with artistName/trackName to filter
        :return: DataFrame with artistName, trackName, mode_ms, mode_occurrences
        """
        # Filter to relevant songs only
        keys = stats[["artistName", "trackName"]]
        relevant = df_valid.merge(keys, on=["artistName", "trackName"], how="inner")

        # Get value counts per song
        vc = (
            relevant.groupby(["artistName", "trackName", "msPlayed"])
            .size()
            .reset_index(name="count")
        )
        # Get the mode (most frequent value) per song
        idx = vc.groupby(["artistName", "trackName"])["count"].idxmax()
        modes = vc.loc[idx, ["artistName", "trackName", "msPlayed", "count"]].rename(
            columns={"msPlayed": "mode_ms", "count": "mode_occurrences"}
        )

        return modes

    def _determine_song_length(
        self, valid_group: pd.DataFrame, valid_listen_count: int
    ) -> tuple[float, int]:
        """Determine song length using tiered approach based on data reliability.

        :param valid_group: DataFrame of valid plays for a single song
        :param valid_listen_count: Number of valid listens
        :return: Tuple of (song_length_ms, mode_occurrences)
        """
        duration_counts = valid_group["msPlayed"].value_counts()

        if (
            len(duration_counts) > 0
            and duration_counts.iloc[0] >= MIN_DURATION_OCCURRENCES
        ):
            song_length_ms = duration_counts.index[0]
            mode_occurrences = duration_counts.iloc[0]
        elif valid_listen_count >= MIN_PLAYS_FOR_PERCENTILE:
            song_length_ms = valid_group["msPlayed"].quantile(0.90)
            mode_occurrences = 0
        else:
            song_length_ms = valid_group["msPlayed"].max()
            mode_occurrences = 0

        return song_length_ms, mode_occurrences

    def _add_song_identifier(self) -> None:
        """Add combined artist-track identifier column to song stats."""
        song_id = self.song_stats["artistName"] + " — " + self.song_stats["trackName"]
        self.song_stats["song_id"] = song_id

    def _calculate_per_song_distribution(self) -> None:
        """Calculate listening percentage distribution for each individual song using 5% bins."""
        if self.song_stats is None or len(self.song_stats) == 0:
            self.per_song_distribution = pd.DataFrame()
            return

        bins = list(range(0, 101, 5))
        bin_labels = [f"{i}-{i+5}%" for i in range(0, 100, 5)]

        df_with_percentages = self._prepare_listening_percentages()
        skip_counts = self._calculate_skip_counts(df_with_percentages)

        distribution = self._bin_and_count_percentages(
            df_with_percentages, bins, bin_labels
        )
        distribution = self._add_metadata_to_distribution(distribution, skip_counts)
        distribution = self._format_and_sort_distribution(distribution, bin_labels)

        self.per_song_distribution = distribution

    def _prepare_listening_percentages(self) -> pd.DataFrame:
        """Merge listening data with song stats and calculate percentage played.

        :return: DataFrame with msPlayed_clipped and percent_played columns
        """
        df_with_length = self.df.merge(
            self.song_stats[["artistName", "trackName", "song_length_ms", "song_id"]],
            on=["artistName", "trackName"],
            how="inner",
        )

        df_with_length["msPlayed_clipped"] = df_with_length[
            ["msPlayed", "song_length_ms"]
        ].min(axis=1)

        percent_played = (
            df_with_length["msPlayed_clipped"] / df_with_length["song_length_ms"] * 100
        ).clip(0, 100)
        df_with_length["percent_played"] = percent_played

        return df_with_length

    def _calculate_skip_counts(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate number of skipped plays per song.

        :param df: DataFrame with msPlayed and song_id columns
        :return: DataFrame with song_id index and total_skips column
        """
        skipped_plays = df[df["msPlayed"] < MIN_PLAY_MS]
        skip_counts = skipped_plays.groupby("song_id").size()
        skip_counts_df = skip_counts.to_frame("total_skips")
        return skip_counts_df

    def _bin_and_count_percentages(
        self, df: pd.DataFrame, bins: list, bin_labels: list[str]
    ) -> pd.DataFrame:
        """Bin percentage values and count occurrences per song.

        :param df: DataFrame with percent_played column
        :param bins: List of bin edges
        :param bin_labels: List of bin label strings
        :return: DataFrame with song_id index and bin columns
        """
        df["bin"] = pd.cut(
            df["percent_played"], bins=bins, labels=bin_labels, include_lowest=True
        )

        distribution = (
            df.groupby(["song_id", "bin"], observed=False).size().unstack(fill_value=0)
        )
        distribution.columns = distribution.columns.astype(str)

        return distribution

    def _add_metadata_to_distribution(
        self, distribution: pd.DataFrame, skip_counts: pd.DataFrame
    ) -> pd.DataFrame:
        """Add total plays, skips, and formatted song length to distribution.

        :param distribution: Distribution DataFrame with song_id index
        :param skip_counts: DataFrame with skip counts per song
        :return: Distribution with added metadata columns
        """
        distribution = distribution.merge(
            self.song_stats[["song_id", "listen_count", "song_length_ms"]].set_index(
                "song_id"
            ),
            left_index=True,
            right_index=True,
            how="left",
        )

        distribution = distribution.merge(
            skip_counts, left_index=True, right_index=True, how="left"
        )
        distribution["total_skips"] = distribution["total_skips"].fillna(0).astype(int)

        distribution["song_length"] = distribution["song_length_ms"].apply(
            self._format_time_mm_ss
        )
        distribution = distribution.drop(columns=["song_length_ms"])
        distribution = distribution.rename(columns={"listen_count": "total_plays"})

        return distribution

    def _format_and_sort_distribution(
        self, distribution: pd.DataFrame, bin_labels: list[str]
    ) -> pd.DataFrame:
        """Reorder columns, sort rows, and reset index for final output.

        :param distribution: Distribution DataFrame with all columns
        :param bin_labels: List of bin label strings for column ordering
        :return: Formatted and sorted distribution DataFrame
        """
        cols = ["total_plays", "total_skips", "song_length"] + bin_labels
        distribution = distribution[cols]

        distribution = distribution.sort_values(
            by=["total_plays", "95-100%"], ascending=[False, False]
        )

        distribution = distribution.reset_index()
        distribution = distribution.rename(columns={"song_id": "song_name"})

        return distribution

    def _format_time_mm_ss(self, ms: float) -> str:
        """Format milliseconds as MM:SS string.

        :param ms: Time in milliseconds
        :return: Formatted time string
        """
        total_seconds = int(ms / 1000)
        mins = total_seconds // 60
        secs = total_seconds % 60
        formatted_time = f"{mins}:{secs:02d}"
        return formatted_time

    def _calculate_overall_distribution(self) -> None:
        """Calculate listening percentage distribution aggregated by song groups using 1% bins."""
        if self.song_stats is None or len(self.song_stats) == 0:
            self.overall_distribution = pd.DataFrame()
            return

        bins = list(range(0, 101, 1))
        bin_labels = [f"{i}-{i+1}%" for i in range(0, 100, 1)]

        df_binned = self._prepare_and_bin_listening_data(bins, bin_labels)
        groups = self._create_song_groups(df_binned)

        rows = self._build_group_distribution_rows(groups, bin_labels)

        self.overall_distribution = pd.DataFrame(rows)
        cols = ["group_name", "total_plays", "total_skips"] + bin_labels
        self.overall_distribution = self.overall_distribution[cols]

    def _prepare_and_bin_listening_data(
        self, bins: list, bin_labels: list[str]
    ) -> pd.DataFrame:
        """Merge listening data with song stats, calculate percentages, and bin them.

        :param bins: List of bin edges
        :param bin_labels: List of bin label strings
        :return: DataFrame with binned percent_played
        """
        df_with_length = self.df.merge(
            self.song_stats[["artistName", "trackName", "song_length_ms", "song_id"]],
            on=["artistName", "trackName"],
            how="inner",
        )

        df_with_length["msPlayed_clipped"] = df_with_length[
            ["msPlayed", "song_length_ms"]
        ].min(axis=1)

        percent_played = (
            df_with_length["msPlayed_clipped"] / df_with_length["song_length_ms"] * 100
        ).clip(0, 100)
        df_with_length["percent_played"] = percent_played

        df_with_length["bin"] = pd.cut(
            df_with_length["percent_played"],
            bins=bins,
            labels=bin_labels,
            include_lowest=True,
        )

        return df_with_length

    def _create_song_groups(self, df: pd.DataFrame) -> list[tuple[str, pd.DataFrame]]:
        """Create groups of listening data for different top N song sets.

        :param df: DataFrame with song_id column
        :return: List of (group_name, group_dataframe) tuples
        """
        top_songs = self.song_stats.sort_values("valid_plays", ascending=False)

        groups = [
            ("All Songs", df),
            ("Top 10", df[df["song_id"].isin(top_songs.head(10)["song_id"])]),
            ("Top 50", df[df["song_id"].isin(top_songs.head(50)["song_id"])]),
            ("Top 100", df[df["song_id"].isin(top_songs.head(100)["song_id"])]),
            ("Top 500", df[df["song_id"].isin(top_songs.head(500)["song_id"])]),
            ("Top 1000", df[df["song_id"].isin(top_songs.head(1000)["song_id"])]),
        ]

        return groups

    def _build_group_distribution_rows(
        self, groups: list[tuple[str, pd.DataFrame]], bin_labels: list[str]
    ) -> list[dict]:
        """Build distribution row for each group with bin counts and metadata.

        :param groups: List of (group_name, group_dataframe) tuples
        :param bin_labels: List of bin label strings
        :return: List of row dictionaries
        """
        rows = []
        for group_name, group_df in groups:
            if len(group_df) == 0:
                continue

            bin_value_counts = group_df["bin"].value_counts()
            bin_counts = bin_value_counts.reindex(bin_labels, fill_value=0)

            total_plays = len(group_df)
            skipped_plays = group_df[group_df["msPlayed"] < MIN_PLAY_MS]
            total_skips = len(skipped_plays)

            row = {
                "group_name": group_name,
                "total_plays": total_plays,
                "total_skips": total_skips,
            }

            for label in bin_labels:
                row[label] = bin_counts[label]

            rows.append(row)

        return rows

    def _calculate_length_distribution(self) -> None:
        """Calculate distribution of plays by song length aggregated by groups and by year using 10s bins."""
        if self.song_stats is None or len(self.song_stats) == 0:
            self.length_distribution = pd.DataFrame()
            return

        top_songs = self._prepare_songs_with_length_in_seconds()
        bins, bin_labels = self._create_length_bins()
        plays_with_length = self._prepare_songs_by_year()
        groups = self._create_length_groups(top_songs)

        rows = self._build_length_distribution_rows(
            groups, bins, bin_labels, plays_with_length
        )

        # Add yearly distribution rows
        yearly_rows = self._build_yearly_length_distribution_rows(
            plays_with_length, bins, bin_labels
        )
        rows.extend(yearly_rows)

        self.length_distribution = pd.DataFrame(rows)
        cols = ["group_name", "total_plays"] + bin_labels
        self.length_distribution = self.length_distribution[cols]

    def _prepare_songs_with_length_in_seconds(self) -> pd.DataFrame:
        """Get top songs sorted by valid plays and add length in seconds.

        :return: DataFrame with song_length_seconds column
        """
        top_songs = self.song_stats.sort_values("valid_plays", ascending=False).copy()
        top_songs["song_length_seconds"] = top_songs["song_length_ms"] / 1000
        return top_songs

    def _create_length_bins(self) -> tuple[list, list[str]]:
        """Create bins and labels for song length distribution.

        :return: Tuple of (bins list, bin_labels list)
        """
        bins = [0] + list(range(90, 610, 10)) + [float("inf")]
        bin_labels = (
            ["<1:30"]
            + [self._format_length_bin_label(i, i + 10) for i in range(90, 600, 10)]
            + [">10:00"]
        )
        return bins, bin_labels

    def _format_length_bin_label(self, start_sec: int, end_sec: int) -> str:
        """Format time bin label as MM:SS-MM:SS.

        :param start_sec: Start time in seconds
        :param end_sec: End time in seconds
        :return: Formatted bin label
        """
        start_min, start_s = divmod(start_sec, 60)
        end_min, end_s = divmod(end_sec, 60)
        label = f"{start_min}:{start_s:02d}-{end_min}:{end_s:02d}"
        return label

    def _create_length_groups(
        self, top_songs: pd.DataFrame
    ) -> list[tuple[str, pd.DataFrame]]:
        """Create groups of songs for different top N sets.

        :param top_songs: DataFrame sorted by valid plays
        :return: List of (group_name, group_dataframe) tuples
        """
        groups = [
            ("All Songs", top_songs.copy()),
            ("Top 10", top_songs.head(10).copy()),
            ("Top 50", top_songs.head(50).copy()),
            ("Top 100", top_songs.head(100).copy()),
            ("Top 500", top_songs.head(500).copy()),
            ("Top 1000", top_songs.head(1000).copy()),
        ]
        return groups

    def _build_length_distribution_rows(
        self,
        groups: list[tuple[str, pd.DataFrame]],
        bins: list,
        bin_labels: list[str],
        plays_with_length: pd.DataFrame,
    ) -> list[dict]:
        """Build distribution row for each group with play count per length bin.

        :param groups: List of (group_name, group_dataframe) tuples with song_id
        :param bins: List of bin edges
        :param bin_labels: List of bin label strings
        :param plays_with_length: DataFrame with all plays and song_length_seconds
        :return: List of row dictionaries
        """
        rows = []
        for group_name, group_df in groups:
            if len(group_df) == 0:
                continue

            # Filter plays to only those in this group
            group_plays = plays_with_length[
                plays_with_length["song_id"].isin(group_df["song_id"])
            ].copy()

            group_plays["bin"] = pd.cut(
                group_plays["song_length_seconds"],
                bins=bins,
                labels=bin_labels,
                include_lowest=True,
            )

            bin_value_counts = group_plays["bin"].value_counts()
            bin_counts = bin_value_counts.reindex(bin_labels, fill_value=0)

            total_plays = len(group_plays)

            row = {
                "group_name": group_name,
                "total_plays": total_plays,
            }

            for label in bin_labels:
                row[label] = bin_counts[label]

            rows.append(row)

        return rows

    def _prepare_songs_by_year(self) -> pd.DataFrame:
        """Get all plays with their years and song lengths.

        :return: DataFrame with song_id, year, and song_length_seconds columns for each play
        """
        df_with_year = self.df.merge(
            self.song_stats[["artistName", "trackName", "song_length_ms", "song_id"]],
            on=["artistName", "trackName"],
            how="inner",
        )

        df_with_year["song_length_seconds"] = df_with_year["song_length_ms"] / 1000

        return df_with_year[["song_id", "year", "song_length_seconds"]]

    def _build_yearly_length_distribution_rows(
        self, yearly_plays: pd.DataFrame, bins: list, bin_labels: list[str]
    ) -> list[dict]:
        """Build distribution row for each year with play count per length bin.

        :param yearly_plays: DataFrame with song_id, year, and song_length_seconds columns for each play
        :param bins: List of bin edges
        :param bin_labels: List of bin label strings
        :return: List of row dictionaries
        """
        rows = []

        for year in sorted(yearly_plays["year"].unique()):
            year_data = yearly_plays[yearly_plays["year"] == year].copy()

            if len(year_data) == 0:
                continue

            year_data["bin"] = pd.cut(
                year_data["song_length_seconds"],
                bins=bins,
                labels=bin_labels,
                include_lowest=True,
            )

            bin_value_counts = year_data["bin"].value_counts()
            bin_counts = bin_value_counts.reindex(bin_labels, fill_value=0)

            total_plays = len(year_data)

            row = {
                "group_name": str(int(year)),
                "total_plays": total_plays,
            }

            for label in bin_labels:
                row[label] = bin_counts[label]

            rows.append(row)

        return rows


def compute_song_listening_patterns(
    df: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Calculate all song listening pattern distributions from raw listening data.

    Analyses listening patterns for songs with sufficient data (20+ valid plays).
    Creates three output distributions: per-song (5% bins), overall by groups (1% bins),
    and song length by groups and years (10s bins).

    :param df: Raw listening DataFrame with columns artistName, trackName, msPlayed, year
    :return: Tuple of (per_song_distribution, overall_distribution, length_distribution)
    """
    analyser = SongListeningPatternAnalyser(df)
    analyser.analyse()

    result = (
        analyser.per_song_distribution,
        analyser.overall_distribution,
        analyser.length_distribution,
    )
    return result
