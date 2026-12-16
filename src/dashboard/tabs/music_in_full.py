"""Your Music in Full tab — yearly stats with interactive elements.

UI feedback round restructure:
  - Year dropdown: cyan text only, no cyan bg highlight.
  - Album stat card: show artist before plays.
  - Seasonal heatmap moved right after stat boxes.
  - Top 10 tables (artists/songs/albums) — no click-to-expand detail.
  - Below tables: artist buttons → song buttons → album buttons.
  - Selected buttons: cyan bg + white text.
  - Listening clock: two separate polar charts (L12M=year cyan left,
    all-time/compare amber right).
  - Removed: stacked bar for top 10 artists, weekly listening plots.
  - Monthly listening: proper monthly average from complete 12-month
    periods only, units in DAYS.
  - New discoveries: rank by ALL-TIME listening, filter to discovered
    in that year. Color by rank, no artist label in bar chart, add
    all-time songs chart. Y-axis starts at 0.
"""

import json
from datetime import date

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from dash import html, dcc, Input, Output, State, ALL, ctx, no_update
import dash_bootstrap_components as dbc
import dash

from src.dashboard.theme import (
    BLACK,
    CHART_COLOURS,
    DARK_SURFACE,
    ACCENT,
    ACCENT_2,
    PLOTLY_LAYOUT,
    AXIS_STYLE,
    WHITE,
    TEXT_SECONDARY,
    CARD_BG,
    CARD_BORDER,
    DEFAULT_MARGIN,
)
from src.dashboard.components import (
    create_stat_card,
    create_stat_card_with_delta,
    create_stat_cards_row,
    create_section_header,
    create_ranked_table,
    format_hours,
    format_number,
    rank_top_artists,
    rank_top_songs,
    rank_top_albums,
)

_TOP_N = 10
_DISCOVERY_N = 20
_MIN_ALBUM_TRACKS = 5
_MONTH_NAMES = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]

_BTN_BASE_STYLE: dict = {
    "display": "inline-block",
    "padding": "6px 14px",
    "margin": "3px",
    "backgroundColor": CARD_BG,
    "border": f"1px solid {CARD_BORDER}",
    "borderRadius": "16px",
    "color": WHITE,
    "fontSize": "12px",
    "cursor": "pointer",
    "fontWeight": "600",
}

_BTN_ACTIVE_STYLE: dict = {
    **_BTN_BASE_STYLE,
    "backgroundColor": ACCENT,
    "color": BLACK,
    "border": f"1px solid {ACCENT}",
}


