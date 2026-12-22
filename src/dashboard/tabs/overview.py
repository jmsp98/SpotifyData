"""Overview tab — period summary stats, listening patterns, and interactive details.

Sections (top to bottom):
  - Compact summary statistics
  - Highlights and imported-history milestones
  - Listening over time and top-20 rankings with interactive details
  - Daily and weekly listening behaviour
"""

import json
from datetime import datetime, timedelta, timezone
from typing import Callable
from uuid import uuid4

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from dash import html, dcc, Input, Output, State, ALL, ctx, no_update
import dash_bootstrap_components as dbc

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
    artist_other_threshold,
    create_stat_card,
    create_stat_cards_row,
    create_section_header,
    create_ranked_table,
    format_hours,
    format_number,
    rank_top_artists,
    rank_top_songs,
    rank_top_albums,
)
from src.pipeline.listening_analytics import calculate_listening_streak
from src.pipeline.hourly import allocate_hourly_utc, average_hourly_utc
from src.pipeline.period import select_period, select_period_records
from src.dashboard.milestones import milestone_section

_TOP_N = 20
_MIN_ALBUM_TRACKS = 5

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
    "maxWidth": "100%",
    "whiteSpace": "normal",
    "overflowWrap": "anywhere",
}

_BTN_ACTIVE_STYLE: dict = {
    **_BTN_BASE_STYLE,
    "backgroundColor": ACCENT,
    "color": BLACK,
    "border": f"1px solid {ACCENT}",
}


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


