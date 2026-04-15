"""Songs tab — all-time and per-year top 10 tables.

Phase 4: simplified table-only layout.
"""

import pandas as pd
from dash import html

from src.dashboard.theme import WHITE
from src.dashboard.components import (
    create_ranked_table,
    create_section_header,
    format_number,
)

_TOP_N = 10


class SongsTab:
    """Songs tab with all-time and per-year top-10 tables.

    :param data: Pipeline output dictionary
    """

    def __init__(self, data: dict) -> None:
        self._plays_per_song = data["plays_per_song"]
        self._plays_per_year = data["plays_per_year"]
        self._valid_plays = data["valid_plays"]

    def get_layout(self) -> html.Div:
        """Build the Songs tab layout.

        :return: Div containing all song tables
        """
        children: list = [
            html.H2(
                "Songs",
                style={"color": WHITE, "marginBottom": "20px", "fontWeight": "700"},
            ),
            create_section_header("All-Time Top 10 Songs"),
            self._build_all_time_table(),
        ]

        years = sorted(self._plays_per_year["year"].unique())
        for year in years:
            children.append(create_section_header(f"Top 10 Songs — {year}"))
            children.append(self._build_year_table(year))

        return html.Div(children)

    def register_callbacks(self, app) -> None:
        """No callbacks needed for static tables.

        :param app: Dash app instance
        """

    # ── Table builders ───────────────────────────────────────────────────

    def _build_all_time_table(self) -> html.Div:
        """Build the all-time top 10 songs table.

        Columns: Rank, Song, Artist, Plays, Most Played Year.

        :return: Styled table Div
        """
        top = self._plays_per_song.nlargest(_TOP_N, "play_count")

        # Most played year per song
        year_df = self._plays_per_year.copy()
        top_keys = set(zip(top["artistName"], top["trackName"]))
        year_filtered = year_df[
            year_df.apply(
                lambda r: (r["artistName"], r["trackName"]) in top_keys, axis=1
            )
        ]
        best_year = (
            year_filtered.sort_values("plays", ascending=False)
            .drop_duplicates(["artistName", "trackName"])
            .set_index(["artistName", "trackName"])["year"]
        )

        rows = []
        for rank, (_, row) in enumerate(top.iterrows(), 1):
            artist = row["artistName"]
            track = row["trackName"]
            plays = format_number(int(row["play_count"]))
            yr = str(best_year.get((artist, track), "—"))
            rows.append([str(rank), track, artist, plays, yr])

        return create_ranked_table(
            headers=["#", "Song", "Artist", "Plays", "Most Played Year"],
            rows_data=rows,
        )

    def _build_year_table(self, year: int) -> html.Div:
        """Build the top 10 songs table for a single year.

        Columns: Rank, Song, Artist, Plays, Most Played Day.

        :param year: The year to filter on
        :return: Styled table Div
        """
        year_songs = self._plays_per_year[
            self._plays_per_year["year"] == year
        ].nlargest(_TOP_N, "plays")

        # Most played day per song this year
        vp = self._valid_plays[self._valid_plays["year"] == year].copy()
        vp["date"] = pd.to_datetime(vp["date"])

        top_keys = set(zip(year_songs["artistName"], year_songs["trackName"]))
        vp_filtered = vp[
            vp.apply(lambda r: (r["artistName"], r["trackName"]) in top_keys, axis=1)
        ]
        day_counts = (
            vp_filtered.groupby(["artistName", "trackName", "date"])
            .size()
            .reset_index(name="plays")
        )
        best_day = (
            day_counts.sort_values("plays", ascending=False)
            .drop_duplicates(["artistName", "trackName"])
            .set_index(["artistName", "trackName"])["date"]
        )

        rows = []
        for rank, (_, row) in enumerate(year_songs.iterrows(), 1):
            artist = row["artistName"]
            track = row["trackName"]
            plays = format_number(int(row["plays"]))
            day_val = best_day.get((artist, track))
            day_str = day_val.strftime("%b %d") if pd.notna(day_val) else "—"
            rows.append([str(rank), track, artist, plays, day_str])

        return create_ranked_table(
            headers=["#", "Song", "Artist", "Plays", "Most Played Day"],
            rows_data=rows,
        )
