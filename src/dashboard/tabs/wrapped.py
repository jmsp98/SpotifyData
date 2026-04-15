"""Wrapped tab — Spotify Wrapped-style yearly stats with interactive tables.

Phase 3 redesign:
  - Year selector (CSS-fixed for visibility) + optional compare year
  - Row 1: 6 stat cards (with delta if compare year selected)
  - Row 2: 3 highlight cards (top artist/song/album for year)
  - Row 3: 2 highlight cards (most listened day / most played in a day)
  - Top 10 interactive tables (artists/songs/albums, 3 columns)
    - Click row to expand inline with details
  - Top N artists stacked bar (subdivided by songs)
  - Top songs / albums monthly stacked area charts
  - Listening clock + monthly bars (side by side, 50/50)
  - Seasonal 7x52 heatmap (hover: "Monday 1st Jan")
  - New discoveries: first-year artists, clickable with stacked bar + multi-year chart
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
)

_TOP_N = 10
_TOP_N_ARTISTS_BAR = 15
_STACKED_SONGS_PER_ARTIST = 5
_OTHER_LABEL = "Other"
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
      - Top N artists horizontal stacked bar (subdivided by songs)
      - Top songs monthly stacked area
      - Top albums monthly stacked area
      - Listening clock (polar) + monthly bars (side by side)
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
                                    style={
                                        "backgroundColor": CARD_BG,
                                        "color": WHITE,
                                    },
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
                                    style={
                                        "backgroundColor": CARD_BG,
                                        "color": WHITE,
                                    },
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
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register year selector and interactive table callbacks.

        :param app: Dash app instance
        """
        self._register_year_callback(app)
        self._register_table_expand_callbacks(app)
        self._register_discovery_callback(app)

    # ── Callback registration ────────────────────────────────────────────

    def _register_year_callback(self, app) -> None:
        """Register the main year/compare callback that builds all content.

        :param app: Dash app instance
        """

        @app.callback(
            Output("wrapped-content", "children"),
            [
                Input("wrapped-year", "value"),
                Input("wrapped-compare", "value"),
            ],
        )
        def update_wrapped(year, compare):
            if year is None:
                return html.Div()
            return self._build_year_content(year, compare)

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
                return None  # collapse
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

    def _register_discovery_callback(self, app) -> None:
        """Register callback for clicking a discovered artist.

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

    # ── Year content builder ─────────────────────────────────────────────

    def _build_year_content(self, year: int, compare=None) -> html.Div:
        """Build the full content for a selected year.

        :param year: Selected year
        :param compare: Comparison target (year int, "avg", or None)
        :return: Div with year content
        """
        all_plays = self._data["valid_plays"]
        daily = self._data["listeningpattern_daily"]
        artists_year = self._data["plays_per_artist_year"]
        songs_year = self._data["plays_per_year"]
        albums_year = self._data.get("plays_per_album_year", pd.DataFrame())
        artist_month = self._data.get("plays_per_artist_month", pd.DataFrame())

        year_plays = all_plays[all_plays["year"] == year]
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

        # Row 1 — stat cards (6)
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
                    subtitle=(
                        f"{top_song_artist} - " f"{format_number(top_song_plays)} plays"
                    ),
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
                    subtitle=(f"{most_day_hours:.1f} hours" if most_day_date else ""),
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

        # Top 10 interactive tables (3 columns)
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

        # Top N artists stacked bar
        top_n_artists = year_artists_top.nlargest(_TOP_N_ARTISTS_BAR, "plays")

        # Top songs and albums for area charts
        top_songs_area = year_songs_top.nlargest(10, "plays")
        top_albums_area = (
            year_albums_top.nlargest(10, "plays")
            if not year_albums_top.empty
            else pd.DataFrame()
        )

        # Build children
        children = [
            stat_row,
            highlight_row,
            day_highlight_row,
            create_section_header(f"Top 10 — {year}"),
            tables_section,
            create_section_header(f"Top {_TOP_N_ARTISTS_BAR} Artists"),
            self._build_top_artists_stacked(top_n_artists, year_plays, year),
            create_section_header("Top Songs — Monthly Listening"),
            self._build_monthly_area(top_songs_area, year_plays, "song"),
            create_section_header("Top Albums — Monthly Listening"),
            self._build_monthly_area(top_albums_area, year_plays, "album"),
            create_section_header("Listening Clock & Monthly Bars"),
            self._build_clock_and_monthly(year_plays, year, compare),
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
        """Build 3-column layout of top 10 interactive tables.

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
            "wrapped-expanded-artist",
            "Artists",
            year,
        )
        song_table = self._build_interactive_table(
            songs,
            "trackName",
            "plays",
            "wrapped-song-row",
            "wrapped-expanded-song",
            "Songs",
            year,
            artist_col="artistName",
        )
        album_table = self._build_interactive_table(
            albums,
            "albumName",
            "plays",
            "wrapped-album-row",
            "wrapped-expanded-album",
            "Albums",
            year,
            artist_col="artistName",
        )

        return dbc.Row(
            [
                dbc.Col(artist_table, md=4),
                dbc.Col(song_table, md=4),
                dbc.Col(album_table, md=4),
            ],
            className="g-3",
        )

    def _build_interactive_table(
        self,
        df: pd.DataFrame,
        name_col: str,
        value_col: str,
        row_type: str,
        store_id: str,
        title: str,
        year: int,
        artist_col: str | None = None,
    ) -> html.Div:
        """Build a clickable table of top items.

        :param df: DataFrame with items
        :param name_col: Column for item name
        :param value_col: Column for play count
        :param row_type: Pattern-matching type string
        :param store_id: ID of the expansion tracking store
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
                    html.P(
                        "No data available",
                        style={"color": TEXT_SECONDARY},
                    ),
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
        """Build horizontal stacked bars for top artists subdivided by songs.

        :param top_artists: Top N artists for the year
        :param year_plays: All plays for the year
        :param year: Selected year
        :return: Plotly Graph component
        """
        if top_artists.empty:
            return self._empty_chart()

        top_names = top_artists["artistName"].tolist()

        # Get per-artist per-song play counts for this year
        artist_songs = (
            year_plays[year_plays["artistName"].isin(top_names)]
            .groupby(["artistName", "trackName"])
            .size()
            .reset_index(name="plays")
        )

        all_song_labels: set[str] = set()
        artist_song_map: dict[str, dict[str, int]] = {}
        for artist in top_names:
            a_songs = artist_songs[artist_songs["artistName"] == artist].sort_values(
                "plays", ascending=False
            )
            top_songs = a_songs.head(_STACKED_SONGS_PER_ARTIST)
            other_plays = a_songs.iloc[_STACKED_SONGS_PER_ARTIST:]["plays"].sum()
            song_dict = dict(zip(top_songs["trackName"], top_songs["plays"]))
            if other_plays > 0:
                song_dict[_OTHER_LABEL] = int(other_plays)
            artist_song_map[artist] = song_dict
            all_song_labels.update(song_dict.keys())

        sorted_labels = sorted(all_song_labels - {_OTHER_LABEL})
        colour_map = {
            label: CHART_COLOURS[i % len(CHART_COLOURS)]
            for i, label in enumerate(sorted_labels)
        }
        colour_map[_OTHER_LABEL] = "#555555"

        reversed_names = list(reversed(top_names))
        fig = go.Figure()
        shown_labels: set[str] = set()

        for label in sorted_labels + [_OTHER_LABEL]:
            values = [
                artist_song_map.get(artist, {}).get(label, 0)
                for artist in reversed_names
            ]
            if sum(values) == 0:
                continue

            fig.add_trace(
                go.Bar(
                    x=values,
                    y=reversed_names,
                    orientation="h",
                    name=(label[:30] if label != _OTHER_LABEL else _OTHER_LABEL),
                    marker_color=colour_map[label],
                    showlegend=label not in shown_labels,
                    legendgroup=label,
                    hovertemplate=(
                        f"{label}<br>" "%{y}<br>" "%{x:,} plays<extra></extra>"
                    ),
                )
            )
            shown_labels.add(label)

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(showgrid=False, title=None, ticksuffix="  "),
            legend=dict(
                font=dict(size=9),
                orientation="v",
                yanchor="top",
                y=1,
                xanchor="left",
                x=1.02,
            ),
            height=max(40 * _TOP_N_ARTISTS_BAR, 400),
            margin=dict(l=160, r=200, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_monthly_area(
        self,
        top_items: pd.DataFrame,
        year_plays: pd.DataFrame,
        item_type: str,
    ) -> dcc.Graph:
        """Build monthly stacked area chart for top songs or albums.

        :param top_items: Top N items for the year
        :param year_plays: All plays for the year
        :param item_type: "song" or "album"
        :return: Plotly Graph component
        """
        if top_items.empty:
            return self._empty_chart()

        df = year_plays.copy()
        df["month_num"] = pd.to_datetime(df["timestamp"]).dt.month

        fig = go.Figure()

        if item_type == "song":
            items = list(zip(top_items["artistName"], top_items["trackName"]))
            for i, (artist, track) in enumerate(items):
                monthly = (
                    df[(df["artistName"] == artist) & (df["trackName"] == track)]
                    .groupby("month_num")
                    .size()
                    .reindex(range(1, 13), fill_value=0)
                )
                label = f"{track[:25]} — {artist[:20]}"
                fig.add_trace(
                    go.Scatter(
                        x=_MONTH_NAMES,
                        y=monthly.values,
                        name=label,
                        stackgroup="one",
                        line=dict(
                            width=0.5,
                            color=CHART_COLOURS[i % len(CHART_COLOURS)],
                        ),
                        fillcolor=_rgba(CHART_COLOURS[i % len(CHART_COLOURS)], 0.6),
                        hovertemplate=(
                            f"{track}<br>"
                            f"{artist}<br>"
                            "%{x}: %{y} plays<extra></extra>"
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
                monthly = (
                    df[df["albumName"] == album]
                    .groupby("month_num")
                    .size()
                    .reindex(range(1, 13), fill_value=0)
                )
                label = f"{album[:30]}"
                fig.add_trace(
                    go.Scatter(
                        x=_MONTH_NAMES,
                        y=monthly.values,
                        name=label,
                        stackgroup="one",
                        line=dict(
                            width=0.5,
                            color=CHART_COLOURS[i % len(CHART_COLOURS)],
                        ),
                        fillcolor=_rgba(CHART_COLOURS[i % len(CHART_COLOURS)], 0.6),
                        hovertemplate=(
                            f"{album}<br>" "%{x}: %{y} plays<extra></extra>"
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

    def _build_clock_and_monthly(
        self,
        year_plays: pd.DataFrame,
        year: int,
        compare=None,
    ) -> dbc.Row:
        """Build listening clock (polar) + monthly bars side by side.

        Left: Polar chart comparing selected year vs comparison year.
        Right: Clustered monthly bars (12 months).

        :param year_plays: Plays for the selected year
        :param year: Selected year
        :param compare: Comparison target or None
        :return: Row with two charts
        """
        all_plays = self._data["valid_plays"]

        # ── Hourly data for polar ────────────────────────────────────────
        year_hours = pd.to_datetime(year_plays["timestamp"]).dt.hour
        year_by_hour = (
            year_hours.value_counts().reindex(range(24), fill_value=0).sort_index()
        )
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

        polar_fig = go.Figure()

        # Comparison period (behind, purple)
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
                polar_fig.add_trace(
                    go.Barpolar(
                        r=comp_avg_mins.values,
                        theta=hours_labels,
                        name=comp_label,
                        marker_color=PURPLE,
                        opacity=0.4,
                        hovertemplate=(
                            f"%{{theta}}<br>"
                            f"%{{r:.1f}} min/day"
                            f"<extra>{comp_label}</extra>"
                        ),
                    )
                )

        # Selected year (front, green)
        polar_fig.add_trace(
            go.Barpolar(
                r=year_avg_mins.values,
                theta=hours_labels,
                name=str(year),
                marker_color=GREEN,
                opacity=0.7,
                hovertemplate=(
                    f"%{{theta}}<br>" f"%{{r:.1f}} min/day" f"<extra>{year}</extra>"
                ),
            )
        )

        polar_fig.update_layout(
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
                    period=24,
                ),
            ),
            legend=dict(font=dict(size=11), orientation="h", y=-0.05, x=0.1),
            height=420,
            margin=dict(l=40, r=40, t=30, b=50),
        )

        # ── Monthly bars ────────────────────────────────────────────────
        df = year_plays.copy()
        df["month_num"] = pd.to_datetime(df["timestamp"]).dt.month
        year_monthly = (
            df.groupby("month_num")["msPlayed"]
            .sum()
            .reindex(range(1, 13), fill_value=0)
            / 3600000
        )

        monthly_fig = go.Figure()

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
                monthly_fig.add_trace(
                    go.Bar(
                        x=_MONTH_NAMES,
                        y=comp_monthly.values,
                        name=comp_label,
                        marker_color=PURPLE,
                        opacity=0.7,
                        hovertemplate=(
                            f"%{{x}}<br>"
                            f"%{{y:.1f}} hours"
                            f"<extra>{comp_label}</extra>"
                        ),
                    )
                )

        monthly_fig.add_trace(
            go.Bar(
                x=_MONTH_NAMES,
                y=year_monthly.values,
                name=str(year),
                marker_color=GREEN,
                opacity=0.85,
                hovertemplate=(
                    f"%{{x}}<br>" f"%{{y:.1f}} hours" f"<extra>{year}</extra>"
                ),
            )
        )

        monthly_fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="group",
            xaxis=dict(**AXIS_STYLE, title=None),
            yaxis=dict(**AXIS_STYLE, title="Hours"),
            legend=dict(font=dict(size=11), orientation="h", y=-0.12, x=0.2),
            height=420,
            margin=dict(l=50, r=20, t=30, b=60),
        )

        return dbc.Row(
            [
                dbc.Col(
                    dcc.Graph(
                        figure=polar_fig,
                        config={"displayModeBar": False},
                    ),
                    md=6,
                ),
                dbc.Col(
                    dcc.Graph(
                        figure=monthly_fig,
                        config={"displayModeBar": False},
                    ),
                    md=6,
                ),
            ]
        )

    def _build_seasonal_heatmap(self, year_plays: pd.DataFrame, year: int) -> dcc.Graph:
        """Build 7x52 heatmap grid for the year.

        Hover format: "Monday 1st Jan". Grey cells for dates outside year.
        No legend.

        :param year_plays: Plays for the selected year
        :param year: Selected year
        :return: Plotly Graph component
        """
        # Build full year date range
        start = date(year, 1, 1)
        end = date(year, 12, 31)
        all_dates = pd.date_range(start, end)

        # Daily listening hours
        df = year_plays.copy()
        df["date"] = pd.to_datetime(df["timestamp"]).dt.date
        daily = df.groupby("date")["msPlayed"].sum().reset_index()
        daily["hours"] = daily["msPlayed"] / 3600000
        daily["date"] = pd.to_datetime(daily["date"])
        daily_dict = dict(zip(daily["date"].dt.date, daily["hours"]))

        day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

        # Build week-aligned grid
        # ISO week starts on Monday
        first_monday = start - pd.Timedelta(days=start.weekday())
        last_sunday = end + pd.Timedelta(days=6 - end.weekday())
        grid_dates = pd.date_range(first_monday, last_sunday)

        n_weeks = len(grid_dates) // 7
        z_matrix = []
        hover_text = []

        for d in range(7):  # 0=Mon, 6=Sun
            row = []
            text_row = []
            for w in range(n_weeks):
                dt = grid_dates[w * 7 + d].date()
                if dt.year != year:
                    row.append(None)  # grey cells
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

        # Week labels (use month start markers)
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
            yaxis=dict(
                title=None,
                showgrid=False,
                autorange="reversed",
            ),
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
                    id={
                        "type": "wrapped-discovery-badge",
                        "index": name,
                    },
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
            # Avg streak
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
                "Total Plays", format_number(total_plays), p_d, p_p
            ),
            create_stat_card_with_delta(
                "Unique Artists",
                format_number(unique_artists),
                a_d,
                a_p,
            ),
            create_stat_card_with_delta(
                "Unique Songs", format_number(unique_songs), s_d, s_p
            ),
            create_stat_card_with_delta(
                "Unique Albums",
                format_number(unique_albums),
                al_d,
                al_p,
            ),
            create_stat_card_with_delta("Longest Streak", f"{streak} days", st_d, st_p),
        ]

    def _get_compare_plays(self, all_plays: pd.DataFrame, compare) -> pd.DataFrame:
        """Get the plays DataFrame for the comparison target.

        :param all_plays: Full valid plays DataFrame
        :param compare: Comparison target (year int or "avg")
        :return: Filtered DataFrame
        """
        if compare == "avg":
            return all_plays  # use full dataset, divide by n_years where needed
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
    def _get_top_song(
        songs: pd.DataFrame,
    ) -> tuple[str, str, int]:
        """Get top song track name, artist, and play count.

        :param songs: Songs DataFrame with artistName, trackName, plays
        :return: Tuple of (track_name, artist_name, play_count)
        """
        if songs.empty:
            return ("N/A", "N/A", 0)
        row = songs.nlargest(1, "plays").iloc[0]
        return (
            str(row["trackName"]),
            str(row["artistName"]),
            int(row["plays"]),
        )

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
        date_str = (
            f"{dt.strftime('%A')} " f"{_ordinal(dt.day)} " f"{dt.strftime('%b %Y')}"
        )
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
        return (
            str(row["trackName"]),
            str(row["artistName"]),
            int(row["plays"]),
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
