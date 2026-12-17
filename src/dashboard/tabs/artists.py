"""Artists tab — all-time and per-year top 10 tables.

UI feedback round: year tables hidden behind clickable buttons. Only one
year visible at a time. Selected button = cyan bg + white text. "Most
played song" column added to year tables.
"""

import pandas as pd
from dash import html

from src.dashboard.theme import WHITE
from src.dashboard.year_controls import create_year_buttons, register_year_controls
from src.dashboard.components import (
    create_ranked_table,
    create_section_header,
    format_number,
    rank_top_artists,
)

_TOP_N = 10


class ArtistsTab:
    """Artists tab with all-time and per-year top-10 tables.

    Year tables are shown on button click, one at a time.

    :param data: Pipeline output dictionary
    """

    def __init__(self, data: dict) -> None:
        self._expanded = data["expanded_valid_plays"]
        self._expanded_records = data["expanded_records"]
        self._artist_year = data["plays_per_artist_year"]
        self._artist_day = data["plays_per_artist_day"]
        self._years = [int(y) for y in sorted(self._expanded["year"].unique())]

    def get_layout(self) -> html.Div:
        """Build the Artists tab layout.

        :return: Div containing all artist tables
        """
        year_buttons = create_year_buttons(self._years, "artists")

        # Pre-build year tables (hidden by default)
        year_panels = []
        for year in self._years:
            year_panels.append(
                html.Div(
                    self._build_year_table(year),
                    id={"type": "artists-year-panel", "index": year},
                    style={"display": "none"},
                )
            )

        return html.Div(
            [
                html.H2(
                    "Artists",
                    style={
                        "color": WHITE,
                        "marginBottom": "20px",
                        "fontWeight": "700",
                    },
                ),
                create_section_header("All-Time Top 10 Artists"),
                self._build_all_time_table(),
                create_section_header("Top 10 Artists by Year"),
                year_buttons,
                html.Div(year_panels, id="artists-year-container"),
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register year button toggle callback.

        :param app: Dash app instance
        """
        register_year_controls(app, self._years, "artists")

    # ── Table builders ───────────────────────────────────────────────────

    def _build_all_time_table(self) -> html.Div:
        """Build the all-time top 10 artists table.

        Columns: Rank, Artist, Plays, Hours, Most Played Song, Most Played Year.

        :return: Styled table Div
        """
        agg = rank_top_artists(self._expanded, n=_TOP_N)
        times = self._expanded_records.groupby("artistName")["msPlayed"].sum()
        agg["mins"] = agg["artistName"].map(times)

        top_names = agg["artistName"].tolist()

        # Most played year per artist
        year_df = self._artist_year[self._artist_year["artistName"].isin(top_names)]
        best_year = (
            year_df.sort_values("plays", ascending=False)
            .drop_duplicates("artistName")
            .set_index("artistName")["year"]
        )

        # Most played song per artist (all-time) — with play count and main artist
        artist_songs = self._expanded[self._expanded["artistName"].isin(top_names)]
        song_counts = (
            artist_songs.groupby(["artistName", "trackName"])
            .size()
            .reset_index(name="song_plays")
        )
        best_song_df = song_counts.sort_values(
            "song_plays", ascending=False
        ).drop_duplicates("artistName")
        best_song = best_song_df.set_index("artistName")["trackName"]
        best_song_plays = best_song_df.set_index("artistName")["song_plays"]

        # For each best song, find if artist is featured/remix and get main artist
        best_song_main_artist: dict[str, str] = {}
        for _, brow in best_song_df.iterrows():
            aname = brow["artistName"]
            tname = brow["trackName"]
            matches = artist_songs[
                (artist_songs["artistName"] == aname)
                & (artist_songs["trackName"] == tname)
            ]
            if not matches.empty:
                first = matches.iloc[0]
                role = first.get("artist_role", "main")
                orig = first.get("originalArtistName", "")
                if role != "main" and orig and orig != aname:
                    best_song_main_artist[aname] = orig

        rows = []
        for rank, (_, row) in enumerate(agg.iterrows(), 1):
            name = row["artistName"]
            plays = format_number(int(row["plays"]))
            hours = f"{row['mins'] / 60_000 / 60:.1f}h"
            song_name = str(best_song.get(name, "—"))
            song_pl = int(best_song_plays.get(name, 0))
            if song_name != "—":
                main_art = best_song_main_artist.get(name)
                if main_art:
                    song_name = f"{song_name} — {main_art}"
            yr_val = best_year.get(name)
            yr_str = str(int(yr_val)) if yr_val is not None else "—"
            rows.append([str(rank), name, plays, hours, song_name, yr_str])

        return create_ranked_table(
            headers=[
                "#",
                "Artist",
                "Plays",
                "Hours",
                "Most Played Song",
                "Most Played Year",
            ],
            rows_data=rows,
        )

    def _build_year_table(self, year: int) -> html.Div:
        """Build the top 10 artists table for a single year.

        Columns: Rank, Artist, Plays, Hours, Most Played Song, Most Played Day.

        :param year: The year to filter on
        :return: Styled table Div
        """
        year_plays = self._expanded[self._expanded["year"] == year]
        agg = rank_top_artists(self._expanded, n=_TOP_N, year=year)
        records = self._expanded_records[self._expanded_records["year"] == year]
        times = records.groupby("artistName")["msPlayed"].sum()
        agg["mins"] = agg["artistName"].map(times)

        top_names = agg["artistName"].tolist()

        # Most played song per artist for this year — with play count and main artist
        artist_year_plays = year_plays[year_plays["artistName"].isin(top_names)]
        song_counts = (
            artist_year_plays.groupby(["artistName", "trackName"])
            .size()
            .reset_index(name="song_plays")
        )
        best_song_df = song_counts.sort_values(
            "song_plays", ascending=False
        ).drop_duplicates("artistName")
        best_song = best_song_df.set_index("artistName")["trackName"]
        best_song_plays = best_song_df.set_index("artistName")["song_plays"]

        # For each best song, find if artist is featured/remix and get main artist
        best_song_main_artist: dict[str, str] = {}
        for _, brow in best_song_df.iterrows():
            aname = brow["artistName"]
            tname = brow["trackName"]
            matches = artist_year_plays[
                (artist_year_plays["artistName"] == aname)
                & (artist_year_plays["trackName"] == tname)
            ]
            if not matches.empty:
                first = matches.iloc[0]
                role = first.get("artist_role", "main")
                orig = first.get("originalArtistName", "")
                if role != "main" and orig and orig != aname:
                    best_song_main_artist[aname] = orig

        # Most played day per artist for this year
        day_df = self._artist_day[
            (self._artist_day["artistName"].isin(top_names))
        ].copy()
        day_df["date"] = pd.to_datetime(day_df["date"])
        day_df = day_df[day_df["date"].dt.year == year]
        best_day = (
            day_df.sort_values("plays", ascending=False)
            .drop_duplicates("artistName")
            .set_index("artistName")["date"]
        )

        rows = []
        for rank, (_, row) in enumerate(agg.iterrows(), 1):
            name = row["artistName"]
            plays = format_number(int(row["plays"]))
            hours = f"{row['mins'] / 60_000 / 60:.1f}h"
            song_name = str(best_song.get(name, "—"))
            song_pl = int(best_song_plays.get(name, 0))
            if song_name != "—":
                main_art = best_song_main_artist.get(name)
                if main_art:
                    song_name = f"{song_name} — {main_art}"
            day_val = best_day.get(name)
            day_str = day_val.strftime("%B %d") if pd.notna(day_val) else "—"
            rows.append([str(rank), name, plays, hours, song_name, day_str])

        return create_ranked_table(
            headers=[
                "#",
                "Artist",
                "Plays",
                "Hours",
                "Most Played Song",
                "Most Played Day",
            ],
            rows_data=rows,
        )
