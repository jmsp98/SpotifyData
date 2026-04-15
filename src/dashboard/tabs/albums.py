"""Albums tab — all-time and per-year top 10 tables.

Phase 4: simplified table-only layout.  Albums must have 5+ unique tracks
listened to in order to qualify.
"""

import pandas as pd
from dash import html

from src.dashboard.theme import WHITE, TEXT_SECONDARY
from src.dashboard.components import (
    create_ranked_table,
    create_section_header,
    format_number,
)

_TOP_N = 10
_MIN_ALBUM_TRACKS = 5


class AlbumsTab:
    """Albums tab with all-time and per-year top-10 tables.

    Only albums with at least ``_MIN_ALBUM_TRACKS`` unique tracks listened
    to are included.

    :param data: Pipeline output dictionary
    """

    def __init__(self, data: dict) -> None:
        self._albums_df = self._filter_albums(
            data.get("plays_per_album", pd.DataFrame())
        )
        self._albums_year = data.get("plays_per_album_year", pd.DataFrame())
        self._valid_plays = data["valid_plays"]

        # Pre-compute set of qualifying album keys for year tables
        self._qualified_keys: set[tuple[str, str]] = set()
        if not self._albums_df.empty:
            self._qualified_keys = set(
                zip(self._albums_df["albumName"], self._albums_df["artistName"])
            )

    @staticmethod
    def _filter_albums(albums: pd.DataFrame) -> pd.DataFrame:
        """Filter to albums with enough unique tracks.

        :param albums: Raw plays_per_album DataFrame
        :return: Filtered DataFrame
        """
        if albums.empty:
            return albums
        return albums[albums["unique_tracks"] >= _MIN_ALBUM_TRACKS]

    def get_layout(self) -> html.Div:
        """Build the Albums tab layout.

        :return: Div containing all album tables
        """
        if self._albums_df.empty:
            return html.Div(
                html.P(
                    "No album data available.",
                    style={"color": TEXT_SECONDARY, "fontSize": "16px"},
                ),
            )

        children: list = [
            html.H2(
                "Albums",
                style={"color": WHITE, "marginBottom": "20px", "fontWeight": "700"},
            ),
            create_section_header("All-Time Top 10 Albums"),
            self._build_all_time_table(),
        ]

        if not self._albums_year.empty:
            years = sorted(self._albums_year["year"].unique())
            for year in years:
                children.append(create_section_header(f"Top 10 Albums — {year}"))
                children.append(self._build_year_table(year))

        return html.Div(children)

    def register_callbacks(self, app) -> None:
        """No callbacks needed for static tables.

        :param app: Dash app instance
        """

    # ── Table builders ───────────────────────────────────────────────────

    def _build_all_time_table(self) -> html.Div:
        """Build the all-time top 10 albums table.

        Columns: Rank, Album, Artist, Plays, Hours, Tracks, Most Played Year.

        :return: Styled table Div
        """
        top = self._albums_df.nlargest(_TOP_N, "play_count")

        # Most played year per album
        top_keys = set(zip(top["albumName"], top["artistName"]))
        year_filtered = self._albums_year[
            self._albums_year.apply(
                lambda r: (r["albumName"], r["artistName"]) in top_keys,
                axis=1,
            )
        ]
        best_year = (
            year_filtered.sort_values("plays", ascending=False)
            .drop_duplicates(["albumName", "artistName"])
            .set_index(["albumName", "artistName"])["year"]
        )

        rows = []
        for rank, (_, row) in enumerate(top.iterrows(), 1):
            album = row["albumName"]
            artist = row["artistName"]
            plays = format_number(int(row["play_count"]))
            hours = f"{row['time_played_mins'] / 60:.1f}h"
            tracks = str(int(row.get("unique_tracks", 0)))
            yr = str(best_year.get((album, artist), "—"))
            rows.append([str(rank), album, artist, plays, hours, tracks, yr])

        return create_ranked_table(
            headers=[
                "#",
                "Album",
                "Artist",
                "Plays",
                "Hours",
                "Tracks",
                "Most Played Year",
            ],
            rows_data=rows,
        )

    def _build_year_table(self, year: int) -> html.Div:
        """Build the top 10 albums table for a single year.

        Only albums in ``_qualified_keys`` (5+ tracks all-time) are shown.
        Columns: Rank, Album, Artist, Plays, Hours, Most Played Day.

        :param year: The year to filter on
        :return: Styled table Div
        """
        year_albums = self._albums_year[self._albums_year["year"] == year].copy()

        # Apply the 5+ tracks filter
        year_albums = year_albums[
            year_albums.apply(
                lambda r: (r["albumName"], r["artistName"]) in self._qualified_keys,
                axis=1,
            )
        ]

        if year_albums.empty:
            return html.Div(
                html.P(
                    "No qualifying albums this year.",
                    style={"color": TEXT_SECONDARY, "fontSize": "14px"},
                ),
                style={"marginBottom": "16px"},
            )

        top = year_albums.nlargest(_TOP_N, "plays")

        # Most played day per album this year
        vp = self._valid_plays[self._valid_plays["year"] == year].copy()
        vp["date"] = pd.to_datetime(vp["date"])

        top_keys = set(zip(top["albumName"], top["artistName"]))
        vp_filtered = vp[
            vp.apply(
                lambda r: (r.get("albumName", ""), r["artistName"]) in top_keys,
                axis=1,
            )
        ]
        day_counts = (
            vp_filtered.groupby(["albumName", "artistName", "date"])
            .size()
            .reset_index(name="plays")
        )
        best_day = (
            day_counts.sort_values("plays", ascending=False)
            .drop_duplicates(["albumName", "artistName"])
            .set_index(["albumName", "artistName"])["date"]
        )

        rows = []
        for rank, (_, row) in enumerate(top.iterrows(), 1):
            album = row["albumName"]
            artist = row["artistName"]
            plays = format_number(int(row["plays"]))
            hours = f"{row['time_played_mins'] / 60:.1f}h"
            day_val = best_day.get((album, artist))
            day_str = day_val.strftime("%b %d") if pd.notna(day_val) else "—"
            rows.append([str(rank), album, artist, plays, hours, day_str])

        return create_ranked_table(
            headers=[
                "#",
                "Album",
                "Artist",
                "Plays",
                "Hours",
                "Most Played Day",
            ],
            rows_data=rows,
        )
