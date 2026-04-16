"""Albums tab — all-time and per-year top 10 tables.

UI feedback round: year tables hidden behind clickable buttons. Only one
year visible at a time. "Tracks" column added to year tables. Albums must
have 5+ unique tracks globally. Single canonical artist from plays_per_album.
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
    rank_top_albums,
)

_TOP_N = 10
_MIN_ALBUM_TRACKS = 5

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


class AlbumsTab:
    """Albums tab with all-time and per-year top-10 tables.

    Only albums with at least ``_MIN_ALBUM_TRACKS`` unique tracks listened
    to are included. Year tables shown on button click, one at a time.

    :param data: Pipeline output dictionary
    """

    def __init__(self, data: dict) -> None:
        self._albums_df = self._filter_albums(
            data.get("plays_per_album", pd.DataFrame())
        )
        self._albums_year = data.get("plays_per_album_year", pd.DataFrame())
        self._valid_plays = data["valid_plays"]

        # Pre-compute set of qualifying album keys (albumName, artistName) with 5+ tracks
        self._qualified_albums: set[tuple[str, str]] = set()
        if not self._albums_df.empty:
            self._qualified_albums = set(
                zip(self._albums_df["albumName"], self._albums_df["artistName"])
            )

        # Canonical artist lookup from plays_per_album
        self._album_artist: dict[tuple[str, str], str] = {}
        if not self._albums_df.empty:
            for _, row in self._albums_df.iterrows():
                self._album_artist[(row["albumName"], row["artistName"])] = row[
                    "artistName"
                ]

        # Tracks count lookup
        self._album_tracks: dict[tuple[str, str], int] = {}
        if not self._albums_df.empty:
            for _, row in self._albums_df.iterrows():
                self._album_tracks[(row["albumName"], row["artistName"])] = int(
                    row.get("unique_tracks", 0)
                )

        self._years: list[int] = []
        if not self._albums_year.empty:
            self._years = [int(y) for y in sorted(self._albums_year["year"].unique())]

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

        year_buttons = html.Div(
            [
                html.Button(
                    str(year),
                    id={"type": "albums-year-btn", "index": year},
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
                    id={"type": "albums-year-panel", "index": year},
                    style={"display": "none"},
                )
            )

        return html.Div(
            [
                html.H2(
                    "Albums",
                    style={
                        "color": WHITE,
                        "marginBottom": "20px",
                        "fontWeight": "700",
                    },
                ),
                create_section_header("All-Time Top 10 Albums"),
                self._build_all_time_table(),
                create_section_header("Top 10 Albums by Year"),
                year_buttons,
                html.Div(year_panels, id="albums-year-container"),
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
                Output({"type": "albums-year-panel", "index": year}, "style")
                for year in self._years
            ]
            + [
                Output({"type": "albums-year-btn", "index": year}, "style")
                for year in self._years
            ],
            [
                Input({"type": "albums-year-btn", "index": year}, "n_clicks")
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
        """Build the all-time top 10 albums table.

        Columns: Rank, Album, Artist, Plays, Hours, Tracks, Most Played Song, Most Played Year.

        :return: Styled table Div
        """
        top = rank_top_albums(
            self._albums_year,
            self._albums_df,
            self._valid_plays,
            n=_TOP_N,
            min_tracks=_MIN_ALBUM_TRACKS,
        )

        # Most played year per album (by albumName + artistName)
        top_keys = set(zip(top["albumName"], top["artistName"]))
        year_filtered = self._albums_year[
            self._albums_year.apply(
                lambda r: (r["albumName"], r["artistName"]) in top_keys, axis=1
            )
        ]
        best_year_df = year_filtered.sort_values(
            "plays", ascending=False
        ).drop_duplicates(["albumName", "artistName"])
        best_year = best_year_df.set_index(["albumName", "artistName"])["year"]
        best_year_plays = best_year_df.set_index(["albumName", "artistName"])["plays"]

        # Most played song per album (all-time)
        vp_filtered = self._valid_plays[
            self._valid_plays.apply(
                lambda r: (r["albumName"], r["artistName"]) in top_keys, axis=1
            )
        ]
        song_counts = (
            vp_filtered.groupby(["albumName", "artistName", "trackName"])
            .size()
            .reset_index(name="plays")
        )
        best_song_df = song_counts.sort_values(
            "plays", ascending=False
        ).drop_duplicates(["albumName", "artistName"])
        best_song = best_song_df.set_index(["albumName", "artistName"])["trackName"]
        best_song_plays = best_song_df.set_index(["albumName", "artistName"])["plays"]

        rows = []
        for rank, (_, row) in enumerate(top.iterrows(), 1):
            album = row["albumName"]
            artist = row["artistName"]
            plays = format_number(int(row["play_count"]))
            hours = f"{row['time_played_mins'] / 60:.1f}h"
            tracks = str(int(row.get("unique_tracks", 0)))
            song_name = str(best_song.get((album, artist), "—"))
            if song_name != "—":
                sp = int(best_song_plays.get((album, artist), 0))
                song_name = f"{song_name} — {sp} plays"
            yr_val = best_year.get((album, artist))
            if yr_val is not None:
                yp = int(best_year_plays.get((album, artist), 0))
                yr_str = f"{int(yr_val)} — {format_number(yp)} plays"
            else:
                yr_str = "—"
            rows.append(
                [str(rank), album, artist, plays, hours, tracks, song_name, yr_str]
            )

        return create_ranked_table(
            headers=[
                "#",
                "Album",
                "Artist",
                "Plays",
                "Hours",
                "Tracks",
                "Most Played Song",
                "Most Played Year",
            ],
            rows_data=rows,
        )

    def _build_year_table(self, year: int) -> html.Div:
        """Build the top 10 albums table for a single year.

        Only albums with 5+ tracks (per-year) are shown.
        Columns: Rank, Album, Artist, Plays, Hours, Tracks, Most Played Day.

        :param year: The year to filter on
        :return: Styled table Div
        """
        top = rank_top_albums(
            self._albums_year,
            self._albums_df,
            self._valid_plays,
            n=_TOP_N,
            year=year,
            min_tracks=_MIN_ALBUM_TRACKS,
        )

        if top.empty:
            return html.Div(
                html.P(
                    "No qualifying albums this year.",
                    style={"color": TEXT_SECONDARY, "fontSize": "14px"},
                ),
                style={"marginBottom": "16px"},
            )

        # Most played day per album this year (by albumName + artistName)
        vp = self._valid_plays[self._valid_plays["year"] == year].copy()
        vp["date"] = pd.to_datetime(vp["date"])

        top_keys = set(zip(top["albumName"], top["artistName"]))
        vp_filtered = vp[
            vp.apply(lambda r: (r["albumName"], r["artistName"]) in top_keys, axis=1)
        ]
        day_counts = (
            vp_filtered.groupby(["albumName", "artistName", "date"])
            .size()
            .reset_index(name="plays")
        )
        best_day_df = day_counts.sort_values("plays", ascending=False).drop_duplicates(
            ["albumName", "artistName"]
        )
        best_day = best_day_df.set_index(["albumName", "artistName"])["date"]
        best_day_plays = best_day_df.set_index(["albumName", "artistName"])["plays"]

        # Most played song per album this year
        song_counts = (
            vp_filtered.groupby(["albumName", "artistName", "trackName"])
            .size()
            .reset_index(name="plays")
        )
        best_song_df = song_counts.sort_values(
            "plays", ascending=False
        ).drop_duplicates(["albumName", "artistName"])
        best_song = best_song_df.set_index(["albumName", "artistName"])["trackName"]
        best_song_plays = best_song_df.set_index(["albumName", "artistName"])["plays"]

        rows = []
        for rank, (_, row) in enumerate(top.iterrows(), 1):
            album = row["albumName"]
            artist = self._album_artist.get(
                (album, row.get("artistName", "")),
                row.get("artistName", "—"),
            )
            plays = format_number(int(row["plays"]))
            hours = f"{row['time_played_mins'] / 60:.1f}h"
            tracks = str(self._album_tracks.get((album, artist), 0))
            song_name = str(best_song.get((album, artist), "—"))
            if song_name != "—":
                sp = int(best_song_plays.get((album, artist), 0))
                song_name = f"{song_name} — {sp} plays"
            day_val = best_day.get((album, artist))
            if day_val is None:
                day_val = best_day.get((album, row.get("artistName", "")))
            if day_val is not None and pd.notna(day_val):
                dp = int(best_day_plays.get((album, artist), 0))
                day_str = f"{day_val.strftime('%B %d')} — {dp} plays"
            else:
                day_str = "—"
            rows.append(
                [str(rank), album, artist, plays, hours, tracks, song_name, day_str]
            )

        # Most played song per album this year
        song_counts = (
            vp_filtered.groupby(["albumName", "artistName", "trackName"])
            .size()
            .reset_index(name="plays")
        )
        best_song = (
            song_counts.sort_values("plays", ascending=False)
            .drop_duplicates(["albumName", "artistName"])
            .set_index(["albumName", "artistName"])["trackName"]
        )

        rows = []
        for rank, (_, row) in enumerate(top.iterrows(), 1):
            album = row["albumName"]
            artist = self._album_artist.get(
                (album, row.get("artistName", "")),
                row.get("artistName", "—"),
            )
            plays = format_number(int(row["plays"]))
            hours = f"{row['time_played_mins'] / 60:.1f}h"
            tracks = str(self._album_tracks.get((album, artist), 0))
            song = str(best_song.get((album, artist), "—"))
            day_val = best_day.get((album, artist))
            if day_val is None:
                day_val = best_day.get((album, row.get("artistName", "")))
            day_str = day_val.strftime("%B %d") if pd.notna(day_val) else "—"
            rows.append([str(rank), album, artist, plays, hours, tracks, song, day_str])

        return create_ranked_table(
            headers=[
                "#",
                "Album",
                "Artist",
                "Plays",
                "Hours",
                "Tracks",
                "Most Played Song",
                "Most Played Day",
            ],
            rows_data=rows,
        )
