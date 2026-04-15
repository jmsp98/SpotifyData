"""Wrapped tab — Spotify Wrapped-style yearly stats with interactive tables.

Feedback round fixes:
  - Top artists: Top 10 (not 15), per-artist colours + gradient shades,
    no "Other", no legend, hover = song + plays.
  - Monthly listening → weekly lines (not stacked areas), not stacked.
  - Clock & monthly bars: separate titles, legend top right, polar bars
    visually separated, green LEFT / purple RIGHT.
  - Expandable rows: fully working with detail content.
  - Discovery artist clicks: fully working with stacked bar + multi-year chart.
"""

from datetime import date

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from dash import html, dcc, Input, Output, State, ALL, ctx, no_update
import dash_bootstrap_components as dbc
import dash

from src.dashboard.theme import (
    CHART_COLOURS,
    DARK_SURFACE,
    GREEN,
    PURPLE,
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
    format_hours,
    format_number,
    format_song_label,
    generate_gradient_colours,
)

_TOP_N = 10
_TOP_N_ARTISTS_BAR = 10
_MIN_ALBUM_TRACKS = 5
_MONTH_NAMES = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
]


class WrappedTab:
    """Spotify Wrapped-style yearly breakdown with interactive tables.

    Visualisations (top to bottom):
      - Year / compare year selectors
      - 6 stat cards (with optional delta comparison)
      - 3 highlight cards: top artist / song / album
      - 2 highlight cards: most listened day / most played in a day
      - Top 10 interactive tables (artists / songs / albums in 3 columns)
      - Top 10 artists horizontal stacked bar (per-artist colours)
      - Top songs weekly lines
      - Top albums weekly lines
      - Listening clock (separate section)
      - Monthly bars (separate section)
      - Seasonal 7x52 heatmap
      - New discoveries section
    """

    def __init__(self, data: dict) -> None:
        """Initialise with pipeline data.

        :param data: Dictionary of pipeline outputs
        """
        self._data = data
        self._years = self._get_available_years()

    def get_layout(self) -> html.Div:
        """Build the Wrapped tab shell with year selectors and content area.

        :return: Div containing wrapped tab components
        """
        year_options = [{"label": str(y), "value": y} for y in self._years]
        compare_options = [{"label": "All-time Average", "value": "avg"}] + year_options

        default_year = self._years[-1] if self._years else None

        return html.Div(
            [
                html.H2(
                    "Wrapped",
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
                                    id="wrapped-year",
                                    options=year_options,
                                    value=default_year,
                                    clearable=False,
                                    className="wrapped-dropdown",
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
                                    id="wrapped-compare",
                                    options=compare_options,
                                    value=None,
                                    placeholder="None",
                                    className="wrapped-dropdown",
                                ),
                            ],
                            md=3,
                        ),
                    ],
                    className="mb-4",
                ),
                html.Div(id="wrapped-content"),
                # Hidden stores for expandable rows
                dcc.Store(id="wrapped-expanded-artist", data=None),
                dcc.Store(id="wrapped-expanded-song", data=None),
                dcc.Store(id="wrapped-expanded-album", data=None),
                dcc.Store(id="wrapped-discovery-artist", data=None),
                # Store for current year (used by detail callbacks)
                dcc.Store(id="wrapped-current-year", data=default_year),
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register year selector and interactive table callbacks.

        :param app: Dash app instance
        """
        self._register_year_callback(app)
        self._register_table_expand_callbacks(app)
        self._register_expand_detail_callbacks(app)
        self._register_discovery_callback(app)
        self._register_discovery_detail_callback(app)

    # ── Callback registration ────────────────────────────────────────────

    def _register_year_callback(self, app) -> None:
        """Register the main year/compare callback that builds all content.

        :param app: Dash app instance
        """

        @app.callback(
            [
                Output("wrapped-content", "children"),
                Output("wrapped-current-year", "data"),
            ],
            [
                Input("wrapped-year", "value"),
                Input("wrapped-compare", "value"),
            ],
        )
        def update_wrapped(year, compare):
            if year is None:
                return html.Div(), None
            return self._build_year_content(year, compare), year

    def _register_table_expand_callbacks(self, app) -> None:
        """Register pattern-matching callbacks for expandable table rows.

        :param app: Dash app instance
        """

        @app.callback(
            Output("wrapped-expanded-artist", "data"),
            Input({"type": "wrapped-artist-row", "index": ALL}, "n_clicks"),
            State("wrapped-expanded-artist", "data"),
            prevent_initial_call=True,
        )
        def toggle_artist_row(n_clicks_list, current_expanded):
            if not ctx.triggered_id:
                return no_update
            clicked_idx = ctx.triggered_id["index"]
            if current_expanded == clicked_idx:
                return None
            return clicked_idx

        @app.callback(
            Output("wrapped-expanded-song", "data"),
            Input({"type": "wrapped-song-row", "index": ALL}, "n_clicks"),
            State("wrapped-expanded-song", "data"),
            prevent_initial_call=True,
        )
        def toggle_song_row(n_clicks_list, current_expanded):
            if not ctx.triggered_id:
                return no_update
            clicked_idx = ctx.triggered_id["index"]
            if current_expanded == clicked_idx:
                return None
            return clicked_idx

        @app.callback(
            Output("wrapped-expanded-album", "data"),
            Input({"type": "wrapped-album-row", "index": ALL}, "n_clicks"),
            State("wrapped-expanded-album", "data"),
            prevent_initial_call=True,
        )
        def toggle_album_row(n_clicks_list, current_expanded):
            if not ctx.triggered_id:
                return no_update
            clicked_idx = ctx.triggered_id["index"]
            if current_expanded == clicked_idx:
                return None
            return clicked_idx

    def _register_expand_detail_callbacks(self, app) -> None:
        """Register callbacks that render expanded row detail content.

        :param app: Dash app instance
        """

        @app.callback(
            Output("wrapped-artist-detail", "children"),
            [
                Input("wrapped-expanded-artist", "data"),
                Input("wrapped-current-year", "data"),
            ],
        )
        def render_artist_detail(artist_name, year):
            if not artist_name or not year:
                return html.Div()
            return self._build_artist_detail(artist_name, int(year))

        @app.callback(
            Output("wrapped-song-detail", "children"),
            [
                Input("wrapped-expanded-song", "data"),
                Input("wrapped-current-year", "data"),
            ],
        )
        def render_song_detail(song_key, year):
            if not song_key or not year:
                return html.Div()
            return self._build_song_detail(song_key, int(year))

        @app.callback(
            Output("wrapped-album-detail", "children"),
            [
                Input("wrapped-expanded-album", "data"),
                Input("wrapped-current-year", "data"),
            ],
        )
        def render_album_detail(album_name, year):
            if not album_name or not year:
                return html.Div()
            return self._build_album_detail(album_name, int(year))

    def _register_discovery_callback(self, app) -> None:
        """Register callback for clicking a discovered artist badge.

        :param app: Dash app instance
        """

        @app.callback(
            Output("wrapped-discovery-artist", "data"),
            Input({"type": "wrapped-discovery-badge", "index": ALL}, "n_clicks"),
            State("wrapped-discovery-artist", "data"),
            prevent_initial_call=True,
        )
        def toggle_discovery(n_clicks_list, current):
            if not ctx.triggered_id:
                return no_update
            clicked = ctx.triggered_id["index"]
            if current == clicked:
                return None
            return clicked

    def _register_discovery_detail_callback(self, app) -> None:
        """Register callback that renders discovery artist detail.

        :param app: Dash app instance
        """

        @app.callback(
            Output("wrapped-discovery-detail", "children"),
            [
                Input("wrapped-discovery-artist", "data"),
                Input("wrapped-current-year", "data"),
            ],
        )
        def render_discovery_detail(artist_name, year):
            if not artist_name or not year:
                return html.Div()
            return self._build_discovery_detail(artist_name, int(year))

    # ── Expanded row detail builders ─────────────────────────────────────

    def _build_artist_detail(self, artist_name: str, year: int) -> html.Div:
        """Build expanded detail for an artist: top 3 songs, monthly mini chart,
        most played day.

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

        # Monthly mini chart
        year_plays_ts = year_plays.copy()
        year_plays_ts["month_num"] = pd.to_datetime(year_plays_ts["timestamp"]).dt.month
        monthly = (
            year_plays_ts.groupby("month_num")
            .size()
            .reindex(range(1, 13), fill_value=0)
        )

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=_MONTH_NAMES,
                y=monthly.values,
                marker_color=GREEN,
                opacity=0.7,
                hovertemplate="%{x}: %{y} plays<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            showlegend=False,
            height=120,
            margin=dict(l=30, r=10, t=5, b=25),
            xaxis=dict(showgrid=False, tickfont=dict(size=9)),
            yaxis=dict(showgrid=False, showticklabels=False),
        )

        # Most played day
        year_plays_ts["play_date"] = pd.to_datetime(year_plays_ts["timestamp"]).dt.date
        day_counts = year_plays_ts.groupby("play_date").size()
        if not day_counts.empty:
            best_day = day_counts.idxmax()
            best_day_str = f"{best_day.strftime('%d %b %Y')} — {day_counts.max()} plays"
        else:
            best_day_str = "N/A"

        return html.Div(
            [
                html.P(
                    f"Top songs for {artist_name}:",
                    style={
                        "color": GREEN,
                        "fontSize": "12px",
                        "fontWeight": "600",
                        "margin": "0 0 4px 0",
                    },
                ),
                html.Ul(
                    song_items, style={"margin": "0 0 8px 0", "paddingLeft": "16px"}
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
        """Build expanded detail for a song: monthly mini chart, most played day.

        :param song_key: Track name (used as key)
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

        # Monthly mini chart
        df = year_plays.copy()
        df["month_num"] = pd.to_datetime(df["timestamp"]).dt.month
        monthly = df.groupby("month_num").size().reindex(range(1, 13), fill_value=0)

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=_MONTH_NAMES,
                y=monthly.values,
                marker_color=GREEN,
                opacity=0.7,
                hovertemplate="%{x}: %{y} plays<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            showlegend=False,
            height=120,
            margin=dict(l=30, r=10, t=5, b=25),
            xaxis=dict(showgrid=False, tickfont=dict(size=9)),
            yaxis=dict(showgrid=False, showticklabels=False),
        )

        # Most played day
        df["play_date"] = pd.to_datetime(df["timestamp"]).dt.date
        day_counts = df.groupby("play_date").size()
        if not day_counts.empty:
            best_day = day_counts.idxmax()
            best_day_str = f"{best_day.strftime('%d %b %Y')} — {day_counts.max()} plays"
        else:
            best_day_str = "N/A"

        # Artist info
        artist = (
            year_plays["artistName"].mode().iloc[0] if not year_plays.empty else "N/A"
        )
        total = len(year_plays)

        return html.Div(
            [
                html.P(
                    f"{song_key} by {artist} — {total} plays in {year}",
                    style={
                        "color": GREEN,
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

    def _build_album_detail(self, album_name: str, year: int) -> html.Div:
        """Build expanded detail for an album: top 3 songs, monthly mini chart.

        :param album_name: Album name
        :param year: Selected year
        :return: Div with detail content
        """
        all_plays = self._data["valid_plays"]
        year_plays = all_plays[
            (all_plays["year"] == year) & (all_plays["albumName"] == album_name)
        ]

        if year_plays.empty:
            return html.Div(
                html.P(
                    f"No data for {album_name} in {year}",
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
                f"{row['trackName']} — {row['artistName']} — {row['plays']} plays",
                style={"color": WHITE, "fontSize": "12px"},
            )
            for _, row in top_songs.iterrows()
        ]

        # Monthly mini chart
        df = year_plays.copy()
        df["month_num"] = pd.to_datetime(df["timestamp"]).dt.month
        monthly = df.groupby("month_num").size().reindex(range(1, 13), fill_value=0)

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=_MONTH_NAMES,
                y=monthly.values,
                marker_color=GREEN,
                opacity=0.7,
                hovertemplate="%{x}: %{y} plays<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            showlegend=False,
            height=120,
            margin=dict(l=30, r=10, t=5, b=25),
            xaxis=dict(showgrid=False, tickfont=dict(size=9)),
            yaxis=dict(showgrid=False, showticklabels=False),
        )

        return html.Div(
            [
                html.P(
                    f"Top songs from {album_name}:",
                    style={
                        "color": GREEN,
                        "fontSize": "12px",
                        "fontWeight": "600",
                        "margin": "0 0 4px 0",
                    },
                ),
                html.Ul(
                    song_items, style={"margin": "0 0 8px 0", "paddingLeft": "16px"}
                ),
                dcc.Graph(figure=fig, config={"displayModeBar": False}),
            ],
            style=_detail_container_style(),
        )

    def _build_discovery_detail(self, artist_name: str, year: int) -> html.Div:
        """Build detail view for a discovered artist: stacked bar of songs + multi-year chart.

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

        # Song breakdown for discovery year
        year_plays = artist_plays[artist_plays["year"] == year]
        song_counts = (
            year_plays.groupby("trackName")
            .size()
            .reset_index(name="plays")
            .sort_values("plays", ascending=False)
        )

        songs_fig = go.Figure()
        n_songs = len(song_counts)
        shades = generate_gradient_colours(GREEN, max(n_songs, 1))
        for j, (_, row) in enumerate(song_counts.iterrows()):
            songs_fig.add_trace(
                go.Bar(
                    x=[row["plays"]],
                    y=[artist_name],
                    orientation="h",
                    marker_color=shades[j % len(shades)],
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
            margin=dict(l=120, r=10, t=5, b=5),
            xaxis=dict(**AXIS_STYLE, title=None),
            yaxis=dict(showgrid=False, title=None),
        )

        # Multi-year line chart
        yearly = (
            artist_plays.groupby("year")
            .size()
            .reset_index(name="plays")
            .sort_values("year")
        )
        yearly_fig = go.Figure()
        yearly_fig.add_trace(
            go.Scatter(
                x=yearly["year"],
                y=yearly["plays"],
                mode="lines+markers",
                line=dict(color=GREEN, width=2),
                marker=dict(size=6, color=GREEN),
                hovertemplate="%{x}: %{y} plays<extra></extra>",
            )
        )
        yearly_fig.update_layout(
            **PLOTLY_LAYOUT,
            showlegend=False,
            height=160,
            margin=dict(l=40, r=10, t=5, b=30),
            xaxis=dict(**AXIS_STYLE, title=None, dtick=1),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
        )

        total_plays = len(artist_plays)
        return html.Div(
            [
                html.P(
                    f"{artist_name} — {total_plays} total plays",
                    style={
                        "color": GREEN,
                        "fontSize": "13px",
                        "fontWeight": "600",
                        "margin": "8px 0 4px 0",
                    },
                ),
                html.P(
                    f"Songs in {year}:",
                    style={
                        "color": TEXT_SECONDARY,
                        "fontSize": "12px",
                        "margin": "0 0 4px 0",
                    },
                ),
                dcc.Graph(figure=songs_fig, config={"displayModeBar": False}),
                html.P(
                    "Plays by year:",
                    style={
                        "color": TEXT_SECONDARY,
                        "fontSize": "12px",
                        "margin": "8px 0 4px 0",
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

        year_plays = all_plays[all_plays["year"] == year]
        year_expanded = expanded[expanded["year"] == year]
        year_daily = self._get_year_daily(daily, year)

        # Summary stats
        total_ms = year_plays["msPlayed"].sum()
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

        # Row 2 — top highlights
        year_artists_top = artists_year[artists_year["year"] == year]
        year_songs_top = songs_year[songs_year["year"] == year]
        year_albums_top = (
            albums_year[albums_year["year"] == year]
            if not albums_year.empty
            else pd.DataFrame()
        )

        top_artist_name, top_artist_plays = self._get_top_item(
            year_artists_top, "artistName", "plays"
        )
        top_song_track, top_song_artist, top_song_plays = self._get_top_song(
            year_songs_top
        )
        top_album_name, top_album_plays = self._get_top_item(
            year_albums_top, "albumName", "plays"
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
                    subtitle=f"{format_number(top_album_plays)} plays",
                ),
            ]
        )

        # Row 3 — day highlights
        most_day_date, most_day_hours = self._find_most_listened_day(year_daily)
        most_played_song, most_played_artist, most_played_count = (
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
                        f"{most_played_artist} - {most_played_count} plays"
                        if most_played_song
                        else ""
                    ),
                ),
            ]
        )

        # Top 10 interactive tables
        top10_artists = year_artists_top.nlargest(_TOP_N, "plays")
        top10_songs = year_songs_top.nlargest(_TOP_N, "plays")
        top10_albums = (
            year_albums_top.nlargest(_TOP_N, "plays")
            if not year_albums_top.empty
            else pd.DataFrame()
        )

        tables_section = self._build_top10_tables(
            top10_artists, top10_songs, top10_albums, year
        )

        # Top 10 artists stacked bar (using expanded DF)
        top_n_artists_expanded = (
            year_expanded.groupby("artistName")
            .size()
            .reset_index(name="plays")
            .nlargest(_TOP_N_ARTISTS_BAR, "plays")
        )

        # Top songs and albums for weekly line charts
        top_songs_lines = year_songs_top.nlargest(10, "plays")
        top_albums_lines = (
            year_albums_top.nlargest(10, "plays")
            if not year_albums_top.empty
            else pd.DataFrame()
        )

        children = [
            stat_row,
            highlight_row,
            day_highlight_row,
            create_section_header(f"Top 10 — {year}"),
            tables_section,
            create_section_header(f"Top {_TOP_N_ARTISTS_BAR} Artists"),
            self._build_top_artists_stacked(
                top_n_artists_expanded, year_expanded, year
            ),
            create_section_header("Top Songs — Weekly Listening"),
            self._build_weekly_lines(top_songs_lines, year_plays, "song"),
            create_section_header("Top Albums — Weekly Listening"),
            self._build_weekly_lines(top_albums_lines, year_plays, "album"),
            create_section_header("Listening Clock"),
            self._build_listening_clock(year_plays, year, compare),
            create_section_header("Monthly Listening"),
            self._build_monthly_bars(year_plays, year, compare),
            create_section_header("Seasonal Listening Pattern"),
            self._build_seasonal_heatmap(year_plays, year),
            create_section_header(f"New Discoveries — {year}"),
            self._build_discoveries_section(all_plays, year),
        ]

        return html.Div(children)

    # ── Top 10 interactive tables ────────────────────────────────────────

    def _build_top10_tables(
        self,
        artists: pd.DataFrame,
        songs: pd.DataFrame,
        albums: pd.DataFrame,
        year: int,
    ) -> dbc.Row:
        """Build 3-column layout of top 10 interactive tables with detail areas.

        :param artists: Top 10 artists DataFrame
        :param songs: Top 10 songs DataFrame
        :param albums: Top 10 albums DataFrame
        :param year: Selected year
        :return: Row with three table columns
        """
        artist_table = self._build_interactive_table(
            artists,
            "artistName",
            "plays",
            "wrapped-artist-row",
            "Artists",
            year,
        )
        song_table = self._build_interactive_table(
            songs,
            "trackName",
            "plays",
            "wrapped-song-row",
            "Songs",
            year,
            artist_col="artistName",
        )
        album_table = self._build_interactive_table(
            albums,
            "albumName",
            "plays",
            "wrapped-album-row",
            "Albums",
            year,
            artist_col="artistName",
        )

        return html.Div(
            [
                dbc.Row(
                    [
                        dbc.Col(artist_table, md=4),
                        dbc.Col(song_table, md=4),
                        dbc.Col(album_table, md=4),
                    ],
                    className="g-3",
                ),
                # Detail areas below the tables
                html.Div(id="wrapped-artist-detail", style={"marginTop": "8px"}),
                html.Div(id="wrapped-song-detail", style={"marginTop": "8px"}),
                html.Div(id="wrapped-album-detail", style={"marginTop": "8px"}),
            ]
        )

    def _build_interactive_table(
        self,
        df: pd.DataFrame,
        name_col: str,
        value_col: str,
        row_type: str,
        title: str,
        year: int,
        artist_col: str | None = None,
    ) -> html.Div:
        """Build a clickable table of top items.

        :param df: DataFrame with items
        :param name_col: Column for item name
        :param value_col: Column for play count
        :param row_type: Pattern-matching type string
        :param title: Table title
        :param year: Selected year
        :param artist_col: Optional column for artist name subtitle
        :return: Div with table
        """
        if df.empty:
            return html.Div(
                [
                    html.H5(
                        title,
                        style={
                            "color": WHITE,
                            "fontSize": "14px",
                            "fontWeight": "600",
                            "marginBottom": "8px",
                        },
                    ),
                    html.P("No data available", style={"color": TEXT_SECONDARY}),
                ],
                style={
                    "backgroundColor": CARD_BG,
                    "borderRadius": "8px",
                    "padding": "12px",
                    "border": f"1px solid {CARD_BORDER}",
                },
            )

        rows = []
        for i, (_, row) in enumerate(df.iterrows()):
            name = str(row[name_col])
            plays = int(row[value_col])
            subtitle = (
                str(row[artist_col]) if artist_col and artist_col in row.index else None
            )

            row_children = [
                html.Div(
                    [
                        html.Span(
                            f"{i + 1}.",
                            style={
                                "color": GREEN,
                                "fontWeight": "700",
                                "marginRight": "8px",
                                "fontSize": "13px",
                                "minWidth": "20px",
                            },
                        ),
                        html.Div(
                            [
                                html.Div(
                                    name,
                                    style={
                                        "color": WHITE,
                                        "fontSize": "13px",
                                        "fontWeight": "500",
                                        "whiteSpace": "nowrap",
                                        "overflow": "hidden",
                                        "textOverflow": "ellipsis",
                                        "maxWidth": "180px",
                                    },
                                ),
                            ]
                            + (
                                [
                                    html.Div(
                                        subtitle,
                                        style={
                                            "color": TEXT_SECONDARY,
                                            "fontSize": "11px",
                                            "whiteSpace": "nowrap",
                                            "overflow": "hidden",
                                            "textOverflow": "ellipsis",
                                            "maxWidth": "180px",
                                        },
                                    )
                                ]
                                if subtitle
                                else []
                            ),
                            style={"flex": "1", "minWidth": "0"},
                        ),
                        html.Span(
                            format_number(plays),
                            style={
                                "color": TEXT_SECONDARY,
                                "fontSize": "12px",
                                "marginLeft": "auto",
                                "whiteSpace": "nowrap",
                            },
                        ),
                    ],
                    style={
                        "display": "flex",
                        "alignItems": "center",
                        "padding": "6px 0",
                    },
                )
            ]

            rows.append(
                html.Div(
                    row_children,
                    id={"type": row_type, "index": name},
                    n_clicks=0,
                    style={
                        "cursor": "pointer",
                        "borderBottom": f"1px solid {CARD_BORDER}",
                        "padding": "4px 8px",
                    },
                )
            )

        return html.Div(
            [
                html.H5(
                    title,
                    style={
                        "color": WHITE,
                        "fontSize": "14px",
                        "fontWeight": "600",
                        "marginBottom": "8px",
                    },
                ),
                html.Div(rows),
            ],
            style={
                "backgroundColor": CARD_BG,
                "borderRadius": "8px",
                "padding": "12px",
                "border": f"1px solid {CARD_BORDER}",
            },
        )

    # ── Chart builders ───────────────────────────────────────────────────

    def _build_top_artists_stacked(
        self,
        top_artists: pd.DataFrame,
        year_plays: pd.DataFrame,
        year: int,
    ) -> dcc.Graph:
        """Build top 10 artists with per-artist colours and gradient shades for songs.

        No "Other", no legend. Hover = song + plays.

        :param top_artists: Top N artists for the year (from expanded DF)
        :param year_plays: All expanded plays for the year
        :param year: Selected year
        :return: Plotly Graph component
        """
        if top_artists.empty:
            return self._empty_chart()

        top_names = top_artists["artistName"].tolist()

        # Get per-artist per-song play counts
        artist_songs = (
            year_plays[year_plays["artistName"].isin(top_names)]
            .groupby(["artistName", "trackName"])
            .size()
            .reset_index(name="plays")
        )

        # Assign unique colour per artist
        artist_colours = {
            name: CHART_COLOURS[i % len(CHART_COLOURS)]
            for i, name in enumerate(top_names)
        }

        reversed_names = list(reversed(top_names))
        fig = go.Figure()

        for artist in reversed_names:
            a_songs = artist_songs[artist_songs["artistName"] == artist].sort_values(
                "plays", ascending=False
            )

            if a_songs.empty:
                continue

            base_colour = artist_colours[artist]
            n_songs = len(a_songs)
            shades = generate_gradient_colours(base_colour, n_songs)

            for j, (_, song_row) in enumerate(a_songs.iterrows()):
                track = str(song_row["trackName"])
                plays = int(song_row["plays"])

                fig.add_trace(
                    go.Bar(
                        x=[plays],
                        y=[artist],
                        orientation="h",
                        marker_color=shades[j],
                        opacity=0.85,
                        showlegend=False,
                        hovertemplate=f"{track}<br>%{{x:,}} plays<extra></extra>",
                    )
                )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(showgrid=False, title=None, ticksuffix="  "),
            showlegend=False,
            height=max(40 * _TOP_N_ARTISTS_BAR, 400),
            margin=dict(l=160, r=20, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_weekly_lines(
        self,
        top_items: pd.DataFrame,
        year_plays: pd.DataFrame,
        item_type: str,
    ) -> dcc.Graph:
        """Build weekly line chart (not stacked, not areas) for top songs or albums.

        :param top_items: Top N items for the year
        :param year_plays: All plays for the year
        :param item_type: "song" or "album"
        :return: Plotly Graph component
        """
        if top_items.empty:
            return self._empty_chart()

        df = year_plays.copy()
        df["timestamp_dt"] = pd.to_datetime(df["timestamp"])
        df["week"] = df["timestamp_dt"].dt.isocalendar().week.astype(int)
        # Use date of Monday of each week for x-axis
        df["week_start"] = df["timestamp_dt"] - pd.to_timedelta(
            df["timestamp_dt"].dt.dayofweek, unit="D"
        )
        df["week_start"] = df["week_start"].dt.date

        fig = go.Figure()

        if item_type == "song":
            items = list(zip(top_items["artistName"], top_items["trackName"]))
            for i, (artist, track) in enumerate(items):
                weekly = (
                    df[(df["artistName"] == artist) & (df["trackName"] == track)]
                    .groupby("week_start")
                    .size()
                    .reset_index(name="plays")
                    .sort_values("week_start")
                )
                label = f"{track[:30]} — {artist[:20]}"
                colour = CHART_COLOURS[i % len(CHART_COLOURS)]
                fig.add_trace(
                    go.Scatter(
                        x=weekly["week_start"],
                        y=weekly["plays"],
                        name=label,
                        mode="lines",
                        line=dict(width=2, color=colour),
                        hovertemplate=(
                            f"{track}<br>{artist}<br>"
                            "Week of %{x}: %{y} plays<extra></extra>"
                        ),
                    )
                )
        else:
            items = list(
                zip(
                    top_items["albumName"],
                    top_items.get("artistName", [""] * len(top_items)),
                )
            )
            for i, (album, artist) in enumerate(items):
                weekly = (
                    df[df["albumName"] == album]
                    .groupby("week_start")
                    .size()
                    .reset_index(name="plays")
                    .sort_values("week_start")
                )
                label = f"{album[:30]}"
                colour = CHART_COLOURS[i % len(CHART_COLOURS)]
                fig.add_trace(
                    go.Scatter(
                        x=weekly["week_start"],
                        y=weekly["plays"],
                        name=label,
                        mode="lines",
                        line=dict(width=2, color=colour),
                        hovertemplate=(
                            f"{album}<br>" "Week of %{x}: %{y} plays<extra></extra>"
                        ),
                    )
                )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            legend=dict(font=dict(size=9), orientation="v", x=1.02, y=1),
            height=320,
            margin=dict(l=50, r=180, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_listening_clock(
        self,
        year_plays: pd.DataFrame,
        year: int,
        compare=None,
    ) -> dcc.Graph:
        """Build listening clock as polar chart with visually separated bars.

        Legend in top right.

        :param year_plays: Plays for the selected year
        :param year: Selected year
        :param compare: Comparison target or None
        :return: Plotly Graph component
        """
        all_plays = self._data["valid_plays"]

        # Hourly data for selected year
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
        year_theta = [h * 15 + 3 for h in range(24)]
        comp_theta = [h * 15 - 3 for h in range(24)]

        fig = go.Figure()

        # Comparison period behind (purple)
        if compare is not None:
            comp_plays = self._get_compare_plays(all_plays, compare)
            if not comp_plays.empty:
                n_days_comp = max(
                    pd.to_datetime(comp_plays["timestamp"]).dt.date.nunique(),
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
                comp_label = str(compare) if compare != "avg" else "All-Time Avg"
                fig.add_trace(
                    go.Barpolar(
                        r=comp_avg_mins.values,
                        theta=comp_theta,
                        width=[5] * 24,
                        name=comp_label,
                        marker_color=PURPLE,
                        opacity=0.5,
                        hovertemplate=(
                            "%{customdata}<br>"
                            "%{r:.1f} min/day"
                            f"<extra>{comp_label}</extra>"
                        ),
                        customdata=hours_labels,
                    )
                )

        # Selected year (front, green)
        fig.add_trace(
            go.Barpolar(
                r=year_avg_mins.values,
                theta=year_theta,
                width=[5] * 24,
                name=str(year),
                marker_color=GREEN,
                opacity=0.75,
                hovertemplate=(
                    "%{customdata}<br>" "%{r:.1f} min/day" f"<extra>{year}</extra>"
                ),
                customdata=hours_labels,
            )
        )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            polar=dict(
                bgcolor=DARK_SURFACE,
                radialaxis=dict(
                    showticklabels=True,
                    tickfont=dict(color=TEXT_SECONDARY, size=9),
                    gridcolor="#333333",
                ),
                angularaxis=dict(
                    tickfont=dict(color=WHITE, size=10),
                    gridcolor="#333333",
                    direction="clockwise",
                    period=360,
                    tickmode="array",
                    tickvals=[h * 15 for h in range(24)],
                    ticktext=hours_labels,
                ),
            ),
            barmode="overlay",
            legend=dict(
                font=dict(size=11),
                orientation="v",
                yanchor="top",
                y=1.0,
                xanchor="right",
                x=1.0,
            ),
            height=420,
            margin=dict(l=40, r=40, t=30, b=50),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_monthly_bars(
        self,
        year_plays: pd.DataFrame,
        year: int,
        compare=None,
    ) -> dcc.Graph:
        """Build monthly clustered bar chart. Green LEFT, purple RIGHT.

        Legend in top right.

        :param year_plays: Plays for the selected year
        :param year: Selected year
        :param compare: Comparison target or None
        :return: Plotly Graph component
        """
        all_plays = self._data["valid_plays"]

        df = year_plays.copy()
        df["month_num"] = pd.to_datetime(df["timestamp"]).dt.month
        year_monthly = (
            df.groupby("month_num")["msPlayed"]
            .sum()
            .reindex(range(1, 13), fill_value=0)
            / 3600000
        )

        fig = go.Figure()

        # Green LEFT (year first)
        fig.add_trace(
            go.Bar(
                x=_MONTH_NAMES,
                y=year_monthly.values,
                name=str(year),
                marker_color=GREEN,
                opacity=0.85,
                hovertemplate=f"%{{x}}<br>%{{y:.1f}} hours<extra>{year}</extra>",
            )
        )

        # Purple RIGHT (compare second)
        if compare is not None:
            comp_plays = self._get_compare_plays(all_plays, compare)
            if not comp_plays.empty:
                comp_df = comp_plays.copy()
                comp_df["month_num"] = pd.to_datetime(comp_df["timestamp"]).dt.month
                comp_monthly = (
                    comp_df.groupby("month_num")["msPlayed"]
                    .sum()
                    .reindex(range(1, 13), fill_value=0)
                    / 3600000
                )
                comp_label = str(compare) if compare != "avg" else "All-Time Avg"
                fig.add_trace(
                    go.Bar(
                        x=_MONTH_NAMES,
                        y=comp_monthly.values,
                        name=comp_label,
                        marker_color=PURPLE,
                        opacity=0.7,
                        hovertemplate=(
                            f"%{{x}}<br>%{{y:.1f}} hours<extra>{comp_label}</extra>"
                        ),
                    )
                )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="group",
            xaxis=dict(**AXIS_STYLE, title=None),
            yaxis=dict(**AXIS_STYLE, title="Hours"),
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
                        f"{dt.strftime('%b')}<br>"
                        f"{hours:.1f} hours"
                    )
            z_matrix.append(row)
            hover_text.append(text_row)

        week_labels = []
        for w in range(n_weeks):
            dt = grid_dates[w * 7].date()
            if dt.day <= 7 and dt.year == year:
                week_labels.append(dt.strftime("%b"))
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
                    [0.25, "rgba(29, 185, 84, 0.25)"],
                    [0.5, "rgba(29, 185, 84, 0.5)"],
                    [0.75, "rgba(29, 185, 84, 0.75)"],
                    [1, GREEN],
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
        self, all_plays: pd.DataFrame, year: int
    ) -> html.Div:
        """Build new discoveries section with clickable artist badges.

        :param all_plays: Full valid plays DataFrame
        :param year: Selected year
        :return: Div with discovery badges and detail area
        """
        new_artists = self._find_new_discoveries(all_plays, year)

        if not new_artists:
            return html.P(
                "No new discoveries this year.",
                style={"color": TEXT_SECONDARY},
            )

        badges = []
        for name in new_artists[:30]:
            badges.append(
                html.Span(
                    name,
                    id={"type": "wrapped-discovery-badge", "index": name},
                    n_clicks=0,
                    style={
                        "display": "inline-block",
                        "padding": "5px 12px",
                        "margin": "3px",
                        "backgroundColor": CARD_BG,
                        "border": f"1px solid {CARD_BORDER}",
                        "borderRadius": "16px",
                        "color": WHITE,
                        "fontSize": "12px",
                        "cursor": "pointer",
                    },
                )
            )

        return html.Div(
            [
                html.Div(badges, style={"marginBottom": "12px"}),
                html.Div(id="wrapped-discovery-detail"),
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
        daily = self._data["listeningpattern_daily"]

        if compare == "avg":
            years = sorted(all_plays["year"].unique())
            n_years = max(len(years), 1)
            comp_hours = all_plays["msPlayed"].sum() / 3600000 / n_years
            comp_plays = len(all_plays) / n_years
            comp_artists = all_plays.groupby("year")["artistName"].nunique().mean()
            comp_songs = (
                all_plays.groupby("year")
                .apply(
                    lambda g: g[["artistName", "trackName"]].drop_duplicates().shape[0]
                )
                .mean()
            )
            comp_albums = (
                all_plays.groupby("year")
                .apply(
                    lambda g: g["albumName"]
                    .dropna()
                    .loc[g["albumName"] != ""]
                    .nunique()
                )
                .mean()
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
            comp_hours = comp_plays_df["msPlayed"].sum() / 3600000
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
                return "+100%", True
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
        all_plays = self._data.get("valid_plays")
        if all_plays is None or "year" not in all_plays.columns:
            return []
        return sorted(all_plays["year"].unique().tolist())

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
        albums = plays["albumName"].dropna()
        albums = albums[albums != ""]
        return albums.nunique()

    @staticmethod
    def _get_top_item(
        df: pd.DataFrame, name_col: str, value_col: str
    ) -> tuple[str, int]:
        """Get the name and play count of the top item.

        :param df: DataFrame with name and value columns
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

        :param songs: Songs DataFrame with artistName, trackName, plays
        :return: Tuple of (track_name, artist_name, play_count)
        """
        if songs.empty:
            return ("N/A", "N/A", 0)
        row = songs.nlargest(1, "plays").iloc[0]
        return (str(row["trackName"]), str(row["artistName"]), int(row["plays"]))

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
        date_str = f"{dt.strftime('%A')} {_ordinal(dt.day)} {dt.strftime('%b %Y')}"
        return date_str, float(row["hours_listened"])

    @staticmethod
    def _find_most_played_in_a_day(
        year_plays: pd.DataFrame,
    ) -> tuple[str | None, str | None, int]:
        """Find the song played most times in a single day.

        :param year_plays: Plays DataFrame for one year
        :return: (track_name, artist_name, count) or (None, None, 0)
        """
        if year_plays.empty:
            return None, None, 0

        df = year_plays.copy()
        df["play_date"] = pd.to_datetime(df["timestamp"]).dt.date
        day_song = (
            df.groupby(["play_date", "trackName", "artistName"])
            .size()
            .reset_index(name="plays")
        )
        if day_song.empty:
            return None, None, 0
        idx = day_song["plays"].idxmax()
        row = day_song.loc[idx]
        return (str(row["trackName"]), str(row["artistName"]), int(row["plays"]))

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
    def _find_new_discoveries(all_plays: pd.DataFrame, year: int) -> list[str]:
        """Find artists first listened to in a given year, sorted by plays.

        :param all_plays: Full valid plays DataFrame
        :param year: Year to check
        :return: List of newly discovered artist names
        """
        first_year = all_plays.groupby("artistName")["year"].min()
        new = first_year[first_year == year].index.tolist()

        year_plays = all_plays[all_plays["year"] == year]
        counts = (
            year_plays[year_plays["artistName"].isin(new)].groupby("artistName").size()
        )
        return counts.sort_values(ascending=False).index.tolist()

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


def _rgba(hex_colour: str, alpha: float) -> str:
    """Convert a hex colour to an rgba string.

    :param hex_colour: Hex colour string (e.g. "#1DB954")
    :param alpha: Alpha value (0-1)
    :return: rgba string
    """
    hex_colour = hex_colour.lstrip("#")
    r = int(hex_colour[:2], 16)
    g = int(hex_colour[2:4], 16)
    b = int(hex_colour[4:6], 16)
    return f"rgba({r}, {g}, {b}, {alpha})"


def _detail_container_style() -> dict:
    """Return standard style dict for expanded detail containers.

    :return: CSS style dict
    """
    return {
        "backgroundColor": DARK_SURFACE,
        "borderRadius": "6px",
        "padding": "10px 14px",
        "margin": "4px 0 8px 0",
        "border": f"1px solid {CARD_BORDER}",
    }
