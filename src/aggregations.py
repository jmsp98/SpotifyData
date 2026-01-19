import pandas as pd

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

    def __init__(self, df: pd.DataFrame, df_filtered: pd.DataFrame) -> None:
        """Initialize aggregator with full and filtered datasets.
        
        :param df: Full DataFrame for summary statistics
        :param df_filtered: Filtered DataFrame for detailed aggregations
        """
        self._df = df
        self._df_filtered = df_filtered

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
                "total_time_minutes": round(total_minutes, 2),
                "total_time_hours": round(total_hours, 2),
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
        
        :param df: DataFrame with artistName and msPlayed columns
        :return: DataFrame with artistName, play_count, and time_played_mins columns
        """
        aggregated = df.groupby("artistName").agg(
            play_count=("msPlayed", "size"),
            time_played_mins=("msPlayed", self._sum_milliseconds_to_minutes),
        ).reset_index()
        sorted_aggregated = aggregated.sort_values("play_count", ascending=False)
        return sorted_aggregated

    def plays_per_artist_day(self, df: pd.DataFrame) -> pd.DataFrame:
        """Aggregate plays and listening time per artist per day.
        
        :param df: DataFrame with artistName, date, and msPlayed columns
        :return: DataFrame sorted by date then play count descending
        """
        aggregated = df.groupby(["artistName", "date"]).agg(
            plays=("msPlayed", "size"),
            time_played_mins=("msPlayed", self._sum_milliseconds_to_minutes),
        ).reset_index()
        sorted_aggregated = aggregated.sort_values(["date", "plays"], ascending=[True, False])
        return sorted_aggregated

    def plays_per_artist_month(self, df: pd.DataFrame) -> pd.DataFrame:
        """Aggregate plays and listening time per artist per month.
        
        :param df: DataFrame with artistName, month, and msPlayed columns
        :return: DataFrame sorted by month then play count descending
        """
        aggregated = df.groupby(["artistName", "month"]).agg(
            plays=("msPlayed", "size"),
            time_played_mins=("msPlayed", self._sum_milliseconds_to_minutes),
        ).reset_index()
        sorted_aggregated = aggregated.sort_values(["month", "plays"], ascending=[True, False])
        return sorted_aggregated

    def plays_per_artist_year(self, df: pd.DataFrame) -> pd.DataFrame:
        """Aggregate plays and listening time per artist per year.
        
        :param df: DataFrame with artistName, year, and msPlayed columns
        :return: DataFrame sorted by year then play count descending
        """
        aggregated = df.groupby(["artistName", "year"]).agg(
            plays=("msPlayed", "size"),
            time_played_mins=("msPlayed", self._sum_milliseconds_to_minutes),
        ).reset_index()
        sorted_aggregated = aggregated.sort_values(["year", "plays"], ascending=[True, False])
        return sorted_aggregated

    def _sum_milliseconds_to_minutes(self, ms_series: pd.Series) -> float:
        """Convert sum of milliseconds to minutes.
        
        :param ms_series: Series of millisecond values
        :return: Total minutes as float
        """
        total_milliseconds = ms_series.sum()
        total_minutes = total_milliseconds / 60000
        return total_minutes

    def compute_all(self) -> 'Aggregator':
        """Compute all aggregations and store results as attributes.
        
        :return: Self for method chaining
        """
        self._play_summary = self.play_summary(self._df)

        self._plays_per_song = self.plays_per_song(self._df_filtered)
        self._plays_per_day = self.plays_per_day(self._df_filtered)
        self._plays_per_month = self.plays_per_month(self._df_filtered)
        self._plays_per_year = self.plays_per_year(self._df_filtered)

        self._plays_per_artist = self.plays_per_artist(self._df_filtered)
        self._plays_per_artist_day = self.plays_per_artist_day(self._df_filtered)
        self._plays_per_artist_month = self.plays_per_artist_month(self._df_filtered)
        self._plays_per_artist_year = self.plays_per_artist_year(self._df_filtered)

        return self

    def compute_plays_per_song(self) -> pd.DataFrame:
        """Compute and return plays per song.
        
        :return: DataFrame with play counts per song
        """
        self._plays_per_song = self.plays_per_song(self._df_filtered)
        return self._plays_per_song