class OverviewTab:
    """Render summary statistics, tables and detail panels for a period."""

    def __init__(
        self,
        data: dict,
        all_time: dict | None = None,
        *,
        period_provider: Callable[..., dict] | None = None,
    ) -> None:
        """Initialise with pipeline data.

        :param data: Dictionary of pipeline outputs
        :param all_time: All-time outputs for comparison, or None for all-time view
        :param period_provider: Optional shared period data provider
        """
        self._data = data
        self._all_time = all_time
        self._period_provider = period_provider

    def get_shell(self) -> html.Div:
        """Return a lazy container populated using the browser's period selection."""
        return html.Div(
            [
                dcc.Store(id="overview-selected-artist", data=None),
                dcc.Store(id="overview-selected-song", data=None),
                dcc.Store(id="overview-selected-album", data=None),
                html.Div(id="overview-content"),
            ]
        )

    def _selected_tab(self, period, year, start_date, end_date):
        """Build a request-local view of the selected UTC record-end dates."""
        if self._period_provider is None:
            selected = select_period(
                self._data, period, year=year, start_date=start_date, end_date=end_date
            )
        else:
            selected = self._period_provider(
                period, year=year, start_date=start_date, end_date=end_date
            )
        return OverviewTab(selected, self._data if period != "all" else None)

    def get_layout(
        self,
        selected_artist: str | None = None,
        selected_song: str | None = None,
        selected_album: str | None = None,
        period_selection: tuple | None = None,
    ) -> html.Div:
        """Build the complete Overview tab layout.

        :param selected_artist: Selected artist identity, if any
        :param selected_song: Selected song identity, if any
        :param selected_album: Selected album identity, if any
        :param period_selection: Period controls used to build this layout
        :return: Div containing all overview components
        """
        summary = self._data["play_summary"]
        daily = self._data["listeningpattern_daily"]
        artists = self._data["plays_per_artist"]
        songs = self._data["plays_per_song"]
        albums = self._data.get("plays_per_album", pd.DataFrame())
        all_plays = self._data["valid_plays"]
        expanded = self._data["expanded_valid_plays"]

        total_hours = float(summary.iloc[0]["total_time_hours"])
        total_plays = int(summary.iloc[0]["total_plays"])
        unique_artists = int(summary.iloc[0]["unique_artists"])
        unique_songs = int(summary.iloc[0]["unique_songs"])
        unique_albums = self._count_unique_albums(all_plays)
        streak = calculate_listening_streak(daily)

        # Compact coverage panel, using the existing summary card values.
        stat_cards = dbc.Row(
            [
                dbc.Col(card, xs=6, md=4, xl=2)
                for card in [
                    create_stat_card(
                        "Total Listening", format_hours(total_hours), highlight=True
                    ),
                    create_stat_card("Total Plays", format_number(total_plays)),
                    create_stat_card("Unique Artists", format_number(unique_artists)),
                    create_stat_card("Unique Songs", format_number(unique_songs)),
                    create_stat_card("Unique Albums", format_number(unique_albums)),
                    create_stat_card("Longest Streak", f"{streak} days"),
                ]
            ],
            className="g-2",
        )
        for column in stat_cards.children:
            column.children.style = {
                **column.children.style,
                "padding": "12px",
                "height": "100%",
                "overflowWrap": "anywhere",
            }

        # Row 2 — top highlights
        top_artist_name, top_artist_plays = self._get_top_item(
            artists, "artistName", "play_count"
        )
        top_song_track, top_song_artist, top_song_plays = self._get_top_song(songs)
        top_album_name, top_album_artist, top_album_plays = self._get_top_album(albums)

        highlight_row = dbc.Row(
            [
                dbc.Col(card, xs=12, md=4)
                for card in [
                    create_stat_card(
                        "Most Listened Artist",
                        top_artist_name,
                        subtitle=(
                            f"{format_number(top_artist_plays)} plays"
                            if not artists.empty
                            else "No ranked artists available in this period."
                        ),
                    ),
                    create_stat_card(
                        "Most Listened Song",
                        top_song_track,
                        subtitle=(
                            f"{top_song_artist} - {format_number(top_song_plays)} plays"
                            if not songs.empty
                            else "No ranked songs available in this period."
                        ),
                    ),
                    create_stat_card(
                        "Most Listened Album",
                        top_album_name,
                        subtitle=(
                            f"{top_album_artist} - {format_number(top_album_plays)} plays"
                            if top_album_plays
                            else "No eligible album with at least five distinct tracks in this period."
                        ),
                    ),
                ]
            ],
            className="g-3",
        )
        for column in highlight_row.children:
            column.children.style = {
                **column.children.style,
                "height": "100%",
                "overflowWrap": "anywhere",
            }

        # Row 3 — day highlights
        most_day_date, most_day_hours = self._get_most_listened_day(daily)
        most_played_song, most_played_artist, most_played_count, most_played_date = (
            self._get_most_played_in_a_day(all_plays)
        )

        day_highlight_row = create_stat_cards_row(
            [
                create_stat_card(
                    "Most Listened Day",
                    most_day_date,
                    subtitle=(
                        f"{most_day_hours:.1f} hours"
                        if not daily.empty
                        else "No included records in this period."
                    ),
                ),
                create_stat_card(
                    "Most Played In A Day",
                    most_played_song,
                    subtitle=(
                        f"{most_played_artist} - {most_played_count} plays - {most_played_date}"
                        if most_played_date
                        else "No ranked song plays available in this period."
                    ),
                ),
            ]
        )

        # Row 4 — week highlights
        week_start, week_end, week_plays = self._get_most_listened_week(all_plays)
        (
            week_song,
            week_song_artist,
            week_song_plays,
            week_song_start,
            week_song_end,
        ) = self._get_most_played_in_a_week(all_plays)

        week_highlight_row = create_stat_cards_row(
            [
                create_stat_card(
                    "Most Listened Week",
                    week_start,
                    subtitle=(
                        f"{week_end} - {format_number(week_plays)} plays"
                        if week_end
                        else "No qualifying plays in this period."
                    ),
                ),
                create_stat_card(
                    "Most Played In A Week",
                    week_song,
                    subtitle=(
                        f"{week_song_artist} - {week_song_plays} plays - {week_song_start} to {week_song_end}"
                        if week_song_start
                        else "No ranked song plays available in this period."
                    ),
                ),
            ]
        )
        for row in (day_highlight_row, week_highlight_row):
            for column in row.children:
                column.xs = 12
                column.md = 6
                column.children.style = {
                    **column.children.style,
                    "height": "100%",
                    "overflowWrap": "anywhere",
                }

        # Top 20 tables
        top20_artists = rank_top_artists(expanded, n=_TOP_N)
        top20_songs = rank_top_songs(self._data["plays_per_year"], songs, n=_TOP_N)
        top20_albums = rank_top_albums(
            self._data.get("plays_per_album_year", pd.DataFrame()),
            albums,
            all_plays,
            n=_TOP_N,
            min_tracks=_MIN_ALBUM_TRACKS,
        )
        tables_section = self._build_top_tables(
            top20_artists, top20_songs, top20_albums
        )

        # Button rows for interactive details
        artist_buttons = self._build_button_row(
            top20_artists,
            "artistName",
            "overview-artist-btn",
            "Top 20 Artists",
            selected=selected_artist,
        )
        song_buttons = self._build_button_row(
            top20_songs,
            "trackName",
            "overview-song-btn",
            "Top 20 Songs",
            artist_col="artistName",
            selected=selected_song,
        )
        album_buttons = self._build_button_row(
            top20_albums,
            "albumName",
            "overview-album-btn",
            "Top 20 Albums",
            artist_col="artistName",
            selected=selected_album,
        )

        return html.Div(
            [
                dcc.Store(
                    id="overview-render-generation",
                    data={"id": uuid4().hex, "period": period_selection},
                ),
                html.H2(
                    "Overview",
                    style={
                        "color": WHITE,
                        "marginBottom": "20px",
                        "fontWeight": "700",
                    },
                ),
                html.P(
                    "All time" if self._all_time is None else "Selected period",
                    style={"color": TEXT_SECONDARY},
                ),
                html.P(
                    "Records are selected by their UTC end date. Daily listening charts, streaks and the most listened day use estimated local dates "
                    "based on the connection country's first time zone when available, otherwise UTC. "
                    "Play day and week highlights use UTC end dates, so dates can differ; "
                    "the estimated local date may not reflect your actual time zone. Listening time includes skips.",
                    style={"color": TEXT_SECONDARY},
                ),
                html.P(
                    "Weekday averages include zero-listening days "
                    "between the first and last local dates.",
                    style={"color": TEXT_SECONDARY},
                ),
                (
                    html.P(
                        "Day and week highlights count only records in the selected period, even when the displayed day or week extends beyond it.",
                        style={"color": TEXT_SECONDARY},
                    )
                    if self._all_time is not None
                    else None
                ),
                (
                    html.P(
                        "No included records in this period.",
                        style={"color": TEXT_SECONDARY},
                    )
                    if self._data["records"].empty
                    else None
                ),
                html.Section(
                    [
                        html.H3("The history in view", id="overview-summary-heading"),
                        stat_cards,
                    ],
                    **{"aria-labelledby": "overview-summary-heading"},
                ),
                html.Section(
                    [
                        html.H3("A closer look", id="overview-insights-heading"),
                        html.P(
                            "Highlights and milestones from the history in view.",
                            style={"color": TEXT_SECONDARY},
                        ),
                        highlight_row,
                        html.P(
                            "Album highlights and rankings require at least five distinct "
                            "tracks with qualifying plays in the period.",
                            style={"color": TEXT_SECONDARY},
                        ),
                        milestone_section(
                            (self._all_time or self._data)["records"],
                            (
                                self._data["records"]
                                if self._all_time is not None
                                else None
                            ),
                        ),
                        html.A(
                            "Explore rankings and details",
                            href="#overview-details-heading",
                        ),
                    ],
                    style={
                        "borderLeft": f"4px solid {ACCENT}",
                        "paddingLeft": "16px",
                        "marginTop": "32px",
                    },
                    **{"aria-labelledby": "overview-insights-heading"},
                ),
                html.Section(
                    [
                        html.H3("Across time", id="overview-time-heading"),
                        create_section_header("Listening Over Time"),
                        self._build_listening_over_time(daily),
                    ],
                    style={"marginTop": "32px", "minWidth": "0"},
                    **{"aria-labelledby": "overview-time-heading"},
                ),
                html.Section(
                    [
                        html.H3(
                            "Rankings and details",
                            id="overview-details-heading",
                            tabIndex=-1,
                        ),
                        create_section_header(
                            "Top 20 — All Time"
                            if self._all_time is None
                            else "Top 20 — Selected Period"
                        ),
                        tables_section,
                        create_section_header("Artist Details"),
                        artist_buttons,
                        html.Button(
                            "Close artist details",
                            id="overview-artist-close",
                            n_clicks=0,
                            type="button",
                            className="btn btn-outline-info",
                            style={} if selected_artist else {"display": "none"},
                            **{"aria-controls": "overview-artist-detail"},
                        ),
                        html.Div(
                            id="overview-artist-detail",
                            style={"marginTop": "8px"},
                            **{"aria-live": "polite"},
                        ),
                        create_section_header("Song Details"),
                        song_buttons,
                        html.Button(
                            "Close song details",
                            id="overview-song-close",
                            n_clicks=0,
                            type="button",
                            className="btn btn-outline-info",
                            style={} if selected_song else {"display": "none"},
                            **{"aria-controls": "overview-song-detail"},
                        ),
                        html.Div(
                            id="overview-song-detail",
                            style={"marginTop": "8px"},
                            **{"aria-live": "polite"},
                        ),
                        create_section_header("Album Details"),
                        album_buttons,
                        html.Button(
                            "Close album details",
                            id="overview-album-close",
                            n_clicks=0,
                            type="button",
                            className="btn btn-outline-info",
                            style={} if selected_album else {"display": "none"},
                            **{"aria-controls": "overview-album-detail"},
                        ),
                        html.Div(
                            id="overview-album-detail",
                            style={"marginTop": "8px"},
                            **{"aria-live": "polite"},
                        ),
                    ],
                    style={"marginTop": "32px", "minWidth": "0"},
                    **{"aria-labelledby": "overview-details-heading"},
                ),
                html.Section(
                    [
                        html.H3("Listening behaviour", id="overview-behaviour-heading"),
                        create_section_header("Daily Listening Behaviour"),
                        day_highlight_row,
                        html.P(
                            "Clocks show average minutes per UTC hour per calendar day, including skips. "
                            "Each clock divides by the inclusive calendar days in its observed contribution span: "
                            "the first to last UTC dates containing allocated listening or an included record end, including zero-duration records. "
                            "Only silent days inside that span count; window edges without observations do not count. "
                            "Dates are not evidence of complete history or your historical timezone. "
                            "Records without a usable UTC end date cannot be placed on the clocks and are excluded. "
                            "Filters select UTC record-end dates and include whole intervals, even before the first selected date. "
                            "Records ending outside the filter are excluded even if they overlap it. "
                            "Last 12 Months selects the 12 calendar months ending today in UTC. "
                            "These corrected clocks replace the previous inconsistent hourly and averaging calculations.",
                            style={"color": TEXT_SECONDARY},
                        ),
                        self._build_listening_clock(),
                        create_section_header("Weekly Listening Behaviour"),
                        week_highlight_row,
                        (
                            self._build_day_of_week(daily)
                            if self._all_time is None
                            else self._build_period_patterns()
                        ),
                    ],
                    style={"marginTop": "32px", "minWidth": "0"},
                    **{"aria-labelledby": "overview-behaviour-heading"},
                ),
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register interactive callbacks for the overview tab.

        :param app: Dash app instance
        """
        self._register_button_callbacks(app)
        self._register_detail_callbacks(app)

        @app.callback(
            Output("overview-content", "children"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
            State("overview-selected-artist", "data"),
            State("overview-selected-song", "data"),
            State("overview-selected-album", "data"),
        )
        def render_overview(
            period,
            year,
            start_date,
            end_date,
            selected_artist,
            selected_song,
            selected_album,
        ):
            try:
                selected = self._selected_tab(period, year, start_date, end_date)
            except ValueError:
                return html.P(
                    "Choose a valid date range", style={"color": TEXT_SECONDARY}
                )
            except KeyError:
                return html.P(
                    "Dates are unavailable for this history.",
                    style={"color": TEXT_SECONDARY},
                )
            return selected.get_layout(
                selected_artist,
                selected_song,
                selected_album,
                (period, year, start_date, end_date),
            )

    # ── Callback registration ────────────────────────────────────────────

    def _register_button_callbacks(self, app) -> None:
        """Register pattern-matching callbacks for artist/song/album buttons.

        :param app: Dash app instance
        """

        # ── Artist buttons ───────────────────────────────────────────────
        @app.callback(
            Output("overview-selected-artist", "data"),
            Input({"type": "overview-artist-btn", "index": ALL}, "n_clicks"),
            Input("overview-artist-close", "n_clicks"),
            State("overview-selected-artist", "data"),
            prevent_initial_call=True,
        )
        def toggle_artist_btn(n_clicks_list, close_clicks, current):
            if ctx.triggered_id == "overview-artist-close":
                return None if close_clicks else no_update
            if not isinstance(ctx.triggered_id, dict) or not any(n_clicks_list or []):
                return no_update
            clicked = ctx.triggered_id["index"]
            return None if current == clicked else clicked

        @app.callback(
            Output({"type": "overview-artist-btn", "index": ALL}, "style"),
            Output({"type": "overview-artist-btn", "index": ALL}, "aria-pressed"),
            Output("overview-artist-close", "style"),
            Input("overview-selected-artist", "data"),
            Input("overview-render-generation", "data"),
            State({"type": "overview-artist-btn", "index": ALL}, "id"),
        )
        def highlight_artist_btns(selected, generation, ids):
            return (
                [
                    _BTN_ACTIVE_STYLE if bid["index"] == selected else _BTN_BASE_STYLE
                    for bid in ids
                ],
                ["true" if bid["index"] == selected else "false" for bid in ids],
                {} if selected else {"display": "none"},
            )

        # ── Song buttons ─────────────────────────────────────────────────
        @app.callback(
            Output("overview-selected-song", "data"),
            Input({"type": "overview-song-btn", "index": ALL}, "n_clicks"),
            Input("overview-song-close", "n_clicks"),
            State("overview-selected-song", "data"),
            prevent_initial_call=True,
        )
        def toggle_song_btn(n_clicks_list, close_clicks, current):
            if ctx.triggered_id == "overview-song-close":
                return None if close_clicks else no_update
            if not isinstance(ctx.triggered_id, dict) or not any(n_clicks_list or []):
                return no_update
            clicked = ctx.triggered_id["index"]
            return None if current == clicked else clicked

        @app.callback(
            Output({"type": "overview-song-btn", "index": ALL}, "style"),
            Output({"type": "overview-song-btn", "index": ALL}, "aria-pressed"),
            Output("overview-song-close", "style"),
            Input("overview-selected-song", "data"),
            Input("overview-render-generation", "data"),
            State({"type": "overview-song-btn", "index": ALL}, "id"),
        )
        def highlight_song_btns(selected, generation, ids):
            return (
                [
                    _BTN_ACTIVE_STYLE if bid["index"] == selected else _BTN_BASE_STYLE
                    for bid in ids
                ],
                ["true" if bid["index"] == selected else "false" for bid in ids],
                {} if selected else {"display": "none"},
            )

        # ── Album buttons ────────────────────────────────────────────────
        @app.callback(
            Output("overview-selected-album", "data"),
            Input({"type": "overview-album-btn", "index": ALL}, "n_clicks"),
            Input("overview-album-close", "n_clicks"),
            State("overview-selected-album", "data"),
            prevent_initial_call=True,
        )
        def toggle_album_btn(n_clicks_list, close_clicks, current):
            if ctx.triggered_id == "overview-album-close":
                return None if close_clicks else no_update
            if not isinstance(ctx.triggered_id, dict) or not any(n_clicks_list or []):
                return no_update
            clicked = ctx.triggered_id["index"]
            return None if current == clicked else clicked

        @app.callback(
            Output({"type": "overview-album-btn", "index": ALL}, "style"),
            Output({"type": "overview-album-btn", "index": ALL}, "aria-pressed"),
            Output("overview-album-close", "style"),
            Input("overview-selected-album", "data"),
            Input("overview-render-generation", "data"),
            State({"type": "overview-album-btn", "index": ALL}, "id"),
        )
        def highlight_album_btns(selected, generation, ids):
            return (
                [
                    _BTN_ACTIVE_STYLE if bid["index"] == selected else _BTN_BASE_STYLE
                    for bid in ids
                ],
                ["true" if bid["index"] == selected else "false" for bid in ids],
                {} if selected else {"display": "none"},
            )

    def _register_detail_callbacks(self, app) -> None:
        """Register callbacks that render detail panels for buttons.

        :param app: Dash app instance
        """

        @app.callback(
            Output("overview-artist-detail", "children"),
            Input("overview-selected-artist", "data"),
            Input("overview-render-generation", "data"),
        )
        def render_artist_detail(artist_name, period_ready):
            if (
                not artist_name
                or not isinstance(period_ready, dict)
                or not period_ready.get("period")
            ):
                return html.Div()
            try:
                period, year, start_date, end_date = period_ready["period"]
                return self._selected_tab(
                    period, year, start_date, end_date
                )._build_artist_detail(artist_name)
            except (ValueError, KeyError):
                return html.Div()

        @app.callback(
            Output("overview-song-detail", "children"),
            Input("overview-selected-song", "data"),
            Input("overview-render-generation", "data"),
        )
        def render_song_detail(song_key, period_ready):
            if (
                not song_key
                or not isinstance(period_ready, dict)
                or not period_ready.get("period")
            ):
                return html.Div()
            try:
                period, year, start_date, end_date = period_ready["period"]
                return self._selected_tab(
                    period, year, start_date, end_date
                )._build_song_detail(song_key)
            except (ValueError, KeyError):
                return html.Div()

        @app.callback(
            Output("overview-album-detail", "children"),
            Input("overview-selected-album", "data"),
            Input("overview-render-generation", "data"),
        )
        def render_album_detail(album_key, period_ready):
            if (
                not album_key
                or not isinstance(period_ready, dict)
                or not period_ready.get("period")
            ):
                return html.Div()
            try:
                period, year, start_date, end_date = period_ready["period"]
                album_name, artist_name = json.loads(album_key)
                return self._selected_tab(
                    period, year, start_date, end_date
                )._build_album_detail(album_name, artist_name)
            except (ValueError, KeyError, TypeError):
                return html.Div()

    # ── Top 20 tables ────────────────────────────────────────────────────

    def _build_top_tables(
        self,
        artists: pd.DataFrame,
        songs: pd.DataFrame,
        albums: pd.DataFrame,
    ) -> dbc.Row:
        """Build 3-column layout of top 20 ranked tables.

        :param artists: Top 20 artists DataFrame
        :param songs: Top 20 songs DataFrame
        :param albums: Top 20 albums DataFrame
        :return: Row with three table columns
        """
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

        album_rows = []
        if not albums.empty:
            for rank, (_, row) in enumerate(albums.iterrows(), 1):
                album_rows.append(
                    [
                        str(rank),
                        str(row["albumName"]),
                        str(row.get("artistName", "")),
                        format_number(int(row.get("plays", row.get("play_count", 0)))),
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

    # ── Button row builder ───────────────────────────────────────────────

    @staticmethod
    def _build_button_row(
        df: pd.DataFrame,
        name_col: str,
        btn_type: str,
        title: str,
        artist_col: str | None = None,
        selected: str | None = None,
    ) -> html.Div:
        """Build a row of clickable buttons for top items.

        :param df: DataFrame with items
        :param name_col: Column for item name (album indices also include artist)
        :param btn_type: Pattern-matching type string
        :param title: Section title
        :param artist_col: Optional column to append as "- artist" in label
        :param selected: Selected identity, if any
        :return: Div with button row
        """
        if df.empty:
            return html.Div(
                f"No ranked {title.removeprefix('Top 20 ').lower()} available in this period.",
                style={"color": TEXT_SECONDARY},
            )

        buttons = []
        for _, row in df.iterrows():
            name = str(row[name_col])
            label = name
            if artist_col and artist_col in df.columns:
                label = f"{name} - {row[artist_col]}"
            index = (
                json.dumps([name, str(row[artist_col])])
                if name_col in ("albumName", "trackName") and artist_col
                else name
            )
            buttons.append(
                html.Button(
                    label,
                    id={"type": btn_type, "index": index},
                    type="button",
                    n_clicks=0,
                    style=_BTN_ACTIVE_STYLE if index == selected else _BTN_BASE_STYLE,
                    className="btn btn-outline-info",
                    **{
                        "aria-pressed": "true" if index == selected else "false",
                        "aria-controls": btn_type.replace("-btn", "-detail"),
                    },
                )
            )

        return html.Div(
            buttons,
            style={"marginBottom": "8px"},
            role="group",
            **{"aria-label": title},
        )

    # ── Detail builders (selected period, yearly bars) ───────────────────

    def _build_artist_detail(self, artist_name: str) -> html.Div:
        """Build detail for an artist: top 3 songs, most played day,
        stacked yearly bar chart with low-play songs grouped into Other.

        :param artist_name: Artist name
        :return: Div with detail content
        """
        expanded = self._data["expanded_valid_plays"]
        artist_plays = expanded[expanded["artistName"] == artist_name]

        if artist_plays.empty:
            return html.Div(
                html.P(
                    f"No data for {artist_name}",
                    style={"color": TEXT_SECONDARY, "fontSize": "12px"},
                ),
                style=_detail_container_style(),
            )

        # Top 3 songs in the selected period
        top_songs = (
            artist_plays.groupby("trackName")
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
        df = artist_plays.copy()
        df["play_date"] = pd.to_datetime(df["timestamp"]).dt.date
        day_counts = df.groupby("play_date").size()
        if not day_counts.empty:
            best_day = day_counts.idxmax()
            best_day_str = f"{best_day.strftime('%d %B %Y')} — {day_counts.max()} plays"
        else:
            best_day_str = "N/A"

        # Stacked yearly bar chart by song
        # Match the yearly view's rule using this chart's selected period.
        total_artist_plays = len(artist_plays)
        other_threshold = artist_other_threshold(total_artist_plays)
        fig = self._build_stacked_year_bar(
            artist_plays, other_threshold=other_threshold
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

    def _build_song_detail(self, song_key: str) -> html.Div:
        """Build detail for a song: most played day, simple yearly bars.

        :param song_key: JSON pair of track and artist names
        :return: Div with detail content
        """
        all_plays = self._data["valid_plays"]
        try:
            track_name, artist_name = json.loads(song_key)
        except (ValueError, TypeError):
            return html.Div()
        song_plays = all_plays[
            (all_plays["trackName"] == track_name)
            & (all_plays["artistName"] == artist_name)
        ]

        if song_plays.empty:
            return html.Div(
                html.P(
                    f"No data for this song",
                    style={"color": TEXT_SECONDARY, "fontSize": "12px"},
                ),
                style=_detail_container_style(),
            )

        # Most played day
        df = song_plays.copy()
        df["play_date"] = pd.to_datetime(df["timestamp"]).dt.date
        day_counts = df.groupby("play_date").size()
        if not day_counts.empty:
            best_day = day_counts.idxmax()
            best_day_str = f"{best_day.strftime('%d %B %Y')} — {day_counts.max()} plays"
        else:
            best_day_str = "N/A"

        artist = (
            song_plays["artistName"].mode().iloc[0] if not song_plays.empty else "N/A"
        )
        total = len(song_plays)

        # Simple yearly bar chart
        yearly = (
            song_plays.groupby("year")
            .size()
            .reset_index(name="plays")
            .sort_values("year")
        )
        # Fill in zeros for years after first listen
        if not yearly.empty:
            first_year = int(yearly["year"].min())
            last_year = int(all_plays["year"].max())
            full_range = pd.DataFrame({"year": range(first_year, last_year + 1)})
            yearly = full_range.merge(yearly, on="year", how="left").fillna(0)
            yearly["plays"] = yearly["plays"].astype(int)

        years = yearly["year"].astype(str).tolist()
        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=years,
                y=yearly["plays"].tolist(),
                marker_color=ACCENT,
                opacity=0.85,
                hovertemplate="%{x}: %{y} plays<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            showlegend=False,
            height=180,
            margin=dict(l=30, r=10, t=5, b=25),
            xaxis=dict(showgrid=False, tickfont=dict(size=9)),
            yaxis=dict(showgrid=False, showticklabels=False),
        )

        return html.Div(
            [
                html.P(
                    f"{track_name} by {artist} — {total} plays {'all-time' if self._all_time is None else 'in selected period'}",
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

    def _build_album_detail(self, album_name: str, artist_name: str) -> html.Div:
        """Build detail for an album: top 3 songs, most played day,
        stacked yearly bar chart showing each song individually.

        :param album_name: Album name
        :param artist_name: Album artist
        :return: Div with detail content
        """
        all_plays = self._data["valid_plays"]
        album_plays = all_plays[
            (all_plays["albumName"] == album_name)
            & (all_plays["artistName"] == artist_name)
        ]

        if album_plays.empty:
            return html.Div(
                html.P(
                    f"No data for {album_name} - {artist_name}",
                    style={"color": TEXT_SECONDARY, "fontSize": "12px"},
                ),
                style=_detail_container_style(),
            )

        # Top 3 songs
        top_songs = (
            album_plays.groupby(["trackName", "artistName"])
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
        df = album_plays.copy()
        df["play_date"] = pd.to_datetime(df["timestamp"]).dt.date
        day_counts = df.groupby("play_date").size()
        if not day_counts.empty:
            best_day = day_counts.idxmax()
            best_day_str = f"{best_day.strftime('%d %B %Y')} — {day_counts.max()} plays"
        else:
            best_day_str = "N/A"

        # Stacked yearly bar chart by song — no "Other" grouping for albums
        fig = self._build_stacked_year_bar(album_plays, other_threshold=None)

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

    @staticmethod
    def _build_stacked_year_bar(
        plays: pd.DataFrame, other_threshold: int | None = None
    ) -> go.Figure:
        """Build a stacked bar chart by year with individual songs as stacks.

        Songs with total plays ≤ other_threshold are aggregated into a grey
        "Other" bar. Pass other_threshold=None to show all songs individually.

        :param plays: DataFrame of plays (must have trackName, year columns)
        :param other_threshold: Plays at-or-below which a song goes into Other.
            None means no grouping.
        :return: Plotly Figure
        """
        # Get period song totals to determine colour assignment and Other
        song_totals = (
            plays.groupby("trackName")
            .size()
            .reset_index(name="total")
            .sort_values("total", ascending=False)
        )

        # Separate significant songs from "Other"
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

        # Build per-song per-year counts
        song_year = (
            plays.groupby(["trackName", "year"]).size().reset_index(name="plays")
        )

        # Year range (fill zeros after first year)
        first_year = int(plays["year"].min())
        last_year = int(plays["year"].max())
        all_years = list(range(first_year, last_year + 1))
        year_labels = [str(y) for y in all_years]

        # Build colour map
        colour_map = {
            song: CHART_COLOURS[i % len(CHART_COLOURS)]
            for i, song in enumerate(sig_songs)
        }

        fig = go.Figure()

        # Add a trace per significant song
        for song in sig_songs:
            song_data = song_year[song_year["trackName"] == song]
            year_plays_dict = dict(
                zip(song_data["year"].astype(int), song_data["plays"])
            )
            values = [year_plays_dict.get(y, 0) for y in all_years]

            fig.add_trace(
                go.Bar(
                    x=year_labels,
                    y=values,
                    name=song,
                    marker_color=colour_map[song],
                    opacity=0.85,
                    showlegend=False,
                    hovertemplate=f"{song}<br>%{{x}}: %{{y}} plays<extra></extra>",
                )
            )

        # Add "Other" aggregated bar
        if other_songs:
            other_year = (
                song_year[song_year["trackName"].isin(other_songs)]
                .groupby("year")["plays"]
                .sum()
            )
            other_values = [int(other_year.get(y, 0)) for y in all_years]
            if sum(other_values) > 0:
                fig.add_trace(
                    go.Bar(
                        x=year_labels,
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
            height=180,
            margin=dict(l=30, r=10, t=5, b=25),
            xaxis=dict(showgrid=False, tickfont=dict(size=9)),
            yaxis=dict(showgrid=False, showticklabels=False),
        )
        return fig

    # ── Chart builders ───────────────────────────────────────────────────

    def _build_period_patterns(self) -> dcc.Graph:
        """Compare selected and all-time local weekday averages."""
        datasets = [("Selected period", self._data), ("All time", self._all_time)]
        fig = go.Figure()
        for index, (label, data) in enumerate(datasets):
            daily = data["listeningpattern_daily"].copy()
            daily["date"] = pd.to_datetime(daily["date"])
            colour = ACCENT if index == 0 else ACCENT_2
            weekdays = daily["date"].dt.day_of_week
            values = daily.groupby(weekdays)["hours_listened"].mean().reindex(range(7))
            fig.add_trace(
                go.Bar(
                    x=[
                        "Monday",
                        "Tuesday",
                        "Wednesday",
                        "Thursday",
                        "Friday",
                        "Saturday",
                        "Sunday",
                    ],
                    y=values.tolist(),
                    name=label,
                    marker_color=colour,
                )
            )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="group",
            height=380,
            margin=DEFAULT_MARGIN,
            xaxis=dict(**AXIS_STYLE, title="Local day"),
            yaxis=dict(**AXIS_STYLE, title="Average hours per day"),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_listening_over_time(self, daily: pd.DataFrame) -> dcc.Graph:
        """Build weekly area chart — cyan only.

        :param daily: Daily listening DataFrame
        :return: Plotly Graph component
        """
        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        weekly = (
            df.resample("W", on="date")["hours_listened"].sum().reset_index()
            if not df.empty
            else pd.DataFrame(columns=["date", "hours_listened"])
        )

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=weekly["date"],
                y=weekly["hours_listened"],
                fill="tozeroy",
                line=dict(color=ACCENT, width=1),
                fillcolor="rgba(34, 211, 238, 0.3)",
                name="Weekly",
                showlegend=False,
                hovertemplate="%{x|%d %B %Y}<br>%{y:.1f} hours<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None),
            yaxis=dict(**AXIS_STYLE, title="Hours"),
            showlegend=False,
            height=300,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_listening_clock(self) -> html.Div:
        """Compare UTC hourly averages over inclusive contribution date spans.

        :return: Two polar charts, or a message for an empty record set
        """
        all_records = (self._all_time or self._data)["records"]
        if self._all_time is None:
            comparison = select_period_records(
                all_records, "rolling", today=datetime.now(timezone.utc).date()
            )
            label = "Last 12 Months (UTC)"
        else:
            comparison = self._data["records"]
            label = "Selected period (UTC)"

        averages = []
        for records in (comparison, all_records):
            if records.empty:
                averages.append(
                    (None, "No included records; no observed span to average.")
                )
                continue
            timestamps = pd.to_datetime(
                records["timestamp"], utc=True, format="mixed", errors="coerce"
            )
            records = records.loc[timestamps.notna()]
            if records.empty:
                averages.append(
                    (None, "No dated included records; no observed span to average.")
                )
                continue
            allocated = allocate_hourly_utc(records)
            dates = timestamps.loc[timestamps.notna()].dt.date
            first, last = dates.min(), dates.max()
            if not allocated.empty:
                first = min(first, allocated["date"].min())
                last = max(last, allocated["date"].max())
            days = (last - first).days + 1
            averages.append(
                (
                    average_hourly_utc(allocated, denominator_days=days),
                    first,
                    last,
                    days,
                )
            )

        hours_labels = [f"{h:02d}:00 UTC" for h in range(24)]
        theta_vals = [h * 15 for h in range(24)]
        shared_r_max = (
            max(
                (
                    float(avg[0]["avg_minutes_listened"].max())
                    for avg in averages
                    if avg[0] is not None
                ),
                default=0,
            )
            * 1.1
            or 1
        )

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

        charts = []
        for avg, title, colour in zip(
            averages, (label, "All Time (UTC)"), (ACCENT, ACCENT_2)
        ):
            if avg[0] is None:
                content = html.P(
                    f"{title}: {avg[1]}",
                    style={"color": TEXT_SECONDARY},
                )
            else:
                values, first, last, days = avg
                fig = go.Figure(
                    go.Barpolar(
                        r=values["avg_minutes_listened"].tolist(),
                        theta=theta_vals,
                        width=[12] * 24,
                        name=title,
                        marker_color=colour,
                        opacity=0.75,
                        hovertemplate="%{customdata}<br>%{r:.1f} min/day<extra></extra>",
                        customdata=hours_labels,
                    )
                )
                fig.update_layout(
                    **PLOTLY_LAYOUT,
                    polar=polar_layout,
                    showlegend=False,
                    title=dict(
                        text=(
                            f"{title}<br><sup>Observed contribution span (UTC)<br>"
                            f"{first} to {last} ({days} {'day' if days == 1 else 'days'})</sup>"
                        ),
                        font=dict(color=WHITE, size=14),
                        x=0.5,
                        xanchor="center",
                    ),
                    height=400,
                    margin=dict(l=40, r=40, t=90, b=40),
                )
                content = dcc.Graph(figure=fig, config={"displayModeBar": False})
            charts.append(
                html.Div(content, style={"flex": "1 1 300px", "minWidth": "0"})
            )
        return html.Div(
            charts, style={"display": "flex", "flexWrap": "wrap", "gap": "16px"}
        )

    def _build_day_of_week(self, daily: pd.DataFrame) -> dcc.Graph:
        """Build day of week clustered bar chart.

        :param daily: Daily listening DataFrame
        :return: Plotly Graph component
        """
        cutoff = datetime.now() - timedelta(days=365)

        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        df["day_name"] = df["date"].dt.day_name()
        df["day_num"] = df["date"].dt.day_of_week

        day_order = [
            "Monday",
            "Tuesday",
            "Wednesday",
            "Thursday",
            "Friday",
            "Saturday",
            "Sunday",
        ]

        all_avg = (
            df.groupby(["day_num", "day_name"])["hours_listened"]
            .mean()
            .reset_index()
            .sort_values("day_num")
        )

        l12m_df = df[df["date"] >= cutoff]
        l12m_avg = (
            l12m_df.groupby(["day_num", "day_name"])["hours_listened"]
            .mean()
            .reset_index()
            .sort_values("day_num")
        )

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=l12m_avg["day_name"],
                y=l12m_avg["hours_listened"],
                name="Last 12 Months",
                marker_color=ACCENT,
                opacity=0.85,
                hovertemplate=(
                    "%{x}<br>%{y:.2f} hours/day<extra>Last 12 Months</extra>"
                ),
            )
        )
        fig.add_trace(
            go.Bar(
                x=all_avg["day_name"],
                y=all_avg["hours_listened"],
                name="All Time",
                marker_color=ACCENT_2,
                opacity=0.7,
                hovertemplate="%{x}<br>%{y:.2f} hours/day<extra>All Time</extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="group",
            xaxis=dict(
                **AXIS_STYLE,
                title=None,
                categoryorder="array",
                categoryarray=day_order,
            ),
            yaxis=dict(**AXIS_STYLE, title="Avg Hours / Day"),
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

    # ── Helpers ──────────────────────────────────────────────────────────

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
        """Get top song name, artist, and play count.

        :param songs: Plays per song DataFrame
        :return: Tuple of (track_name, artist_name, play_count)
        """
        if songs.empty:
            return ("N/A", "N/A", 0)
        row = songs.nlargest(1, "play_count").iloc[0]
        return (str(row["trackName"]), str(row["artistName"]), int(row["play_count"]))

    @staticmethod
    def _get_top_album(albums: pd.DataFrame) -> tuple[str, str, int]:
        """Get the top album name, artist, and play count (5+ unique tracks).

        :param albums: Plays per album DataFrame
        :return: Tuple of (album_name, artist_name, play_count)
        """
        if albums.empty:
            return ("N/A", "N/A", 0)
        filtered = albums[albums["unique_tracks"] >= _MIN_ALBUM_TRACKS]
        if filtered.empty:
            return ("N/A", "N/A", 0)
        row = filtered.nlargest(1, "play_count").iloc[0]
        return (str(row["albumName"]), str(row["artistName"]), int(row["play_count"]))

    @staticmethod
    def _get_most_listened_week(
        all_plays: pd.DataFrame,
    ) -> tuple[str, str, int]:
        """Find the Monday-Sunday week with the most plays.

        :param all_plays: Valid plays DataFrame
        :return: Tuple of (monday_formatted, sunday_formatted, play_count)
        """
        df = all_plays.copy()
        df["date"] = pd.to_datetime(df["timestamp"]).dt.date
        df["date_dt"] = pd.to_datetime(df["date"])
        df["week_start"] = df["date_dt"] - pd.to_timedelta(
            df["date_dt"].dt.day_of_week, unit="D"
        )

        weekly_counts = df.groupby("week_start").size().reset_index(name="plays")
        if weekly_counts.empty:
            return ("N/A", "", 0)

        best = weekly_counts.loc[weekly_counts["plays"].idxmax()]
        monday = best["week_start"]
        sunday = monday + timedelta(days=6)

        def _fmt_date(dt: pd.Timestamp) -> str:
            return f"{dt.strftime('%A')} {_ordinal(dt.day)} {dt.strftime('%B %Y')}"

        return (_fmt_date(monday), _fmt_date(sunday), int(best["plays"]))

    @staticmethod
    def _get_most_played_in_a_week(
        all_plays: pd.DataFrame,
    ) -> tuple[str, str, int, str, str]:
        """Find the song with the most plays in any single Mon-Sun week.

        :param all_plays: Valid plays DataFrame
        :return: Tuple of (track_name, artist_name, count, week_start_fmt, week_end_fmt)
        """
        df = all_plays.copy()
        df["date_dt"] = pd.to_datetime(df["timestamp"]).dt.normalize()
        df["week_start"] = df["date_dt"] - pd.to_timedelta(
            df["date_dt"].dt.day_of_week, unit="D"
        )

        week_song = (
            df.groupby(["week_start", "trackName", "artistName"])
            .size()
            .reset_index(name="plays")
        )
        if week_song.empty:
            return ("N/A", "N/A", 0, "", "")

        idx = week_song["plays"].idxmax()
        row = week_song.loc[idx]
        monday = row["week_start"]
        sunday = monday + timedelta(days=6)

        def _fmt_date(dt) -> str:
            return f"{dt.strftime('%A')} {_ordinal(dt.day)} {dt.strftime('%B %Y')}"

        return (
            str(row["trackName"]),
            str(row["artistName"]),
            int(row["plays"]),
            _fmt_date(monday),
            _fmt_date(sunday),
        )

    @staticmethod
    def _get_most_listened_day(daily: pd.DataFrame) -> tuple[str, float]:
        """Find the day with the most listening hours.

        :param daily: Daily listening DataFrame
        :return: Tuple of (formatted_date, hours)
        """
        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        if df.empty:
            return ("N/A", 0.0)
        idx = df["hours_listened"].idxmax()
        row = df.loc[idx]
        date_str = (
            f"{row['date'].strftime('%A')} {_ordinal(row['date'].day)} "
            f"{row['date'].strftime('%B %Y')}"
        )
        return (date_str, float(row["hours_listened"]))

    @staticmethod
    def _get_most_played_in_a_day(
        all_plays: pd.DataFrame,
    ) -> tuple[str, str, int, str]:
        """Find the song with the most plays in a single day.

        :param all_plays: Valid plays DataFrame
        :return: Tuple of (track_name, artist_name, count, formatted_date)
        """
        df = all_plays.copy()
        df["date"] = pd.to_datetime(df["timestamp"]).dt.date
        day_song = (
            df.groupby(["date", "trackName", "artistName"])
            .size()
            .reset_index(name="plays")
        )
        if day_song.empty:
            return ("N/A", "N/A", 0, "")
        idx = day_song["plays"].idxmax()
        row = day_song.loc[idx]
        dt = pd.Timestamp(row["date"])
        date_str = f"{dt.strftime('%A')} {_ordinal(dt.day)} {dt.strftime('%B %Y')}"
        return (
            str(row["trackName"]),
            str(row["artistName"]),
            int(row["plays"]),
            date_str,
        )

    @staticmethod
    def _count_unique_albums(valid_plays: pd.DataFrame) -> int:
        """Count unique albums from the valid plays data.

        :param valid_plays: Valid plays DataFrame
        :return: Number of unique albums
        """
        if "albumName" not in valid_plays.columns:
            return 0
        albums = valid_plays[
            valid_plays["albumName"].notna() & (valid_plays["albumName"] != "")
        ]
        return len(albums[["albumName", "artistName"]].drop_duplicates())
