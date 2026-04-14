# src/catalog.py
"""Music catalog entities representing artists and songs with listening statistics."""

from dataclasses import dataclass, field
from datetime import date
from typing import Optional
import numpy as np
import pandas as pd


@dataclass
class PeriodStats:
    """Statistics for a specific time period (month, year, or total)."""

    plays: int
    minutes: float
    rank: Optional[int] = None
    unique_songs: int = 0

    @property
    def hours(self) -> float:
        """Total listening hours for this period."""
        return self.minutes / 60

    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "plays": self.plays,
            "minutes": self.minutes,
            "rank": self.rank,
            "unique_songs": self.unique_songs,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "PeriodStats":
        """Deserialize from dictionary."""
        return cls(
            plays=data["plays"],
            minutes=data["minutes"],
            rank=data.get("rank"),
            unique_songs=data.get("unique_songs", 0),
        )


@dataclass
class Artist:
    """Listening statistics and metadata for a single artist."""

    name: str

    # Overall stats
    total_plays: int
    total_minutes: float

    # Role breakdown
    main_plays: int = 0
    featured_plays: int = 0
    remix_plays: int = 0

    # Temporal
    first_play: Optional[date] = None
    last_play: Optional[date] = None
    days_active: int = 0

    # Songs
    unique_songs: int = 0
    top_songs: list[tuple[str, str, int]] = field(
        default_factory=list
    )  # (track, artist_display, plays)

    # Rankings and temporal stats
    overall_rank: Optional[int] = None
    monthly_stats: dict[str, PeriodStats] = field(
        default_factory=dict
    )  # key: "2023-01"
    yearly_stats: dict[int, PeriodStats] = field(default_factory=dict)  # key: 2023

    @property
    def total_hours(self) -> float:
        """Total listening hours across all time."""
        return self.total_minutes / 60

    @property
    def main_percentage(self) -> float:
        """Percentage of plays where this artist was the main artist."""
        return (self.main_plays / self.total_plays * 100) if self.total_plays > 0 else 0

    @property
    def featured_percentage(self) -> float:
        """Percentage of plays where this artist was featured."""
        return (
            (self.featured_plays / self.total_plays * 100)
            if self.total_plays > 0
            else 0
        )

    @property
    def remix_percentage(self) -> float:
        """Percentage of plays where this artist was a remixer."""
        return (
            (self.remix_plays / self.total_plays * 100) if self.total_plays > 0 else 0
        )

    @property
    def listening_intensity(self) -> float:
        """Average plays per active day."""
        return self.total_plays / self.days_active if self.days_active > 0 else 0

    def get_top_songs(self, n: int = 3) -> list[tuple[str, str, int]]:
        """Get top N songs for this artist.

        :param n: Number of top songs to return
        :return: List of (track_name, artist_display, play_count) tuples
        """
        return self.top_songs[:n]

    def rank_in_period(
        self, year: Optional[int] = None, month: Optional[str] = None
    ) -> Optional[int]:
        """Get artist rank in a specific period.

        :param year: Year (e.g., 2023)
        :param month: Month string (e.g., "2023-01")
        :return: Rank in that period, or None if not available
        """
        if month:
            return self.monthly_stats.get(month, PeriodStats(0, 0)).rank
        elif year:
            return self.yearly_stats.get(year, PeriodStats(0, 0)).rank
        return self.overall_rank

    def to_dict(self) -> dict:
        """Serialize artist to dictionary."""
        return {
            "name": self.name,
            "total_plays": self.total_plays,
            "total_minutes": self.total_minutes,
            "main_plays": self.main_plays,
            "featured_plays": self.featured_plays,
            "remix_plays": self.remix_plays,
            "first_play": self.first_play.isoformat() if self.first_play else None,
            "last_play": self.last_play.isoformat() if self.last_play else None,
            "days_active": self.days_active,
            "unique_songs": self.unique_songs,
            "top_songs": self.top_songs,
            "overall_rank": self.overall_rank,
            "monthly_stats": {k: v.to_dict() for k, v in self.monthly_stats.items()},
            "yearly_stats": {k: v.to_dict() for k, v in self.yearly_stats.items()},
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Artist":
        """Deserialize artist from dictionary."""
        artist = cls(
            name=data["name"],
            total_plays=data["total_plays"],
            total_minutes=data["total_minutes"],
            main_plays=data.get("main_plays", 0),
            featured_plays=data.get("featured_plays", 0),
            remix_plays=data.get("remix_plays", 0),
            days_active=data.get("days_active", 0),
            unique_songs=data.get("unique_songs", 0),
            top_songs=[tuple(x) for x in data.get("top_songs", [])],
            overall_rank=data.get("overall_rank"),
            monthly_stats={
                k: PeriodStats.from_dict(v)
                for k, v in data.get("monthly_stats", {}).items()
            },
            yearly_stats={
                int(k): PeriodStats.from_dict(v)
                for k, v in data.get("yearly_stats", {}).items()
            },
        )

        if data.get("first_play"):
            artist.first_play = date.fromisoformat(data["first_play"])
        if data.get("last_play"):
            artist.last_play = date.fromisoformat(data["last_play"])

        return artist


class ArtistCatalog:
    """Container for all artists with query methods."""

    def __init__(self, artists: dict[str, Artist]):
        """Initialize catalog with artist dictionary.

        :param artists: Dictionary mapping artist name to Artist object
        """
        self._artists = artists

    def get(self, name: str) -> Optional[Artist]:
        """Get artist by name.

        :param name: Artist name
        :return: Artist object or None if not found
        """
        return self._artists.get(name)

    def all_artists(self) -> list[Artist]:
        """Get all artists.

        :return: List of all Artist objects
        """
        return list(self._artists.values())

    def top_artists(
        self, n: int = 10, year: Optional[int] = None, month: Optional[str] = None
    ) -> list[Artist]:
        """Get top N artists by play count.

        :param n: Number of artists to return
        :param year: Optional year to filter by
        :param month: Optional month to filter by (e.g., "2023-01")
        :return: List of top artists sorted by play count
        """
        artists = self.all_artists()

        # Filter and sort based on period
        if month:
            artists = [a for a in artists if month in a.monthly_stats]
            artists.sort(key=lambda a: a.monthly_stats[month].plays, reverse=True)
        elif year:
            artists = [a for a in artists if year in a.yearly_stats]
            artists.sort(key=lambda a: a.yearly_stats[year].plays, reverse=True)
        else:
            artists.sort(key=lambda a: a.total_plays, reverse=True)

        return artists[:n]

    def rank_progression(
        self, name: str, granularity: str = "year"
    ) -> list[tuple[str, Optional[int]]]:
        """Get rank progression over time for an artist.

        Includes all time periods from first to last play, even those with 0 plays.

        :param name: Artist name
        :param granularity: 'year' or 'month'
        :return: List of (period, rank) tuples sorted chronologically. Rank is None for periods with 0 plays.
        """
        artist = self.get(name)
        if not artist:
            return []

        if granularity == "year":
            # Get range of years from first to last play
            if not artist.first_play or not artist.last_play:
                return []

            start_year = artist.first_play.year
            end_year = artist.last_play.year

            progression = []
            for year in range(start_year, end_year + 1):
                stats = artist.yearly_stats.get(year)
                rank = stats.rank if stats else None
                progression.append((str(year), rank))
        else:  # month
            # Get all months from first to last play
            if not artist.first_play or not artist.last_play:
                return []

            progression = []
            current = date(artist.first_play.year, artist.first_play.month, 1)
            end = date(artist.last_play.year, artist.last_play.month, 1)

            while current <= end:
                month_key = f"{current.year}-{current.month:02d}"
                stats = artist.monthly_stats.get(month_key)
                rank = stats.rank if stats else None
                progression.append((month_key, rank))

                # Move to next month
                if current.month == 12:
                    current = date(current.year + 1, 1, 1)
                else:
                    current = date(current.year, current.month + 1, 1)

        return progression

    def __len__(self) -> int:
        """Get number of artists in catalog."""
        return len(self._artists)

    def save_json(self, path: str) -> None:
        """Save catalog to JSON file.

        :param path: Path to output JSON file
        """
        import json

        with open(path, "w") as f:
            json.dump({k: v.to_dict() for k, v in self._artists.items()}, f, indent=2)

    @classmethod
    def load_json(cls, path: str) -> "ArtistCatalog":
        """Load catalog from JSON file.

        :param path: Path to input JSON file
        :return: ArtistCatalog instance
        """
        import json

        with open(path, "r") as f:
            data = json.load(f)

        artists = {k: Artist.from_dict(v) for k, v in data.items()}
        return cls(artists)


class CatalogBuilder:
    """Builds artist catalogs from aggregated DataFrames."""

    @staticmethod
    def build_artist_catalog(
        plays_df: pd.DataFrame,
        monthly_df: pd.DataFrame,
        yearly_df: pd.DataFrame,
        all_plays_df: pd.DataFrame,
        songs_df: pd.DataFrame,
    ) -> ArtistCatalog:
        """Build complete artist catalog from aggregated data.

        :param plays_df: Overall plays per artist (from plays_per_artist)
        :param monthly_df: Monthly plays per artist
        :param yearly_df: Yearly plays per artist
        :param all_plays_df: Raw expanded plays dataframe for temporal calculations
        :param songs_df: DataFrame with all songs per artist
        :return: ArtistCatalog with all artists
        """
        artists = {}

        # Pre-sort songs once and build a dict of tuples per artist
        has_original = "originalArtistName" in songs_df.columns
        songs_sorted = songs_df.sort_values(
            ["artistName", "plays"], ascending=[True, False]
        )
        songs_grouped: dict[str, list[tuple[str, str, int]]] = {}
        for name_val, track_val, orig_val, plays_val in zip(
            songs_sorted["artistName"].values,
            songs_sorted["trackName"].values,
            (
                songs_sorted["originalArtistName"].values
                if has_original
                else songs_sorted["artistName"].values
            ),
            songs_sorted["plays"].values,
        ):
            display = orig_val if (has_original and pd.notna(orig_val)) else name_val
            songs_grouped.setdefault(name_val, []).append(
                (track_val, display, int(plays_val))
            )

        # Build artist objects from plays_df using array access
        names = plays_df["artistName"].values
        play_counts = plays_df["play_count"].values
        time_mins = plays_df["time_played_mins"].values
        main_plays = (
            plays_df["main_artist_plays"].values
            if "main_artist_plays" in plays_df.columns
            else play_counts
        )
        feat_plays = (
            plays_df["featured_artist_plays"].values
            if "featured_artist_plays" in plays_df.columns
            else np.zeros(len(plays_df), dtype=int)
        )
        remix_plays_arr = (
            plays_df["remix_artist_plays"].values
            if "remix_artist_plays" in plays_df.columns
            else np.zeros(len(plays_df), dtype=int)
        )

        for i in range(len(names)):
            name = names[i]
            artist = Artist(
                name=name,
                total_plays=int(play_counts[i]),
                total_minutes=float(time_mins[i]),
                main_plays=int(main_plays[i]),
                featured_plays=int(feat_plays[i]),
                remix_plays=int(remix_plays_arr[i]),
                top_songs=songs_grouped.get(name, []),
            )
            artists[name] = artist

        # Add temporal data from all_plays_df
        CatalogBuilder._add_temporal_stats(artists, all_plays_df)

        # Add monthly stats
        CatalogBuilder._add_period_stats(artists, monthly_df, "month")

        # Add yearly stats
        CatalogBuilder._add_period_stats(artists, yearly_df, "year")

        # Fill in missing periods with 0 plays
        CatalogBuilder._fill_missing_periods(artists)

        # Compute rankings
        CatalogBuilder._compute_rankings(artists)

        return ArtistCatalog(artists)

    @staticmethod
    def _add_temporal_stats(
        artists: dict[str, Artist], all_plays_df: pd.DataFrame
    ) -> None:
        """Add first/last play dates and days active.

        Uses vectorized groupby and array iteration for speed.

        :param artists: Dictionary of Artist objects to update
        :param all_plays_df: Raw plays dataframe with timestamp column
        """
        if "date" not in all_plays_df.columns:
            return

        temporal = all_plays_df.groupby("artistName").agg(
            first_play=("date", "min"),
            last_play=("date", "max"),
            days_active=("date", "nunique"),
            unique_songs=("trackName", "nunique"),
        )

        names = temporal.index.values
        first_plays = temporal["first_play"].values
        last_plays = temporal["last_play"].values
        days_active = temporal["days_active"].values
        unique_songs = temporal["unique_songs"].values

        for i in range(len(names)):
            name = names[i]
            if name in artists:
                artists[name].first_play = first_plays[i]
                artists[name].last_play = last_plays[i]
                artists[name].days_active = int(days_active[i])
                artists[name].unique_songs = int(unique_songs[i])

    @staticmethod
    def _add_period_stats(
        artists: dict[str, Artist], period_df: pd.DataFrame, period_type: str
    ) -> None:
        """Add monthly or yearly statistics.

        Uses vectorized iteration over pre-grouped data for speed.

        :param artists: Dictionary of Artist objects to update
        :param period_df: DataFrame with period stats
        :param period_type: 'month' or 'year'
        """
        period_col = period_type
        if period_col not in period_df.columns:
            return

        # Filter to known artists once
        known_mask = period_df["artistName"].isin(artists)
        relevant = period_df[known_mask]

        names = relevant["artistName"].values
        periods = relevant[period_col].values
        plays = relevant["plays"].values
        mins = relevant["time_played_mins"].values
        unique_songs_arr = (
            relevant["unique_songs"].values
            if "unique_songs" in relevant.columns
            else np.zeros(len(relevant), dtype=int)
        )

        if period_type == "month":
            for i in range(len(names)):
                artists[names[i]].monthly_stats[str(periods[i])] = PeriodStats(
                    plays=int(plays[i]),
                    minutes=float(mins[i]),
                    unique_songs=int(unique_songs_arr[i]),
                )
        else:
            for i in range(len(names)):
                artists[names[i]].yearly_stats[int(periods[i])] = PeriodStats(
                    plays=int(plays[i]),
                    minutes=float(mins[i]),
                    unique_songs=int(unique_songs_arr[i]),
                )

    @staticmethod
    def _fill_missing_periods(artists: dict[str, Artist]) -> None:
        """Fill in missing months/years with zero-play PeriodStats.

        For each artist, adds PeriodStats with 0 plays for any month/year between
        their first and last play that doesn't already have data.

        :param artists: Dictionary of Artist objects to update
        """
        for artist in artists.values():
            if not artist.first_play or not artist.last_play:
                continue

            # Fill missing years
            start_year = artist.first_play.year
            end_year = artist.last_play.year
            for year in range(start_year, end_year + 1):
                if year not in artist.yearly_stats:
                    artist.yearly_stats[year] = PeriodStats(plays=0, minutes=0.0)

            # Fill missing months
            current = date(artist.first_play.year, artist.first_play.month, 1)
            end = date(artist.last_play.year, artist.last_play.month, 1)

            while current <= end:
                month_key = f"{current.year}-{current.month:02d}"
                if month_key not in artist.monthly_stats:
                    artist.monthly_stats[month_key] = PeriodStats(plays=0, minutes=0.0)

                # Move to next month
                if current.month == 12:
                    current = date(current.year + 1, 1, 1)
                else:
                    current = date(current.year, current.month + 1, 1)

    @staticmethod
    def _compute_rankings(artists: dict[str, Artist]) -> None:
        """Compute overall and period-specific rankings.

        :param artists: Dictionary of Artist objects to update
        """
        # Overall ranking
        sorted_artists = sorted(
            artists.values(), key=lambda a: a.total_plays, reverse=True
        )
        for rank, artist in enumerate(sorted_artists, 1):
            artist.overall_rank = rank

        # Monthly rankings
        all_months = set()
        for artist in artists.values():
            all_months.update(artist.monthly_stats.keys())

        for month in all_months:
            month_artists = [
                (name, a.monthly_stats[month].plays)
                for name, a in artists.items()
                if month in a.monthly_stats
            ]
            month_artists.sort(key=lambda x: x[1], reverse=True)
            for rank, (name, _) in enumerate(month_artists, 1):
                artists[name].monthly_stats[month].rank = rank

        # Yearly rankings
        all_years = set()
        for artist in artists.values():
            all_years.update(artist.yearly_stats.keys())

        for year in all_years:
            year_artists = [
                (name, a.yearly_stats[year].plays)
                for name, a in artists.items()
                if year in a.yearly_stats
            ]
            year_artists.sort(key=lambda x: x[1], reverse=True)
            for rank, (name, _) in enumerate(year_artists, 1):
                artists[name].yearly_stats[year].rank = rank
