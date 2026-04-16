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

        # Pre-compute set of qualifying album names (5+ tracks)
        self._qualified_albums: set[str] = set()
        if not self._albums_df.empty:
            self._qualified_albums = set(self._albums_df["albumName"])

        # Canonical artist lookup from plays_per_album
        self._album_artist: dict[str, str] = {}
        if not self._albums_df.empty:
            for _, row in self._albums_df.iterrows():
                self._album_artist[row["albumName"]] = row["artistName"]

        # Tracks count lookup
        self._album_tracks: dict[str, int] = {}
        if not self._albums_df.empty:
            for _, row in self._albums_df.iterrows():
                self._album_tracks[row["albumName"]] = int(row.get("unique_tracks", 0))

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

        Columns: Rank, Album, Artist, Plays, Hours, Tracks, Most Played Year.

        :return: Styled table Div
        """
        top = rank_top_albums(
            self._albums_year,
            self._albums_df,
            self._valid_plays,
            n=_TOP_N,
            min_tracks=_MIN_ALBUM_TRACKS,
        )

        # Most played year per album
        top_album_names = set(top["albumName"])
        year_filtered = self._albums_year[
            self._albums_year["albumName"].isin(top_album_names)
        ]
        best_year = (
            year_filtered.sort_values("plays", ascending=False)
            .drop_duplicates("albumName")
            .set_index("albumName")["year"]
        )

        rows = []
        for rank, (_, row) in enumerate(top.iterrows(), 1):
            album = row["albumName"]
            artist = row["artistName"]
            plays = format_number(int(row["play_count"]))
            hours = f"{row['time_played_mins'] / 60:.1f}h"
            tracks = str(int(row.get("unique_tracks", 0)))
            yr = str(best_year.get(album, "—"))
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

        Only albums with 5+ tracks globally are shown. Uses canonical
        artist from plays_per_album.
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

        # Most played day per album this year
        vp = self._valid_plays[self._valid_plays["year"] == year].copy()
        vp["date"] = pd.to_datetime(vp["date"])

        top_album_names = set(top["albumName"])
        vp_filtered = vp[vp["albumName"].isin(top_album_names)]
        day_counts = (
            vp_filtered.groupby(["albumName", "date"]).size().reset_index(name="plays")
        )
        best_day = (
            day_counts.sort_values("plays", ascending=False)
            .drop_duplicates("albumName")
            .set_index("albumName")["date"]
        )

        rows = []
        for rank, (_, row) in enumerate(top.iterrows(), 1):
            album = row["albumName"]
            # Use canonical artist from plays_per_album
            artist = self._album_artist.get(album, row.get("artistName", "—"))
            plays = format_number(int(row["plays"]))
            hours = f"{row['time_played_mins'] / 60:.1f}h"
            tracks = str(self._album_tracks.get(album, 0))
            day_val = best_day.get(album)
            day_str = day_val.strftime("%B %d") if pd.notna(day_val) else "—"
            rows.append([str(rank), album, artist, plays, hours, tracks, day_str])

        return create_ranked_table(
            headers=[
                "#",
                "Album",
                "Artist",
                "Plays",
                "Hours",
                "Tracks",
                "Most Played Day",
            ],
            rows_data=rows,
        )