class YourMusicInFullTab:
    """Yearly breakdown with button-based detail panels.

    Visualisations (top to bottom):
      - Year / compare year selectors
      - 6 stat cards (with optional delta)
      - 3 highlight cards: top artist / song / album
      - 2 highlight cards: most listened day / most played in a day
      - Seasonal heatmap (moved up)
      - Top 10 tables (artists / songs / albums in 3 columns, no expand)
      - Artist buttons → detail panel
      - Song buttons → detail panel
      - Album buttons → detail panel
      - Daily Listening Behaviour (two separate polar clocks)
      - Monthly Listening (cyan year left, amber compare right, DAYS)
      - New Discoveries section
    """

    def __init__(self, data: dict) -> None:
        """Initialise with pipeline data.

        :param data: Dictionary of pipeline outputs
        """
        self._data = data
        self._years = self._get_available_years()

    def get_layout(self) -> html.Div:
        """Build the Your Music in Full tab shell with year selectors and content area.

        :return: Div containing Your Music in Full tab components
        """
        year_options = [{"label": str(y), "value": y} for y in self._years]
        compare_options = [{"label": "All-time Average", "value": "avg"}] + year_options

        default_year = self._years[-1] if self._years else None

        return html.Div(
            [
                html.H2(
                    "Your Music in Full",
                    style={
                        "color": WHITE,
                        "marginBottom": "20px",
                        "fontWeight": "700",
                    },
                ),
                dbc.Row(
                    [
                        dbc.Col(
                            [
                                html.Label(
                                    "Year",
                                    style={
                                        "color": TEXT_SECONDARY,
                                        "fontSize": "12px",
                                    },
                                ),
                                dcc.Dropdown(
                                    id="music-in-full-year",
                                    options=year_options,
                                    value=default_year,
                                    clearable=False,
                                    className="music-in-full-dropdown",
                                ),
                            ],
                            md=3,
                        ),
                        dbc.Col(
                            [
                                html.Label(
                                    "Compare with",
                                    style={
                                        "color": TEXT_SECONDARY,
                                        "fontSize": "12px",
                                    },
                                ),
                                dcc.Dropdown(
                                    id="music-in-full-compare",
                                    options=compare_options,
                                    value=None,
                                    placeholder="None",
                                    className="music-in-full-dropdown",
                                ),
                            ],
                            md=3,
                        ),
                    ],
                    className="mb-4",
                ),
                html.Div(id="music-in-full-content"),
                # Stores for button selection state
                dcc.Store(id="music-in-full-selected-artist", data=None),
                dcc.Store(id="music-in-full-selected-song", data=None),
                dcc.Store(id="music-in-full-selected-album", data=None),
                dcc.Store(id="music-in-full-discovery-artist", data=None),
                dcc.Store(id="music-in-full-current-year", data=default_year),
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register year selector and button callbacks.

        :param app: Dash app instance
        """
        self._register_year_callback(app)
        self._register_button_callbacks(app)
        self._register_detail_callbacks(app)
        self._register_discovery_callback(app)
        self._register_discovery_detail_callback(app)

    # ── Callback registration ────────────────────────────────────────────

    def _register_year_callback(self, app) -> None:
        """Register the main year/compare callback.

        :param app: Dash app instance
        """

        @app.callback(
            [
                Output("music-in-full-content", "children"),
                Output("music-in-full-current-year", "data"),
            ],
            [
                Input("music-in-full-year", "value"),
                Input("music-in-full-compare", "value"),
            ],
        )
        def update_music_in_full(year, compare):
            if year is None:
                return html.Div(), None
            return self._build_year_content(year, compare), year

    def _register_button_callbacks(self, app) -> None:
        """Register pattern-matching callbacks for artist/song/album buttons.

        Each button type has two callbacks:
        1. Toggle store value on click
        2. Update all button styles based on current store value

        :param app: Dash app instance
        """

        # ── Artist buttons ───────────────────────────────────────────────
        @app.callback(
            Output("music-in-full-selected-artist", "data"),
            Input({"type": "music-in-full-artist-btn", "index": ALL}, "n_clicks"),
            State("music-in-full-selected-artist", "data"),
            prevent_initial_call=True,
        )
        def toggle_artist_btn(n_clicks_list, current):
            if not ctx.triggered_id:
                return no_update
            clicked = ctx.triggered_id["index"]
            return None if current == clicked else clicked

        @app.callback(
            Output({"type": "music-in-full-artist-btn", "index": ALL}, "style"),
            Input("music-in-full-selected-artist", "data"),
            State({"type": "music-in-full-artist-btn", "index": ALL}, "id"),
            prevent_initial_call=True,
        )
        def highlight_artist_btns(selected, ids):
            return [
                _BTN_ACTIVE_STYLE if bid["index"] == selected else _BTN_BASE_STYLE
                for bid in ids
            ]

        # ── Song buttons ─────────────────────────────────────────────────
        @app.callback(
            Output("music-in-full-selected-song", "data"),
            Input({"type": "music-in-full-song-btn", "index": ALL}, "n_clicks"),
            State("music-in-full-selected-song", "data"),
            prevent_initial_call=True,
        )
        def toggle_song_btn(n_clicks_list, current):
            if not ctx.triggered_id:
                return no_update
            clicked = ctx.triggered_id["index"]
            return None if current == clicked else clicked

        @app.callback(
            Output({"type": "music-in-full-song-btn", "index": ALL}, "style"),
            Input("music-in-full-selected-song", "data"),
            State({"type": "music-in-full-song-btn", "index": ALL}, "id"),
            prevent_initial_call=True,
        )
        def highlight_song_btns(selected, ids):
            return [
                _BTN_ACTIVE_STYLE if bid["index"] == selected else _BTN_BASE_STYLE
                for bid in ids
            ]

        # ── Album buttons ────────────────────────────────────────────────
        @app.callback(
            Output("music-in-full-selected-album", "data"),
            Input({"type": "music-in-full-album-btn", "index": ALL}, "n_clicks"),
            State("music-in-full-selected-album", "data"),
            prevent_initial_call=True,
        )
        def toggle_album_btn(n_clicks_list, current):
            if not ctx.triggered_id:
                return no_update
            clicked = ctx.triggered_id["index"]
            return None if current == clicked else clicked

        @app.callback(
            Output({"type": "music-in-full-album-btn", "index": ALL}, "style"),
            Input("music-in-full-selected-album", "data"),
            State({"type": "music-in-full-album-btn", "index": ALL}, "id"),
            prevent_initial_call=True,
        )
        def highlight_album_btns(selected, ids):
            return [
                _BTN_ACTIVE_STYLE if bid["index"] == selected else _BTN_BASE_STYLE
                for bid in ids
            ]

    def _register_detail_callbacks(self, app) -> None:
        """Register callbacks that render detail panels for buttons.

        :param app: Dash app instance
        """

        @app.callback(
            Output("music-in-full-artist-detail", "children"),
            [
                Input("music-in-full-selected-artist", "data"),
                Input("music-in-full-current-year", "data"),
            ],
        )
        def render_artist_detail(artist_name, year):
            if not artist_name or not year:
                return html.Div()
            return self._build_artist_detail(artist_name, int(year))

        @app.callback(
            Output("music-in-full-song-detail", "children"),
            [
                Input("music-in-full-selected-song", "data"),
                Input("music-in-full-current-year", "data"),
            ],
        )
        def render_song_detail(song_key, year):
            if not song_key or not year:
                return html.Div()
            return self._build_song_detail(song_key, int(year))

        @app.callback(
            Output("music-in-full-album-detail", "children"),
            [
                Input("music-in-full-selected-album", "data"),
                Input("music-in-full-current-year", "data"),
            ],
        )
        def render_album_detail(album_key, year):
            if not album_key or not year:
                return html.Div()
            album_name, artist_name = json.loads(album_key)
            return self._build_album_detail(album_name, artist_name, int(year))

    def _register_discovery_callback(self, app) -> None:
        """Register callback for clicking a discovered artist button.

        :param app: Dash app instance
        """

        @app.callback(
            Output("music-in-full-discovery-artist", "data"),
            Input({"type": "music-in-full-discovery-btn", "index": ALL}, "n_clicks"),
            State("music-in-full-discovery-artist", "data"),
            prevent_initial_call=True,
        )
        def toggle_discovery(n_clicks_list, current):
            if not ctx.triggered_id:
                return no_update
            clicked = ctx.triggered_id["index"]
            return None if current == clicked else clicked

        @app.callback(
            Output({"type": "music-in-full-discovery-btn", "index": ALL}, "style"),
            Input("music-in-full-discovery-artist", "data"),
            State({"type": "music-in-full-discovery-btn", "index": ALL}, "id"),
            prevent_initial_call=True,
        )
        def highlight_discovery_btns(selected, ids):
            return [
                _BTN_ACTIVE_STYLE if bid["index"] == selected else _BTN_BASE_STYLE
                for bid in ids
            ]

    def _register_discovery_detail_callback(self, app) -> None:
        """Register callback that renders discovery artist detail.

        :param app: Dash app instance
        """

        @app.callback(
            Output("music-in-full-discovery-detail", "children"),
            [
                Input("music-in-full-discovery-artist", "data"),
                Input("music-in-full-current-year", "data"),
            ],
        )
        def render_discovery_detail(artist_name, year):
            if not artist_name or not year:
                return html.Div()
            return self._build_discovery_detail(artist_name, int(year))

    # ── Button detail builders ───────────────────────────────────────────

    def _build_artist_detail(self, artist_name: str, year: int) -> html.Div:
        """Build detail for an artist button: top 3 songs, most played day,
        monthly bar chart.

        :param artist_name: Artist name
        :param year: Selected year
        :return: Div with detail content
        """
        expanded = self._data.get("expanded_valid_plays", self._data["valid_plays"])
        year_plays = expanded[
            (expanded["year"] == year) & (expanded["artistName"] == artist_name)
        ]

        if year_plays.empty:
            return html.Div(
                html.P(
                    f"No data for {artist_name} in {year}",
                    style={"color": TEXT_SECONDARY, "fontSize": "12px"},
                ),
                style=_detail_container_style(),
            )

        # Top 3 songs
        top_songs = (
            year_plays.groupby("trackName")
            .size()
            .reset_index(name="plays")
            .nlargest(3, "plays")
        )
        song_items = [
            html.Li(
                f"{row['trackName']} — {row['plays']} plays",
                style={"color": WHITE, "fontSize": "12px"},
            )
            for _, row in top_songs.iterrows()
        ]

        # Most played day
        year_plays_ts = year_plays.copy()
        year_plays_ts["play_date"] = pd.to_datetime(year_plays_ts["timestamp"]).dt.date
        day_counts = year_plays_ts.groupby("play_date").size()
        if not day_counts.empty:
            best_day = day_counts.idxmax()
            best_day_str = f"{best_day.strftime('%d %B %Y')} — {day_counts.max()} plays"
        else:
            best_day_str = "N/A"

        # Stacked monthly bar chart by song
        # threshold = max(5, 2% of year artist plays)
        total_year_plays = len(year_plays)
        other_threshold = max(5, int(total_year_plays * 0.02))
        fig = _build_stacked_month_bar(
            year_plays, year, other_threshold=other_threshold
        )

        return html.Div(
            [
                html.P(
                    f"Top songs for {artist_name}:",
                    style={
                        "color": ACCENT,
                        "fontSize": "12px",
                        "fontWeight": "600",
                        "margin": "0 0 4px 0",
                    },
                ),
                html.Ul(
                    song_items,
                    style={"margin": "0 0 8px 0", "paddingLeft": "16px"},
                ),
                html.P(
                    f"Most played day: {best_day_str}",
                    style={
                        "color": TEXT_SECONDARY,
                        "fontSize": "11px",
                        "margin": "0 0 6px 0",
                    },
                ),
                dcc.Graph(figure=fig, config={"displayModeBar": False}),
            ],
            style=_detail_container_style(),
        )

    def _build_song_detail(self, song_key: str, year: int) -> html.Div:
        """Build detail for a song button: most played day, monthly bars.

        :param song_key: Track name
        :param year: Selected year
        :return: Div with detail content
        """
        all_plays = self._data["valid_plays"]
        year_plays = all_plays[
            (all_plays["year"] == year) & (all_plays["trackName"] == song_key)
        ]

        if year_plays.empty:
            return html.Div(
                html.P(
                    f"No data for this song in {year}",
                    style={"color": TEXT_SECONDARY, "fontSize": "12px"},
                ),
                style=_detail_container_style(),
            )

        # Most played day
        df = year_plays.copy()
        df["play_date"] = pd.to_datetime(df["timestamp"]).dt.date
        day_counts = df.groupby("play_date").size()
        if not day_counts.empty:
            best_day = day_counts.idxmax()
            best_day_str = f"{best_day.strftime('%d %B %Y')} — {day_counts.max()} plays"
        else:
            best_day_str = "N/A"

        artist = (
            year_plays["artistName"].mode().iloc[0] if not year_plays.empty else "N/A"
        )
        total = len(year_plays)

        # Monthly bar chart
        df["month_num"] = pd.to_datetime(df["timestamp"]).dt.month
        monthly = df.groupby("month_num").size().reindex(range(1, 13), fill_value=0)

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=_MONTH_NAMES,
                y=monthly.values,
                marker_color=ACCENT,
                opacity=0.7,
                hovertemplate="%{x}: %{y} plays<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            showlegend=False,
            height=140,
            margin=dict(l=30, r=10, t=5, b=25),
            xaxis=dict(showgrid=False, tickfont=dict(size=9)),
            yaxis=dict(showgrid=False, showticklabels=False),
        )

        return html.Div(
            [
                html.P(
                    f"{song_key} by {artist} — {total} plays in {year}",
                    style={
                        "color": ACCENT,
                        "fontSize": "12px",
                        "fontWeight": "600",
                        "margin": "0 0 4px 0",
                    },
                ),
                html.P(
                    f"Most played day: {best_day_str}",
                    style={
                        "color": TEXT_SECONDARY,
                        "fontSize": "11px",
                        "margin": "0 0 6px 0",
                    },
                ),
                dcc.Graph(figure=fig, config={"displayModeBar": False}),
            ],
            style=_detail_container_style(),
        )

    def _build_album_detail(
        self, album_name: str, artist_name: str, year: int
    ) -> html.Div:
        """Build detail for an album button: top 3 songs, most played day,
        monthly bars. Title: "Top songs from ALBUM - ARTIST".

        :param album_name: Album name
        :param artist_name: Album artist
        :param year: Selected year
        :return: Div with detail content
        """
        all_plays = self._data["valid_plays"]
        year_plays = all_plays[
            (all_plays["year"] == year)
            & (all_plays["albumName"] == album_name)
            & (all_plays["artistName"] == artist_name)
        ]

        if year_plays.empty:
            return html.Div(
                html.P(
                    f"No data for {album_name} - {artist_name} in {year}",
                    style={"color": TEXT_SECONDARY, "fontSize": "12px"},
                ),
                style=_detail_container_style(),
            )

        # Top 3 songs
        top_songs = (
            year_plays.groupby(["trackName", "artistName"])
            .size()
            .reset_index(name="plays")
            .nlargest(3, "plays")
        )
        song_items = [
            html.Li(
                f"{row['trackName']} — {row['plays']} plays",
                style={"color": WHITE, "fontSize": "12px"},
            )
            for _, row in top_songs.iterrows()
        ]

        # Most played day
        df = year_plays.copy()
        df["play_date"] = pd.to_datetime(df["timestamp"]).dt.date
        day_counts = df.groupby("play_date").size()
        if not day_counts.empty:
            best_day = day_counts.idxmax()
            best_day_str = f"{best_day.strftime('%d %B %Y')} — {day_counts.max()} plays"
        else:
            best_day_str = "N/A"

        # Stacked monthly bar chart by song — no "Other" grouping for albums
        fig = _build_stacked_month_bar(year_plays, year, other_threshold=None)

        return html.Div(
            [
                html.P(
                    f"Top songs from {album_name} - {artist_name}:",
                    style={
                        "color": ACCENT,
                        "fontSize": "12px",
                        "fontWeight": "600",
                        "margin": "0 0 4px 0",
                    },
                ),
                html.Ul(
                    song_items,
                    style={"margin": "0 0 8px 0", "paddingLeft": "16px"},
                ),
                html.P(
                    f"Most played day: {best_day_str}",
                    style={
                        "color": TEXT_SECONDARY,
                        "fontSize": "11px",
                        "margin": "0 0 6px 0",
                    },
                ),
                dcc.Graph(figure=fig, config={"displayModeBar": False}),
            ],
            style=_detail_container_style(),
        )

    def _build_discovery_detail(self, artist_name: str, year: int) -> html.Div:
        """Build detail for a discovered artist: two separate card boxes —
        one for year songs (color by rank), one for all-time songs (color
        by rank). Below: plays-by-year line chart (y starts at 0).

        Color map is defined from all-time songs and reused for year songs.
        Songs with only 1 play in the all-time chart are aggregated into
        a grey "Other" bar.

        :param artist_name: Discovered artist name
        :param year: Discovery year
        :return: Div with charts
        """
        expanded = self._data.get("expanded_valid_plays", self._data["valid_plays"])
        artist_plays = expanded[expanded["artistName"] == artist_name]

        if artist_plays.empty:
            return html.Div(
                html.P(
                    f"No data for {artist_name}",
                    style={"color": TEXT_SECONDARY, "fontSize": "12px"},
                ),
            )

        # All-time song breakdown (defines the color map)
        all_time_songs = (
            artist_plays.groupby("trackName")
            .size()
            .reset_index(name="plays")
            .sort_values("plays", ascending=False)
        )

        # Build color map from all-time songs (excluding 1-play "Other")
        song_color_map: dict[str, str] = {}
        color_idx = 0
        for _, row in all_time_songs.iterrows():
            if row["plays"] > 1:
                song_color_map[row["trackName"]] = CHART_COLOURS[
                    color_idx % len(CHART_COLOURS)
                ]
                color_idx += 1

        # Song breakdown for discovery year — use same color map
        year_plays = artist_plays[artist_plays["year"] == year]
        song_counts = (
            year_plays.groupby("trackName")
            .size()
            .reset_index(name="plays")
            .sort_values("plays", ascending=False)
        )

        songs_fig = go.Figure()
        for _, row in song_counts.iterrows():
            colour = song_color_map.get(
                row["trackName"],
                CHART_COLOURS[color_idx % len(CHART_COLOURS)],
            )
            if row["trackName"] not in song_color_map:
                song_color_map[row["trackName"]] = colour
                color_idx += 1
            songs_fig.add_trace(
                go.Bar(
                    x=[row["plays"]],
                    y=[""],
                    orientation="h",
                    marker_color=colour,
                    opacity=0.85,
                    showlegend=False,
                    hovertemplate=f"{row['trackName']}<br>%{{x}} plays<extra></extra>",
                )
            )
        songs_fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            showlegend=False,
            height=80,
            margin=dict(l=10, r=10, t=5, b=20),
            xaxis=dict(**AXIS_STYLE, title=None),
            yaxis=dict(showgrid=False, title=None, showticklabels=False),
        )

        # All-time chart — aggregate 1-play songs into "Other"
        alltime_fig = go.Figure()
        other_plays = 0
        for _, row in all_time_songs.iterrows():
            if row["plays"] <= 1:
                other_plays += int(row["plays"])
                continue
            colour = song_color_map.get(row["trackName"], CHART_COLOURS[0])
            alltime_fig.add_trace(
                go.Bar(
                    x=[row["plays"]],
                    y=[""],
                    orientation="h",
                    marker_color=colour,
                    opacity=0.85,
                    showlegend=False,
                    hovertemplate=f"{row['trackName']}<br>%{{x}} plays<extra></extra>",
                )
            )
        if other_plays > 0:
            alltime_fig.add_trace(
                go.Bar(
                    x=[other_plays],
                    y=[""],
                    orientation="h",
                    marker_color="rgba(150, 150, 150, 0.5)",
                    opacity=0.85,
                    showlegend=False,
                    hovertemplate=f"Other<br>{other_plays} plays<extra></extra>",
                )
            )
        alltime_fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            showlegend=False,
            height=80,
            margin=dict(l=10, r=10, t=5, b=20),
            xaxis=dict(**AXIS_STYLE, title=None),
            yaxis=dict(showgrid=False, title=None, showticklabels=False),
        )

        # Multi-year plays chart — y starts at 0, fill zeros after first year
        yearly = (
            artist_plays.groupby("year")
            .size()
            .reset_index(name="plays")
            .sort_values("year")
        )
        if not yearly.empty:
            first_year = int(yearly["year"].min())
            current_year = int(self._data["valid_plays"]["year"].max())
            full_range = pd.DataFrame({"year": range(first_year, current_year + 1)})
            yearly = full_range.merge(yearly, on="year", how="left").fillna(0)
            yearly["plays"] = yearly["plays"].astype(int)
        yearly_fig = go.Figure()
        yearly_fig.add_trace(
            go.Scatter(
                x=yearly["year"],
                y=yearly["plays"],
                mode="lines+markers",
                line=dict(color=ACCENT, width=2),
                marker=dict(size=6, color=ACCENT),
                hovertemplate="%{x}: %{y} plays<extra></extra>",
            )
        )
        yearly_fig.update_layout(
            **PLOTLY_LAYOUT,
            showlegend=False,
            height=160,
            margin=dict(l=40, r=10, t=5, b=30),
            xaxis=dict(**AXIS_STYLE, title=None, dtick=1),
            yaxis=dict(**AXIS_STYLE, title=None, rangemode="tozero"),
        )

        title_style = {
            "color": TEXT_SECONDARY,
            "fontSize": "11px",
            "margin": "8px 0 4px 0",
            "letterSpacing": "0.05em",
        }
        box_style = _detail_container_style()

        total_plays = len(artist_plays)
        return html.Div(
            [
                html.P(
                    f"{artist_name} — {total_plays} total plays",
                    style={
                        "color": ACCENT,
                        "fontSize": "13px",
                        "fontWeight": "600",
                        "margin": "8px 0 4px 0",
                    },
                ),
                html.P(f"Songs in {year}", style=title_style),
                html.Div(
                    [
                        dcc.Graph(figure=songs_fig, config={"displayModeBar": False}),
                    ],
                    style=box_style,
                ),
                html.P("All-Time Songs", style=title_style),
                html.Div(
                    [
                        dcc.Graph(figure=alltime_fig, config={"displayModeBar": False}),
                    ],
                    style={**box_style, "marginTop": "2px"},
                ),
                html.P(
                    "Plays by Year",
                    style={
                        "color": TEXT_SECONDARY,
                        "fontSize": "11px",
                        "margin": "10px 0 4px 0",
                        "letterSpacing": "0.05em",
                    },
                ),
                dcc.Graph(figure=yearly_fig, config={"displayModeBar": False}),
            ]
        )

    # ── Year content builder ─────────────────────────────────────────────

    def _build_year_content(self, year: int, compare=None) -> html.Div:
        """Build the full content for a selected year.

        :param year: Selected year
        :param compare: Comparison target (year int, "avg", or None)
        :return: Div with year content
        """
        all_plays = self._data["valid_plays"]
        expanded = self._data.get("expanded_valid_plays", all_plays)
        daily = self._data["listeningpattern_daily"]
        artists_year = self._data["plays_per_artist_year"]
        songs_year = self._data["plays_per_year"]
        albums_year = self._data.get("plays_per_album_year", pd.DataFrame())
        albums_df = self._data.get("plays_per_album", pd.DataFrame())

        year_plays = all_plays[all_plays["year"] == year]
        year_records = self._data["records"][self._data["records"]["year"] == year]
        year_expanded = expanded[expanded["year"] == year]
        year_daily = self._get_year_daily(daily, year)

        # Summary stats
        total_ms = year_records["msPlayed"].sum()
        total_hours = total_ms / 3600000
        total_plays_count = len(year_plays)
        unique_artists = year_plays["artistName"].nunique()
        unique_songs = (
            year_plays[["artistName", "trackName"]].drop_duplicates().shape[0]
        )
        unique_albums = self._count_unique_albums(year_plays)
        year_streak = self._calculate_year_streak(year_daily)

        # Row 1 — stat cards
        if compare is not None:
            cards = self._build_comparison_cards(
                year,
                compare,
                total_hours,
                total_plays_count,
                unique_artists,
                unique_songs,
                unique_albums,
                year_streak,
            )
        else:
            cards = [
                create_stat_card(
                    "Total Listening",
                    format_hours(total_hours),
                    highlight=True,
                ),
                create_stat_card("Total Plays", format_number(total_plays_count)),
                create_stat_card("Unique Artists", format_number(unique_artists)),
                create_stat_card("Unique Songs", format_number(unique_songs)),
                create_stat_card("Unique Albums", format_number(unique_albums)),
                create_stat_card("Longest Streak", f"{year_streak} days"),
            ]

        stat_row = create_stat_cards_row(cards)

        # Row 2 — top highlights (use shared ranking helpers)
        top10_artists = rank_top_artists(expanded, n=_TOP_N, year=year)
        top10_songs = rank_top_songs(
            songs_year, self._data["plays_per_song"], n=_TOP_N, year=year
        )
        top10_albums = rank_top_albums(
            albums_year,
            albums_df,
            all_plays,
            n=_TOP_N,
            year=year,
            min_tracks=_MIN_ALBUM_TRACKS,
        )

        top_artist_name, top_artist_plays = self._get_top_item(
            top10_artists, "artistName", "plays"
        )
        top_song_track, top_song_artist, top_song_plays = self._get_top_song(
            top10_songs
        )
        top_album_name, top_album_artist, top_album_plays = self._get_top_album(
            top10_albums, albums_df
        )

        highlight_row = create_stat_cards_row(
            [
                create_stat_card(
                    "Most Listened Artist",
                    top_artist_name,
                    subtitle=f"{format_number(top_artist_plays)} plays",
                ),
                create_stat_card(
                    "Most Listened Song",
                    top_song_track,
                    subtitle=f"{top_song_artist} - {format_number(top_song_plays)} plays",
                ),
                create_stat_card(
                    "Most Listened Album",
                    top_album_name,
                    subtitle=f"{top_album_artist} - {format_number(top_album_plays)} plays",
                ),
            ]
        )

        # Row 3 — day highlights
        most_day_date, most_day_hours = self._find_most_listened_day(year_daily)
        most_played_song, most_played_artist, most_played_count, most_played_date = (
            self._find_most_played_in_a_day(year_plays)
        )

        day_highlight_row = create_stat_cards_row(
            [
                create_stat_card(
                    "Most Listened Day",
                    most_day_date if most_day_date else "N/A",
                    subtitle=f"{most_day_hours:.1f} hours" if most_day_date else "",
                ),
                create_stat_card(
                    "Most Played In A Day",
                    most_played_song if most_played_song else "N/A",
                    subtitle=(
                        f"{most_played_artist} - {most_played_count} plays - {most_played_date}"
                        if most_played_song
                        else ""
                    ),
                ),
            ]
        )

        tables_section = self._build_top10_tables(
            top10_artists, top10_songs, top10_albums
        )

        # Button rows for artist / song / album detail
        artist_buttons = self._build_button_row(
            top10_artists, "artistName", "music-in-full-artist-btn", "Top 10 Artists"
        )
        song_buttons = self._build_button_row(
            top10_songs,
            "trackName",
            "music-in-full-song-btn",
            "Top 10 Songs",
            artist_col="artistName",
        )
        album_buttons = self._build_button_row(
            top10_albums,
            "albumName",
            "music-in-full-album-btn",
            "Top 10 Albums",
            artist_col="artistName",
        )

        children = [
            stat_row,
            highlight_row,
            day_highlight_row,
            create_section_header(f"Seasonal Listening Pattern — {year}"),
            self._build_seasonal_heatmap(year_records, year),
            create_section_header(f"Top 10 — {year}"),
            tables_section,
            create_section_header("Artist Details"),
            artist_buttons,
            html.Div(id="music-in-full-artist-detail", style={"marginTop": "8px"}),
            create_section_header("Song Details"),
            song_buttons,
            html.Div(id="music-in-full-song-detail", style={"marginTop": "8px"}),
            create_section_header("Album Details"),
            album_buttons,
            html.Div(id="music-in-full-album-detail", style={"marginTop": "8px"}),
            create_section_header("Daily Listening Behaviour"),
            self._build_listening_clock(year_records, year, compare),
            create_section_header("Monthly Listening"),
            self._build_monthly_bars(year_records, year, compare),
            create_section_header(f"New Discoveries — {year}"),
            self._build_discoveries_section(all_plays, expanded, year),
        ]

        return html.Div(children)

    # ── Top 10 tables (no expand) ────────────────────────────────────────

    def _build_top10_tables(
        self,
        artists: pd.DataFrame,
        songs: pd.DataFrame,
        albums: pd.DataFrame,
    ) -> dbc.Row:
        """Build 3-column layout of top 10 ranked tables (no click-to-expand).

        :param artists: Top 10 artists DataFrame
        :param songs: Top 10 songs DataFrame
        :param albums: Top 10 albums DataFrame
        :return: Row with three table columns
        """
        # Artists table
        artist_rows = []
        for rank, (_, row) in enumerate(artists.iterrows(), 1):
            artist_rows.append(
                [str(rank), str(row["artistName"]), format_number(int(row["plays"]))]
            )
        artist_table = create_ranked_table(
            headers=["#", "Artist", "Plays"],
            rows_data=artist_rows,
            title="Artists",
        )

        # Songs table
        song_rows = []
        for rank, (_, row) in enumerate(songs.iterrows(), 1):
            song_rows.append(
                [
                    str(rank),
                    str(row["trackName"]),
                    str(row["artistName"]),
                    format_number(int(row["plays"])),
                ]
            )
        song_table = create_ranked_table(
            headers=["#", "Song", "Artist", "Plays"],
            rows_data=song_rows,
            title="Songs",
        )

        # Albums table
        album_rows = []
        if not albums.empty:
            for rank, (_, row) in enumerate(albums.iterrows(), 1):
                album_rows.append(
                    [
                        str(rank),
                        str(row["albumName"]),
                        str(row.get("artistName", "")),
                        format_number(int(row["plays"])),
                    ]
                )
        album_table = create_ranked_table(
            headers=["#", "Album", "Artist", "Plays"],
            rows_data=album_rows,
            title="Albums",
        )

        return dbc.Row(
            [
                dbc.Col(artist_table, md=4),
                dbc.Col(song_table, md=4),
                dbc.Col(album_table, md=4),
            ],
            className="g-3",
        )

    @staticmethod
    def _build_button_row(
        df: pd.DataFrame,
        name_col: str,
        btn_type: str,
        title: str,
        artist_col: str | None = None,
    ) -> html.Div:
        """Build a row of clickable buttons for top items.

        :param df: DataFrame with items
        :param name_col: Column for item name (album indices also include artist)
        :param btn_type: Pattern-matching type string
        :param title: Section title
        :param artist_col: Optional column to append as "- artist" in button label
        :return: Div with button row
        """
        if df.empty:
            return html.Div()

        buttons = []
        for _, row in df.iterrows():
            name = str(row[name_col])
            label = name
            if artist_col and artist_col in df.columns:
                label = f"{name} - {row[artist_col]}"
            index = (
                json.dumps([name, str(row[artist_col])])
                if name_col == "albumName" and artist_col
                else name
            )
            buttons.append(
                html.Span(
                    label,
                    id={"type": btn_type, "index": index},
                    n_clicks=0,
                    style=_BTN_BASE_STYLE,
                )
            )

        return html.Div(
            buttons,
            style={"marginBottom": "8px"},
        )

    # ── Chart builders ───────────────────────────────────────────────────

    def _build_listening_clock(
        self,
        year_plays: pd.DataFrame,
        year: int,
        compare=None,
    ) -> html.Div:
        """Build two separate polar charts side by side.

        Left: Selected year (cyan). Right: Compare period (amber) or blank.

        :param year_plays: Plays for the selected year
        :param year: Selected year
        :param compare: Comparison target or None
        :return: Div with two polar charts
        """
        all_plays = self._data["records"]

        # Year hourly data
        n_days_year = max(
            (
                pd.to_datetime(year_plays["timestamp"]).dt.date.nunique()
                if not year_plays.empty
                else 1
            ),
            1,
        )
        year_avg_mins = (
            year_plays.groupby(pd.to_datetime(year_plays["timestamp"]).dt.hour)[
                "msPlayed"
            ]
            .sum()
            .reindex(range(24), fill_value=0)
            / 60000
            / n_days_year
        )

        hours_labels = [f"{h}:00" for h in range(24)]
        theta_vals = [h * 15 for h in range(24)]

        # Compute comparison series if comparison selected
        if compare is not None:
            comp_plays = self._get_compare_plays(all_plays, compare)
            comp_label = str(compare) if compare != "avg" else "All-Time Avg"

            n_days_comp = max(
                (
                    pd.to_datetime(comp_plays["timestamp"]).dt.date.nunique()
                    if not comp_plays.empty
                    else 1
                ),
                1,
            )
            comp_avg_mins = (
                comp_plays.groupby(pd.to_datetime(comp_plays["timestamp"]).dt.hour)[
                    "msPlayed"
                ]
                .sum()
                .reindex(range(24), fill_value=0)
                / 60000
                / n_days_comp
            )
            # Shared radial max with 10% headroom
            shared_r_max = (
                max(float(year_avg_mins.max()), float(comp_avg_mins.max())) * 1.1
            )
        else:
            shared_r_max = float(year_avg_mins.max()) * 1.1

        polar_layout = dict(
            bgcolor=DARK_SURFACE,
            radialaxis=dict(
                showticklabels=True,
                tickfont=dict(color=TEXT_SECONDARY, size=9),
                gridcolor="#2D3643",
                range=[0, shared_r_max],
            ),
            angularaxis=dict(
                tickfont=dict(color=WHITE, size=10),
                gridcolor="#2D3643",
                direction="clockwise",
                period=360,
                tickmode="array",
                tickvals=theta_vals,
                ticktext=hours_labels,
            ),
        )

        # Left chart — selected year (cyan)
        fig_year = go.Figure()
        fig_year.add_trace(
            go.Barpolar(
                r=year_avg_mins.values,
                theta=theta_vals,
                width=[12] * 24,
                name=str(year),
                marker_color=ACCENT,
                opacity=0.75,
                hovertemplate=("%{customdata}<br>%{r:.1f} min/day<extra></extra>"),
                customdata=hours_labels,
            )
        )
        fig_year.update_layout(
            **PLOTLY_LAYOUT,
            polar=polar_layout,
            showlegend=False,
            title=dict(
                text=str(year),
                font=dict(color=WHITE, size=14),
                x=0.5,
                xanchor="center",
            ),
            height=400,
            margin=dict(l=40, r=40, t=50, b=40),
        )

        # Right side — comparison chart or blank dark box
        if compare is not None:
            fig_comp = go.Figure()
            fig_comp.add_trace(
                go.Barpolar(
                    r=comp_avg_mins.values,
                    theta=theta_vals,
                    width=[12] * 24,
                    name=comp_label,
                    marker_color=ACCENT_2,
                    opacity=0.6,
                    hovertemplate=("%{customdata}<br>%{r:.1f} min/day<extra></extra>"),
                    customdata=hours_labels,
                )
            )
            fig_comp.update_layout(
                **PLOTLY_LAYOUT,
                polar=polar_layout,
                showlegend=False,
                title=dict(
                    text=comp_label,
                    font=dict(color=WHITE, size=14),
                    x=0.5,
                    xanchor="center",
                ),
                height=400,
                margin=dict(l=40, r=40, t=50, b=40),
            )
            right_content = dcc.Graph(figure=fig_comp, config={"displayModeBar": False})
        else:
            right_content = html.Div(
                style={
                    "backgroundColor": DARK_SURFACE,
                    "borderRadius": "8px",
                    "height": "400px",
                    "width": "100%",
                },
            )

        return html.Div(
            [
                html.Div(
                    dcc.Graph(figure=fig_year, config={"displayModeBar": False}),
                    style={"flex": "1", "minWidth": "0"},
                ),
                html.Div(
                    right_content,
                    style={"flex": "1", "minWidth": "0"},
                ),
            ],
            style={"display": "flex", "gap": "16px"},
        )

    def _build_monthly_bars(
        self,
        year_plays: pd.DataFrame,
        year: int,
        compare=None,
    ) -> dcc.Graph:
        """Build monthly clustered bar chart. Units in DAYS.

        When compare is "avg", compute proper monthly average from complete
        12-month periods only.

        :param year_plays: Plays for the selected year
        :param year: Selected year
        :param compare: Comparison target or None
        :return: Plotly Graph component
        """
        all_plays = self._data["records"]

        df = year_plays.copy()
        df["month_num"] = pd.to_datetime(df["timestamp"]).dt.month
        year_monthly = (
            df.groupby("month_num")["msPlayed"]
            .sum()
            .reindex(range(1, 13), fill_value=0)
            / 3600000  # hours
            / 24  # days
        )

        fig = go.Figure()

        # Cyan LEFT (year first)
        fig.add_trace(
            go.Bar(
                x=_MONTH_NAMES,
                y=year_monthly.values,
                name=str(year),
                marker_color=ACCENT,
                opacity=0.85,
                hovertemplate=f"%{{x}}<br>%{{y:.2f}} days<extra>{year}</extra>",
            )
        )

        # Purple RIGHT (compare second)
        if compare is not None:
            if compare == "avg":
                comp_monthly = self._compute_monthly_average(all_plays)
                comp_label = "All-Time Avg"
            else:
                comp_plays = self._get_compare_plays(all_plays, compare)
                comp_df = comp_plays.copy()
                comp_df["month_num"] = pd.to_datetime(comp_df["timestamp"]).dt.month
                comp_monthly = (
                    comp_df.groupby("month_num")["msPlayed"]
                    .sum()
                    .reindex(range(1, 13), fill_value=0)
                    / 3600000
                    / 24
                )
                comp_label = str(compare)

            fig.add_trace(
                go.Bar(
                    x=_MONTH_NAMES,
                    y=comp_monthly.values,
                    name=comp_label,
                    marker_color=ACCENT_2,
                    opacity=0.7,
                    hovertemplate=(
                        f"%{{x}}<br>%{{y:.2f}} days<extra>{comp_label}</extra>"
                    ),
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="group",
            xaxis=dict(**AXIS_STYLE, title=None),
            yaxis=dict(**AXIS_STYLE, title="Days"),
            legend=dict(
                font=dict(size=11),
                orientation="v",
                yanchor="top",
                y=1.0,
                xanchor="right",
                x=1.0,
            ),
            height=380,
            margin=dict(l=50, r=20, t=30, b=60),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _compute_monthly_average(self, all_plays: pd.DataFrame) -> pd.Series:
        """Compute proper monthly average from complete 12-month periods.

        Walk backwards from the most recent complete month in 12-month
        chunks. Only include complete 12-month periods. Average each
        calendar month across those periods. Units: days.

        :param all_plays: Full valid plays DataFrame
        :return: Series indexed 1-12 with average days per month
        """
        timestamps = pd.to_datetime(all_plays["timestamp"])
        min_date = timestamps.min()
        max_date = timestamps.max()

        # Find the last complete month
        last_month_end = max_date.replace(day=1) - pd.Timedelta(days=1)
        last_complete_month = last_month_end.month
        last_complete_year = last_month_end.year

        # Walk backwards in 12-month chunks
        # End of the most recent complete 12-month period
        end_year = last_complete_year
        end_month = last_complete_month

        df = all_plays.copy()
        df["timestamp_dt"] = timestamps
        df["ym"] = df["timestamp_dt"].dt.to_period("M")

        monthly_totals = df.groupby("ym")["msPlayed"].sum().reset_index()
        monthly_totals["month_num"] = monthly_totals["ym"].dt.month
        monthly_totals["days"] = monthly_totals["msPlayed"] / 3600000 / 24

        # Determine complete 12-month periods
        # A period is 12 consecutive months ending at (end_year, end_month)
        # going back in 12-month chunks
        period_count = 0
        month_sums = pd.Series(0.0, index=range(1, 13))

        current_end = pd.Period(f"{end_year}-{end_month:02d}", "M")
        while True:
            current_start = current_end - 11  # 12 months back

            # Check if we have data for all 12 months in this period
            period_months = pd.period_range(current_start, current_end, freq="M")

            # Check if start is before our data begins
            if current_start.start_time < min_date.replace(
                day=1, hour=0, minute=0, second=0, microsecond=0
            ):
                break

            # Get data for this period
            period_data = monthly_totals[monthly_totals["ym"].isin(period_months)]
            if len(period_data) < 12:
                # Incomplete period — stop
                break

            for _, row in period_data.iterrows():
                month_sums[row["month_num"]] += row["days"]

            period_count += 1
            current_end = current_start - 1  # Move to previous period

        if period_count == 0:
            # Fallback: simple average across all months
            return (
                monthly_totals.groupby("month_num")["days"]
                .mean()
                .reindex(range(1, 13), fill_value=0)
            )

        return month_sums / period_count

    def _build_seasonal_heatmap(self, year_plays: pd.DataFrame, year: int) -> dcc.Graph:
        """Build 7x52 heatmap grid for the year.

        :param year_plays: Plays for the selected year
        :param year: Selected year
        :return: Plotly Graph component
        """
        start = date(year, 1, 1)
        end = date(year, 12, 31)

        df = year_plays.copy()
        df["date"] = pd.to_datetime(df["timestamp"]).dt.date
        daily = df.groupby("date")["msPlayed"].sum().reset_index()
        daily["hours"] = daily["msPlayed"] / 3600000
        daily["date"] = pd.to_datetime(daily["date"])
        daily_dict = dict(zip(daily["date"].dt.date, daily["hours"]))

        day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

        first_monday = start - pd.Timedelta(days=start.weekday())
        last_sunday = end + pd.Timedelta(days=6 - end.weekday())
        grid_dates = pd.date_range(first_monday, last_sunday)

        n_weeks = len(grid_dates) // 7
        z_matrix = []
        hover_text = []

        for d in range(7):
            row = []
            text_row = []
            for w in range(n_weeks):
                dt = grid_dates[w * 7 + d].date()
                if dt.year != year:
                    row.append(None)
                    text_row.append("")
                else:
                    hours = daily_dict.get(dt, 0)
                    row.append(hours)
                    text_row.append(
                        f"{dt.strftime('%A')} "
                        f"{_ordinal(dt.day)} "
                        f"{dt.strftime('%B')}<br>"
                        f"{hours:.1f} hours"
                    )
            z_matrix.append(row)
            hover_text.append(text_row)

        week_labels = []
        for w in range(n_weeks):
            dt = grid_dates[w * 7].date()
            if dt.day <= 7 and dt.year == year:
                week_labels.append(dt.strftime("%B"))
            else:
                week_labels.append("")

        fig = go.Figure()
        fig.add_trace(
            go.Heatmap(
                z=z_matrix,
                x=list(range(n_weeks)),
                y=day_names,
                text=hover_text,
                hovertemplate="%{text}<extra></extra>",
                colorscale=[
                    [0, "#161b22"],
                    [0.25, "rgba(34, 211, 238, 0.25)"],
                    [0.5, "rgba(34, 211, 238, 0.5)"],
                    [0.75, "rgba(34, 211, 238, 0.75)"],
                    [1, ACCENT],
                ],
                showscale=False,
                xgap=2,
                ygap=2,
                zmin=0,
            )
        )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(
                title=None,
                showgrid=False,
                tickmode="array",
                tickvals=[i for i, label in enumerate(week_labels) if label != ""],
                ticktext=[label for label in week_labels if label != ""],
                side="top",
            ),
            yaxis=dict(title=None, showgrid=False, autorange="reversed"),
            height=180,
            margin=dict(l=40, r=20, t=30, b=10),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_discoveries_section(
        self, all_plays: pd.DataFrame, expanded: pd.DataFrame, year: int
    ) -> html.Div:
        """Build new discoveries section. Artists ranked by ALL-TIME total
        listening from expanded_valid_plays, filtered to those first heard
        in the given year.

        :param all_plays: Full valid plays DataFrame
        :param expanded: Full expanded_valid_plays DataFrame
        :param year: Selected year
        :return: Div with discovery buttons and detail area
        """
        new_artists = self._find_new_discoveries(all_plays, expanded, year)

        if not new_artists:
            return html.P(
                "No new discoveries this year.",
                style={"color": TEXT_SECONDARY},
            )

        buttons = []
        for name in new_artists[:_DISCOVERY_N]:
            buttons.append(
                html.Span(
                    name,
                    id={"type": "music-in-full-discovery-btn", "index": name},
                    n_clicks=0,
                    style=_BTN_BASE_STYLE,
                )
            )

        return html.Div(
            [
                html.Div(buttons, style={"marginBottom": "12px"}),
                html.Div(id="music-in-full-discovery-detail"),
            ]
        )

    # ── Comparison helpers ───────────────────────────────────────────────

    def _build_comparison_cards(
        self,
        year: int,
        compare,
        total_hours: float,
        total_plays: int,
        unique_artists: int,
        unique_songs: int,
        unique_albums: int,
        streak: int,
    ) -> list:
        """Build 6 stat cards with delta indicators for year comparison.

        :param year: Primary year
        :param compare: Comparison target (year int or "avg")
        :param total_hours: Hours for primary year
        :param total_plays: Plays for primary year
        :param unique_artists: Unique artists for primary year
        :param unique_songs: Unique songs for primary year
        :param unique_albums: Unique albums for primary year
        :param streak: Longest streak for primary year
        :return: List of stat cards with deltas
        """
        all_plays = self._data["valid_plays"]
        records = self._data["records"]
        daily = self._data["listeningpattern_daily"]

        if compare == "avg":
            years = sorted(records["year"].unique())
            n_years = max(len(years), 1)
            comp_hours = records["msPlayed"].sum() / 3600000 / n_years
            comp_plays = len(all_plays) / n_years
            comp_artists = (
                all_plays.groupby("year")["artistName"].nunique().sum() / n_years
            )
            comp_songs = (
                len(all_plays.drop_duplicates(["year", "artistName", "trackName"]))
                / n_years
            )
            albums = all_plays[
                all_plays["albumName"].notna() & (all_plays["albumName"] != "")
            ]
            comp_albums = (
                len(albums.drop_duplicates(["year", "artistName", "albumName"]))
                / n_years
            )
            comp_streak = 0
            for y in years:
                yd = self._get_year_daily(daily, y)
                comp_streak += self._calculate_year_streak(yd)
            comp_streak = comp_streak / n_years
            compare_label = "avg"
        else:
            comp_year = int(compare)
            comp_plays_df = all_plays[all_plays["year"] == comp_year]
            comp_hours = (
                records.loc[records["year"] == comp_year, "msPlayed"].sum() / 3600000
            )
            comp_plays = len(comp_plays_df)
            comp_artists = comp_plays_df["artistName"].nunique()
            comp_songs = (
                comp_plays_df[["artistName", "trackName"]].drop_duplicates().shape[0]
            )
            comp_albums = self._count_unique_albums(comp_plays_df)
            comp_daily = self._get_year_daily(daily, comp_year)
            comp_streak = self._calculate_year_streak(comp_daily)
            compare_label = str(comp_year)

        def _delta(current: float, baseline: float) -> tuple[str, bool]:
            if baseline == 0:
                return (
                    f"0% vs {compare_label}"
                    if current == 0
                    else f"N/A vs {compare_label}"
                ), True
            pct = (current - baseline) / baseline * 100
            sign = "+" if pct >= 0 else ""
            return f"{sign}{pct:.0f}% vs {compare_label}", pct >= 0

        h_d, h_p = _delta(total_hours, comp_hours)
        p_d, p_p = _delta(total_plays, comp_plays)
        a_d, a_p = _delta(unique_artists, comp_artists)
        s_d, s_p = _delta(unique_songs, comp_songs)
        al_d, al_p = _delta(unique_albums, comp_albums)
        st_d, st_p = _delta(streak, comp_streak)

        return [
            create_stat_card_with_delta(
                "Total Listening",
                format_hours(total_hours),
                h_d,
                h_p,
                highlight=True,
            ),
            create_stat_card_with_delta(
                "Total Plays",
                format_number(total_plays),
                p_d,
                p_p,
            ),
            create_stat_card_with_delta(
                "Unique Artists",
                format_number(unique_artists),
                a_d,
                a_p,
            ),
            create_stat_card_with_delta(
                "Unique Songs",
                format_number(unique_songs),
                s_d,
                s_p,
            ),
            create_stat_card_with_delta(
                "Unique Albums",
                format_number(unique_albums),
                al_d,
                al_p,
            ),
            create_stat_card_with_delta(
                "Longest Streak",
                f"{streak} days",
                st_d,
                st_p,
            ),
        ]

    def _get_compare_plays(self, all_plays: pd.DataFrame, compare) -> pd.DataFrame:
        """Get the plays DataFrame for the comparison target.

        :param all_plays: Full valid plays DataFrame
        :param compare: Comparison target (year int or "avg")
        :return: Filtered DataFrame
        """
        if compare == "avg":
            return all_plays
        return all_plays[all_plays["year"] == int(compare)]

    # ── Data helpers ─────────────────────────────────────────────────────

    def _get_available_years(self) -> list[int]:
        """Get sorted list of years present in the data.

        :return: List of year integers
        """
        all_plays = self._data.get("records")
        if all_plays is None or "year" not in all_plays.columns:
            return []
        return sorted(int(y) for y in all_plays["year"].unique())

    def _get_year_daily(self, daily: pd.DataFrame, year: int) -> pd.DataFrame:
        """Filter daily listening data to a specific year.

        :param daily: Full daily listening DataFrame
        :param year: Year to filter
        :return: Filtered DataFrame
        """
        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        return df[df["date"].dt.year == year]

    @staticmethod
    def _count_unique_albums(plays: pd.DataFrame) -> int:
        """Count unique albums from plays data.

        :param plays: Plays DataFrame
        :return: Number of unique albums
        """
        if "albumName" not in plays.columns:
            return 0
        albums = plays[plays["albumName"].notna() & (plays["albumName"] != "")]
        return len(albums[["albumName", "artistName"]].drop_duplicates())

    @staticmethod
    def _get_top_item(
        df: pd.DataFrame, name_col: str, value_col: str
    ) -> tuple[str, int]:
        """Get the name and play count of the top item.

        :param df: DataFrame
        :param name_col: Column name for item name
        :param value_col: Column name for play count
        :return: Tuple of (name, play_count)
        """
        if df.empty:
            return ("N/A", 0)
        row = df.nlargest(1, value_col).iloc[0]
        return (str(row[name_col]), int(row[value_col]))

    @staticmethod
    def _get_top_song(songs: pd.DataFrame) -> tuple[str, str, int]:
        """Get top song track name, artist, and play count.

        :param songs: Songs DataFrame
        :return: Tuple of (track_name, artist_name, play_count)
        """
        if songs.empty:
            return ("N/A", "N/A", 0)
        row = songs.nlargest(1, "plays").iloc[0]
        return (str(row["trackName"]), str(row["artistName"]), int(row["plays"]))

    @staticmethod
    def _get_top_album(
        year_albums: pd.DataFrame, albums_df: pd.DataFrame
    ) -> tuple[str, str, int]:
        """Get top album name, canonical artist, and play count.

        :param year_albums: Year albums DataFrame
        :param albums_df: All-time plays_per_album for artist lookup
        :return: Tuple of (album_name, artist_name, play_count)
        """
        if year_albums.empty:
            return ("N/A", "N/A", 0)
        row = year_albums.nlargest(1, "plays").iloc[0]
        album_name = str(row["albumName"])
        artist = str(row.get("artistName", ""))
        return (album_name, artist, int(row["plays"]))

    @staticmethod
    def _find_most_listened_day(
        year_daily: pd.DataFrame,
    ) -> tuple[str | None, float]:
        """Find the day with the most listening in the given year.

        :param year_daily: Daily data for one year
        :return: (formatted date, hours) or (None, 0)
        """
        if year_daily.empty:
            return None, 0.0
        idx = year_daily["hours_listened"].idxmax()
        row = year_daily.loc[idx]
        dt = pd.to_datetime(row["date"])
        date_str = f"{dt.strftime('%A')} {_ordinal(dt.day)} {dt.strftime('%B %Y')}"
        return date_str, float(row["hours_listened"])

    @staticmethod
    def _find_most_played_in_a_day(
        year_plays: pd.DataFrame,
    ) -> tuple[str | None, str | None, int, str]:
        """Find the song played most times in a single day.

        :param year_plays: Plays DataFrame for one year
        :return: (track_name, artist_name, count, formatted_date) or (None, None, 0, "")
        """
        if year_plays.empty:
            return None, None, 0, ""

        df = year_plays.copy()
        df["play_date"] = pd.to_datetime(df["timestamp"]).dt.date
        day_song = (
            df.groupby(["play_date", "trackName", "artistName"])
            .size()
            .reset_index(name="plays")
        )
        if day_song.empty:
            return None, None, 0, ""
        idx = day_song["plays"].idxmax()
        row = day_song.loc[idx]
        dt = pd.Timestamp(row["play_date"])
        date_str = f"{dt.strftime('%A')} {_ordinal(dt.day)} {dt.strftime('%B %Y')}"
        return (
            str(row["trackName"]),
            str(row["artistName"]),
            int(row["plays"]),
            date_str,
        )

    @staticmethod
    def _calculate_year_streak(year_daily: pd.DataFrame) -> int:
        """Calculate longest listening streak within a year.

        :param year_daily: Daily data for one year
        :return: Longest streak in days
        """
        if year_daily.empty:
            return 0

        df = year_daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        active_days = (
            df[df["hours_listened"] > 0]["date"].sort_values().reset_index(drop=True)
        )

        if active_days.empty:
            return 0

        diffs = active_days.diff().dt.days
        streak = 1
        max_streak = 1
        for d in diffs.iloc[1:]:
            if d == 1:
                streak += 1
                max_streak = max(max_streak, streak)
            else:
                streak = 1

        return max_streak

    @staticmethod
    def _find_new_discoveries(
        all_plays: pd.DataFrame, expanded: pd.DataFrame, year: int
    ) -> list[str]:
        """Find artists whose discovery year is the given year, ranked by
        ALL-TIME total plays from expanded_valid_plays.

        Discovery year = max(first_year_plays_over_5, first_year_95pct_cumulative).
        The 95% cumulative rule catches artists you technically heard before
        but only "properly" discovered later (e.g. hearing 40 plays over
        5 years then 880 in one year). Artists with ≤5 plays in every year
        are excluded.

        :param all_plays: Full valid plays DataFrame (unused, kept for compat)
        :param expanded: Full expanded_valid_plays DataFrame
        :param year: Year to check
        :return: List of newly discovered artist names (up to _DISCOVERY_N)
        """
        # Count plays per artist per year from expanded DF
        plays_per_year = (
            expanded.groupby(["artistName", "year"]).size().reset_index(name="plays")
        )
        plays_per_year = plays_per_year.sort_values(["artistName", "year"])

        # Method 1: first year with >5 plays per artist
        above5 = plays_per_year[plays_per_year["plays"] > 5]
        if above5.empty:
            return []
        first_above5 = above5.groupby("artistName")["year"].first()

        # Only consider artists that have at least one year with >5 plays
        valid_artists = first_above5.index
        ppy = plays_per_year[plays_per_year["artistName"].isin(valid_artists)].copy()

        # Method 2: first year where cumulative up to previous year is < 5% of total
        totals = ppy.groupby("artistName")["plays"].sum()
        ppy["cumsum"] = ppy.groupby("artistName")["plays"].cumsum()
        # cumsum at previous year = cumsum - current plays
        ppy["prev_cumsum"] = ppy["cumsum"] - ppy["plays"]
        ppy["total"] = ppy["artistName"].map(totals)
        # First year where prev_cumsum < 5% of total
        below_threshold = ppy[ppy["prev_cumsum"] < ppy["total"] * 0.05]
        first_95pct = below_threshold.groupby("artistName")["year"].last()

        # Combine: discovery_year = max(first_above5, first_95pct)
        discovery = pd.DataFrame(
            {"first_above5": first_above5, "first_95pct": first_95pct}
        )
        discovery["discovery_year"] = discovery.max(axis=1).astype(int)

        # Artists discovered this year
        new_names = set(discovery[discovery["discovery_year"] == year].index)
        if not new_names:
            return []

        # Rank by all-time total plays from expanded DF
        all_time_counts = (
            expanded[expanded["artistName"].isin(new_names)]
            .groupby("artistName")
            .size()
            .sort_values(ascending=False)
        )
        return all_time_counts.index.tolist()

    @staticmethod
    def _empty_chart() -> dcc.Graph:
        """Return an empty chart placeholder.

        :return: Empty Plotly Graph
        """
        return dcc.Graph(
            figure=go.Figure().update_layout(**PLOTLY_LAYOUT, height=200),
            config={"displayModeBar": False},
        )


# ── Module-level helpers ─────────────────────────────────────────────────────


def _ordinal(n: int) -> str:
    """Return the ordinal suffix string for an integer.

    :param n: Integer to format
    :return: String like "1st", "2nd", "3rd", "4th", etc.
    """
    if 11 <= (n % 100) <= 13:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _build_stacked_month_bar(
    plays: pd.DataFrame, year: int, other_threshold: int | None = None
) -> go.Figure:
    """Build a stacked monthly bar chart with individual songs as stacks.

    Songs with total plays ≤ other_threshold are aggregated into a grey
    "Other" bar. Pass other_threshold=None to show all songs individually.

    :param plays: DataFrame of plays for the period (must have trackName, timestamp)
    :param year: Year (used only for context, all plays assumed filtered)
    :param other_threshold: Plays at-or-below which a song goes into Other.
        None means no grouping.
    :return: Plotly Figure
    """
    if plays.empty:
        fig = go.Figure()
        fig.update_layout(**PLOTLY_LAYOUT, height=140)
        return fig

    df = plays.copy()
    df["month_num"] = pd.to_datetime(df["timestamp"]).dt.month

    # Get song totals for colour assignment
    song_totals = (
        df.groupby("trackName")
        .size()
        .reset_index(name="total")
        .sort_values("total", ascending=False)
    )
    if other_threshold is not None:
        sig_songs = song_totals[song_totals["total"] > other_threshold][
            "trackName"
        ].tolist()
        other_songs = set(
            song_totals[song_totals["total"] <= other_threshold]["trackName"]
        )
    else:
        sig_songs = song_totals["trackName"].tolist()
        other_songs: set = set()

    # Per-song per-month counts
    song_month = df.groupby(["trackName", "month_num"]).size().reset_index(name="plays")

    colour_map = {
        song: CHART_COLOURS[i % len(CHART_COLOURS)] for i, song in enumerate(sig_songs)
    }

    fig = go.Figure()
    for song in sig_songs:
        sdata = song_month[song_month["trackName"] == song]
        month_dict = dict(zip(sdata["month_num"].astype(int), sdata["plays"]))
        values = [month_dict.get(m, 0) for m in range(1, 13)]
        fig.add_trace(
            go.Bar(
                x=_MONTH_NAMES,
                y=values,
                name=song,
                marker_color=colour_map[song],
                opacity=0.85,
                showlegend=False,
                hovertemplate=f"{song}<br>%{{x}}: %{{y}} plays<extra></extra>",
            )
        )

    if other_songs:
        other_month = (
            song_month[song_month["trackName"].isin(other_songs)]
            .groupby("month_num")["plays"]
            .sum()
        )
        other_values = [int(other_month.get(m, 0)) for m in range(1, 13)]
        if sum(other_values) > 0:
            fig.add_trace(
                go.Bar(
                    x=_MONTH_NAMES,
                    y=other_values,
                    name="Other",
                    marker_color="rgba(150, 150, 150, 0.5)",
                    opacity=0.85,
                    showlegend=False,
                    hovertemplate="Other<br>%{x}: %{y} plays<extra></extra>",
                )
            )

    fig.update_layout(
        **PLOTLY_LAYOUT,
        barmode="stack",
        showlegend=False,
        height=140,
        margin=dict(l=30, r=10, t=5, b=25),
        xaxis=dict(showgrid=False, tickfont=dict(size=9)),
        yaxis=dict(showgrid=False, showticklabels=False),
    )
    return fig


def _detail_container_style() -> dict:
    """Return standard style dict for detail containers.

    :return: CSS style dict
    """
    return {
        "backgroundColor": DARK_SURFACE,
        "borderRadius": "6px",
        "padding": "10px 14px",
        "margin": "4px 0 8px 0",
        "border": f"1px solid {CARD_BORDER}",
    }
