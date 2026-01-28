import pandas as pd

from src.constants import OUTPUT_DECIMAL_PLACES

class Aggregator:
    """Stateful aggregator that stores computed DataFrames on attributes.

    Usage:
        agg = Aggregator(df, df_filtered)
        agg.compute_all()
        # results available as agg._plays_per_song, etc.
    
    Attributes after calling compute methods:
      - _play_summary: Overall listening statistics
      - _plays_per_song: Play counts per song
      - _plays_per_day: Play counts per song per day
      - _plays_per_month: Play counts per song per month
      - _plays_per_year: Play counts per song per year
      - _plays_per_artist: Play counts and time per artist
      - _plays_per_artist_day: Play counts and time per artist per day
      - _plays_per_artist_month: Play counts and time per artist per month
      - _plays_per_artist_year: Play counts and time per artist per year
    """

    def __init__(self, all_plays: pd.DataFrame, valid_plays: pd.DataFrame, config: dict = None) -> None:
        """Initialise aggregator with full and filtered datasets.
        
        :param all_plays: Full DataFrame with all plays for summary statistics
        :param valid_plays: DataFrame with valid plays (≥MIN_PLAY_MS) for detailed aggregations
        :param config: Configuration dictionary with toggle options
        """
        self._all_plays = all_plays
        self._valid_plays = valid_plays
        self._config = config or {}

        self._play_summary = None
        self._plays_per_song = None
        self._plays_per_day = None
        self._plays_per_month = None
        self._plays_per_year = None

        self._plays_per_artist = None
        self._plays_per_artist_day = None
        self._plays_per_artist_month = None
        self._plays_per_artist_year = None

    def play_summary(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate overall listening statistics.
        
        :param df: DataFrame with msPlayed, artistName, and trackName columns
        :return: Single-row DataFrame with summary statistics
        """
        total_milliseconds = df["msPlayed"].sum()
        total_minutes = total_milliseconds / 60000
        total_hours = total_milliseconds / 3600000
        unique_songs = df[["artistName", "trackName"]].drop_duplicates().shape[0]
        
        return pd.DataFrame(
            [{
                "total_plays": len(df),
                "total_time_minutes": round(total_minutes, OUTPUT_DECIMAL_PLACES),
                "total_time_hours": round(total_hours, OUTPUT_DECIMAL_PLACES),
                "unique_artists": df["artistName"].nunique(),
                "unique_songs": unique_songs,
            }]
        )

    def plays_per_song(self, df: pd.DataFrame) -> pd.DataFrame:
        """Count plays per song sorted by popularity.
        
        :param df: DataFrame with artistName and trackName columns
        :return: DataFrame with artistName, trackName, and play_count columns
        """
        plays = df.groupby(["artistName", "trackName"]).size().reset_index(name="play_count")
        sorted_plays = plays.sort_values("play_count", ascending=False)
        return sorted_plays

    def plays_per_day(self, df: pd.DataFrame) -> pd.DataFrame:
        """Count plays per song per day.
        
        :param df: DataFrame with artistName, trackName, and date columns
        :return: DataFrame sorted by date then play count descending
        """
        plays = df.groupby(["artistName", "trackName", "date"]).size().reset_index(name="plays")
        sorted_plays = plays.sort_values(["date", "plays"], ascending=[True, False])
        return sorted_plays

    def plays_per_month(self, df: pd.DataFrame) -> pd.DataFrame:
        """Count plays per song per month.
        
        :param df: DataFrame with artistName, trackName, and month columns
        :return: DataFrame sorted by month then play count descending
        """
        plays = df.groupby(["artistName", "trackName", "month"]).size().reset_index(name="plays")
        sorted_plays = plays.sort_values(["month", "plays"], ascending=[True, False])
        return sorted_plays

    def plays_per_year(self, df: pd.DataFrame) -> pd.DataFrame:
        """Count plays per song per year.
        
        :param df: DataFrame with artistName, trackName, and year columns
        :return: DataFrame sorted by year then play count descending
        """
        plays = df.groupby(["artistName", "trackName", "year"]).size().reset_index(name="plays")
        sorted_plays = plays.sort_values(["year", "plays"], ascending=[True, False])
        return sorted_plays

    def plays_per_artist(self, df: pd.DataFrame) -> pd.DataFrame:
        """Aggregate play counts and listening time per artist.
        
        Includes plays for featured artists by expanding the DataFrame if enabled in config.
        Also includes top 3 songs for each artist.
        
        :param df: DataFrame with artistName, featuredArtist, trackName, and msPlayed columns
        :return: DataFrame with artistName, play_count, time_played_mins, and top song columns
        """
        include_featured = self._config.get('include_featured_artists', 0)
        df_expanded = self._expand_for_featured_artists(df) if include_featured else df
        
        include_remix = self._config.get('include_remix_artists', 0)
        df_expanded = self._expand_for_remix_artists(df_expanded) if include_remix else df_expanded
        
        aggregated = df_expanded.groupby("artistName").agg(
            play_count=("msPlayed", "size"),
            time_played_mins=("msPlayed", self._sum_milliseconds_to_minutes),
        ).reset_index()
        
        # Add top 3 songs for each artist
        rows = []
        for artist, artist_df in df_expanded.groupby("artistName"):
            artist_row = aggregated[aggregated["artistName"] == artist].iloc[0].to_dict()
            self._add_top_songs(artist_row, artist_df)
            rows.append(artist_row)
        
        result_df = pd.DataFrame(rows)
        
        # Convert plays columns to nullable integer type to avoid .0 in CSV
        for i in range(1, 4):
            col = f"top{i}_plays"
            if col in result_df.columns:
                result_df[col] = result_df[col].astype("Int64")
        
        sorted_df = result_df.sort_values("play_count", ascending=False).reset_index(drop=True)
        return sorted_df

    def plays_per_artist_day(self, df: pd.DataFrame) -> pd.DataFrame:
        """Aggregate plays and listening time per artist per day.
        
        Includes plays for featured artists by expanding the DataFrame if enabled in config.
        
        :param df: DataFrame with artistName, featuredArtist, date, and msPlayed columns
        :return: DataFrame sorted by date then play count descending
        """
        include_featured = self._config.get('include_featured_artists', 0)
        df_expanded = self._expand_for_featured_artists(df) if include_featured else df
        
        include_remix = self._config.get('include_remix_artists', 0)
        df_expanded = self._expand_for_remix_artists(df_expanded) if include_remix else df_expanded
        
        aggregated = df_expanded.groupby(["artistName", "date"]).agg(
            plays=("msPlayed", "size"),
            time_played_mins=("msPlayed", self._sum_milliseconds_to_minutes),
        ).reset_index()
        sorted_aggregated = aggregated.sort_values(["date", "plays"], ascending=[True, False])
        return sorted_aggregated

    def plays_per_artist_month(self, df: pd.DataFrame) -> pd.DataFrame:
        """Aggregate plays and listening time per artist per month.
        
        Includes plays for featured artists by expanding the DataFrame if enabled in config.
        
        :param df: DataFrame with artistName, featuredArtist, month, and msPlayed columns
        :return: DataFrame sorted by month then play count descending
        """
        include_featured = self._config.get('include_featured_artists', 0)
        df_expanded = self._expand_for_featured_artists(df) if include_featured else df
        
        include_remix = self._config.get('include_remix_artists', 0)
        df_expanded = self._expand_for_remix_artists(df_expanded) if include_remix else df_expanded
        
        aggregated = df_expanded.groupby(["artistName", "month"]).agg(
            plays=("msPlayed", "size"),
            time_played_mins=("msPlayed", self._sum_milliseconds_to_minutes),
        ).reset_index()
        sorted_aggregated = aggregated.sort_values(["month", "plays"], ascending=[True, False])
        return sorted_aggregated

    def plays_per_artist_year(self, df: pd.DataFrame) -> pd.DataFrame:
        """Aggregate plays and listening time per artist per year.
        
        Includes plays for featured artists by expanding the DataFrame if enabled in config.
        
        :param df: DataFrame with artistName, featuredArtist, year, and msPlayed columns
        :return: DataFrame sorted by year then play count descending
        """
        include_featured = self._config.get('include_featured_artists', 0)
        df_expanded = self._expand_for_featured_artists(df) if include_featured else df
        
        include_remix = self._config.get('include_remix_artists', 0)
        df_expanded = self._expand_for_remix_artists(df_expanded) if include_remix else df_expanded
        
        aggregated = df_expanded.groupby(["artistName", "year"]).agg(
            plays=("msPlayed", "size"),
            time_played_mins=("msPlayed", self._sum_milliseconds_to_minutes),
        ).reset_index()
        sorted_aggregated = aggregated.sort_values(["year", "plays"], ascending=[True, False])
        return sorted_aggregated

    def _sum_milliseconds_to_minutes(self, ms_series: pd.Series) -> float:
        """Convert sum of milliseconds to minutes.
        
        :param ms_series: Series of millisecond values
        :return: Total minutes rounded to OUTPUT_DECIMAL_PLACES
        """
        total_milliseconds = ms_series.sum()
        total_minutes = total_milliseconds / 60000
        return round(total_minutes, OUTPUT_DECIMAL_PLACES)
    
    def _expand_for_featured_artists(self, df: pd.DataFrame) -> pd.DataFrame:
        """Expand DataFrame to include rows for featured artists.
        
        For each row with a featuredArtist, creates additional rows where the
        featured artists are treated as the main artist. This allows plays to
        be counted for both main and featured artists without duplication.
        
        :param df: DataFrame with artistName and featuredArtist columns
        :return: Expanded DataFrame with additional rows for featured artists
        """
        from src.text_utils import split_featured_artists
        
        # Preserve original artist name before expansion
        df = df.copy()
        df['originalArtistName'] = df['artistName']
        
        # Get set of known artists (all main artists in the data)
        known_artists = set(df['artistName'].unique())
        
        # Rows to add for featured artists
        additional_rows = []
        
        for idx, row in df.iterrows():
            if row.get('featuredArtist') and row['featuredArtist']:
                # Split featured artists, using known_artists to avoid splitting bands
                featured_list = split_featured_artists(row['featuredArtist'], known_artists)
                
                # Create a row for each featured artist
                for featured in featured_list:
                    new_row = row.copy()
                    new_row['artistName'] = featured
                    # originalArtistName stays the same
                    additional_rows.append(new_row)
        
        # Combine original and additional rows
        if additional_rows:
            expanded_df = pd.concat([df, pd.DataFrame(additional_rows)], ignore_index=True)
        else:
            expanded_df = df
        
        return expanded_df
    
    def _expand_for_remix_artists(self, df: pd.DataFrame) -> pd.DataFrame:
        """Expand DataFrame to include rows for remix artists.
        
        For each row with a remixArtist, creates additional rows where the
        remix artists are treated as the main artist. This allows plays to
        be counted for both original and remix artists without duplication.
        
        :param df: DataFrame with artistName and remixArtist columns
        :return: Expanded DataFrame with additional rows for remix artists
        """
        # Preserve original artist name before expansion
        df = df.copy()
        if 'originalArtistName' not in df.columns:
            df['originalArtistName'] = df['artistName']
        
        # Rows to add for remix artists
        additional_rows = []
        
        for idx, row in df.iterrows():
            if row.get('remixArtist') and row['remixArtist']:
                # Create a row for the remix artist
                new_row = row.copy()
                new_row['artistName'] = row['remixArtist']
                # originalArtistName stays the same
                additional_rows.append(new_row)
        
        # Combine original and additional rows
        if additional_rows:
            expanded_df = pd.concat([df, pd.DataFrame(additional_rows)], ignore_index=True)
        else:
            expanded_df = df
        
        return expanded_df
    
    def _add_top_songs(self, artist_row: dict, artist_df: pd.DataFrame) -> None:
        """Add top 3 songs columns to artist summary row.
        
        :param artist_row: Dictionary to add columns to
        :param artist_df: DataFrame of all plays for this artist
        """
        # Determine which artist column to use (original or current)
        artist_col = "originalArtistName" if "originalArtistName" in artist_df.columns else "artistName"
        
        # Get top 3 songs by play count, using original artist name if available
        top_songs = (
            artist_df.groupby(["trackName", artist_col])
            .size()
            .reset_index(name="plays")
            .sort_values("plays", ascending=False)
            .head(3)
        )
        
        # Add columns for top 3 songs
        for i in range(3):
            if i < len(top_songs):
                song = top_songs.iloc[i]["trackName"]
                artist = top_songs.iloc[i][artist_col]
                plays = int(top_songs.iloc[i]["plays"])
                artist_row[f"top{i+1}_title"] = f"{song} - {artist}"
                artist_row[f"top{i+1}_plays"] = plays
            else:
                artist_row[f"top{i+1}_title"] = None
                artist_row[f"top{i+1}_plays"] = None

    def compute_all(self) -> 'Aggregator':
        """Compute all aggregations and store results as attributes.
        
        :return: Self for method chaining
        """
        self._play_summary = self.play_summary(self._all_plays)

        self._plays_per_song = self.plays_per_song(self._valid_plays)
        self._plays_per_day = self.plays_per_day(self._valid_plays)
        self._plays_per_month = self.plays_per_month(self._valid_plays)
        self._plays_per_year = self.plays_per_year(self._valid_plays)

        self._plays_per_artist = self.plays_per_artist(self._valid_plays)
        self._plays_per_artist_day = self.plays_per_artist_day(self._valid_plays)
        self._plays_per_artist_month = self.plays_per_artist_month(self._valid_plays)
        self._plays_per_artist_year = self.plays_per_artist_year(self._valid_plays)

        return self

    def compute_plays_per_song(self) -> pd.DataFrame:
        """Compute and return plays per song.
        
        :return: DataFrame with play counts per song
        """
        self._plays_per_song = self.plays_per_song(self._valid_plays)
        return self._plays_per_song

