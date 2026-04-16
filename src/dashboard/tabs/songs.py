"""Songs tab — all-time and per-year top 10 tables.

UI feedback round: year tables hidden behind clickable buttons. Only one
year visible at a time. "Hours" column added to year tables.
"""

import pandas as pd
from dash import html, callback_context
from dash.dependencies import Input, Output, State
from dash.exceptions import PreventUpdate

from src.dashboard.theme import GREEN, WHITE, TEXT_SECONDARY, CARD_BG, CARD_BORDER
from src.dashboard.components import (
    create_ranked_table,
    create_section_header,
    format_number,
    rank_top_songs,
)

_TOP_N = 10

_BTN_BASE_STYLE: dict = {
    "padding": "8px 16px",
    "border": f"1px solid {CARD_BORDER}",
    "borderRadius": "6px",
    "cursor": "pointer",
    "fontSize": "14px",
    "fontWeight": "600",
    "marginRight": "8px",
    "marginBottom": "8px",
    "backgroundColor": CARD_BG,
    "color": TEXT_SECONDARY,
}

_BTN_ACTIVE_STYLE: dict = {
    **_BTN_BASE_STYLE,
    "backgroundColor": GREEN,
    "color": WHITE,
    "border": f"1px solid {GREEN}",
}


class SongsTab:
    """Songs tab with all-time and per-year top-10 tables.

    Year tables are shown on button click, one at a time.

    :param data: Pipeline output dictionary
    """

    def __init__(self, data: dict) -> None:
        self._plays_per_song = data["plays_per_song"]
        self._plays_per_year = data["plays_per_year"]
        self._valid_plays = data["valid_plays"]
        self._years = [int(y) for y in sorted(self._plays_per_year["year"].unique())]

    def get_layout(self) -> html.Div:
        """Build the Songs tab layout.

        :return: Div containing all song tables
        """
        year_buttons = html.Div(
            [
                html.Button(
                    str(year),
                    id={"type": "songs-year-btn", "index": year},
                    n_clicks=0,
                    style=_BTN_BASE_STYLE,
                )
                for year in self._years
            ],
            style={
                "display": "flex",
                "flexWrap": "wrap",
                "marginBottom": "16px",
                "marginTop": "8px",
            },
        )

        year_panels = []
        for year in self._years:
            year_panels.append(
                html.Div(
                    self._build_year_table(year),
                    id={"type": "songs-year-panel", "index": year},
                    style={"display": "none"},
                )
            )

        return html.Div(
            [
                html.H2(
                    "Songs",
                    style={
                        "color": WHITE,
                        "marginBottom": "20px",
                        "fontWeight": "700",
                    },
                ),
                create_section_header("All-Time Top 10 Songs"),
                self._build_all_time_table(),
                create_section_header("Top 10 Songs by Year"),
                year_buttons,
                html.Div(year_panels, id="songs-year-container"),
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register year button toggle callback.

        :param app: Dash app instance
        """
        if not self._years:
            return

        @app.callback(
            [
                Output({"type": "songs-year-panel", "index": year}, "style")
                for year in self._years
            ]
            + [
                Output({"type": "songs-year-btn", "index": year}, "style")
                for year in self._years
            ],
            [
                Input({"type": "songs-year-btn", "index": year}, "n_clicks")
                for year in self._years
            ],
            prevent_initial_call=True,
        )
        def _toggle_year(*n_clicks_list: int):
            ctx = callback_context
            if not ctx.triggered:
                raise PreventUpdate

            import json

            prop_id_str = ctx.triggered[0]["prop_id"].rsplit(".", 1)[0]
            prop_dict = json.loads(prop_id_str)
            clicked_year = prop_dict["index"]

            panel_styles = []
            btn_styles = []
            for year in self._years:
                if year == clicked_year:
                    panel_styles.append({"display": "block"})
                    btn_styles.append(_BTN_ACTIVE_STYLE)
                else:
                    panel_styles.append({"display": "none"})
                    btn_styles.append(_BTN_BASE_STYLE)

            return panel_styles + btn_styles

    # ── Table builders ───────────────────────────────────────────────────

    def _build_all_time_table(self) -> html.Div:
        """Build the all-time top 10 songs table.

        Columns: Rank, Song, Artist, Plays, Most Played Year.

        :return: Styled table Div
        """
        top = rank_top_songs(self._plays_per_year, self._plays_per_song, n=_TOP_N)

        # Most played year per song
        year_df = self._plays_per_year.copy()
        top_keys = set(zip(top["artistName"], top["trackName"]))
        year_filtered = year_df[
            year_df.apply(
                lambda r: (r["artistName"], r["trackName"]) in top_keys, axis=1
            )
        ]
        best_year_df = year_filtered.sort_values(
            "plays", ascending=False
        ).drop_duplicates(["artistName", "trackName"])
        best_year = best_year_df.set_index(["artistName", "trackName"])["year"]
        best_year_plays = best_year_df.set_index(["artistName", "trackName"])["plays"]

        # Most played day per song (all-time)
        vp = self._valid_plays.copy()
        vp["date"] = pd.to_datetime(vp["date"])
        vp_filtered = vp[
            vp.apply(lambda r: (r["artistName"], r["trackName"]) in top_keys, axis=1)
        ]
        day_counts = (
            vp_filtered.groupby(["artistName", "trackName", "date"])
            .size()
            .reset_index(name="plays")
        )
        best_day_df = day_counts.sort_values("plays", ascending=False).drop_duplicates(
            ["artistName", "trackName"]
        )
        best_day = best_day_df.set_index(["artistName", "trackName"])["date"]
        best_day_plays = best_day_df.set_index(["artistName", "trackName"])["plays"]

        rows = []
        for rank, (_, row) in enumerate(top.iterrows(), 1):
            artist = row["artistName"]
            track = row["trackName"]
            plays = format_number(int(row["plays"]))
            day_val = best_day.get((artist, track))
            if day_val is not None and pd.notna(day_val):
                dp = int(best_day_plays.get((artist, track), 0))
                day_str = f"{day_val.strftime('%B %d, %Y')} — {dp} plays"
            else:
                day_str = "—"
            yr_val = best_year.get((artist, track))
            if yr_val is not None:
                yp = int(best_year_plays.get((artist, track), 0))
                yr_str = f"{int(yr_val)} — {format_number(yp)} plays"
            else:
                yr_str = "—"
            rows.append([str(rank), track, artist, plays, day_str, yr_str])

        return create_ranked_table(
            headers=[
                "#",
                "Song",
                "Artist",
                "Plays",
                "Most Played Day",
                "Most Played Year",
            ],
            rows_data=rows,
        )

    def _build_year_table(self, year: int) -> html.Div:
        """Build the top 10 songs table for a single year.

        Columns: Rank, Song, Artist, Plays, Hours, Most Played Day.

        :param year: The year to filter on
        :return: Styled table Div
        """
        year_songs = rank_top_songs(
            self._plays_per_year, self._plays_per_song, n=_TOP_N, year=year
        )

        # Compute hours from valid_plays for each top song this year
        vp = self._valid_plays[self._valid_plays["year"] == year].copy()
        vp["date"] = pd.to_datetime(vp["date"])

        top_keys = set(zip(year_songs["artistName"], year_songs["trackName"]))
        vp_filtered = vp[
            vp.apply(lambda r: (r["artistName"], r["trackName"]) in top_keys, axis=1)
        ]

        # Hours per song
        song_hours = (
            vp_filtered.groupby(["artistName", "trackName"])["msPlayed"]
            .sum()
            .reset_index()
        )
        song_hours["hours"] = song_hours["msPlayed"] / 60_000 / 60
        hours_map = song_hours.set_index(["artistName", "trackName"])["hours"]

        # Most played day per song this year
        day_counts = (
            vp_filtered.groupby(["artistName", "trackName", "date"])
            .size()
            .reset_index(name="plays")
        )
        best_day_df = day_counts.sort_values("plays", ascending=False).drop_duplicates(
            ["artistName", "trackName"]
        )
        best_day = best_day_df.set_index(["artistName", "trackName"])["date"]
        best_day_plays = best_day_df.set_index(["artistName", "trackName"])["plays"]

        rows = []
        for rank, (_, row) in enumerate(year_songs.iterrows(), 1):
            artist = row["artistName"]
            track = row["trackName"]
            plays = format_number(int(row["plays"]))
            hrs = hours_map.get((artist, track), 0.0)
            hours_str = f"{hrs:.1f}h"
            day_val = best_day.get((artist, track))
            if day_val is not None and pd.notna(day_val):
                dp = int(best_day_plays.get((artist, track), 0))
                day_str = f"{day_val.strftime('%B %d')} — {dp} plays"
            else:
                day_str = "—"
            rows.append([str(rank), track, artist, plays, hours_str, day_str])

        return create_ranked_table(
            headers=["#", "Song", "Artist", "Plays", "Hours", "Most Played Day"],
            rows_data=rows,
        )
