"""Lookup tab — search for any artist or song and view full listening profile.

Implements Items 19-24 from Round 2 feedback:
 19. Fix top N to 20 for top-songs listing
 20. Monthly plays as area chart (instead of bars)
 21. Artist lookup: stacked bar where songs are stacked by year
 22. Comparison mode: compare two artists/songs, or compare to average
 23. Speed improvement: pre-compute lookup data
 24. Tab state preservation (via show/hide architecture in app.py)
"""

import itertools
from typing import Optional

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from dash import html, dcc, Input, Output, State
import dash_bootstrap_components as dbc
import dash

from src.dashboard.theme import (
    CHART_COLOURS,
    DARK_SURFACE,
    ACCENT,
    PLOTLY_LAYOUT,
    AXIS_STYLE,
    WHITE,
    TEXT_SECONDARY,
    CARD_BG,
    CARD_BORDER,
    DEFAULT_MARGIN,
    NEGATIVE_DELTA,
    POSITIVE_DELTA,
)
from src.dashboard.components import (
    create_stat_card,
    create_stat_card_with_delta,
    create_stat_cards_row,
    create_section_header,
    format_hours,
    format_number,
    format_song_label,
    generate_bar_colours,
)

_TOP_N = 20


class LookupTab:
    """Artist / Song lookup with full listening profile and comparison.

    Visualisations:
      - Searchable dropdown (top 500 by plays)
      - Profile summary cards
      - Monthly listening area chart (Item 20)
      - Hour x Day-of-week heatmap
      - Yearly stats breakdown
      - Top 20 songs for artist (Item 19)
      - Artist stacked bar: songs × year (Item 21)
      - Optional comparison panel (Item 22)
    """

    def __init__(self, data: dict) -> None:
        self._data = data
        # Pre-compute lookup data for speed (Item 23)
        self._precomputed = self._precompute_lookup_data()
        self._artist_options = self._build_artist_options()
        self._song_options = self._build_song_options()

    # ── Pre-computation (Item 23) ────────────────────────────────────────

    def _precompute_lookup_data(self) -> dict:
        """Pre-compute per-artist and per-song aggregations for fast lookup.

        Uses the expanded DataFrame (with featured/remix artist rows) for
        artist lookups so remix artists show all their remix songs.
        Song lookups use regular valid_plays.

        :return: Dict with pre-computed artist and song data
        """
        # Use expanded DF for artist data (includes featured/remix credits)
        expanded = self._data.get("expanded_valid_plays")
        if expanded is None:
            expanded = self._data["valid_plays"]
        artist_df = expanded.copy()

        ts_a = pd.to_datetime(artist_df["timestamp"])
        artist_df["_month_period"] = ts_a.dt.to_period("M")
        artist_df["_hour"] = ts_a.dt.hour
        artist_df["_day_num"] = ts_a.dt.weekday

        # Use regular valid_plays for song data (no duplication needed)
        song_df = self._data["valid_plays"].copy()
        ts_s = pd.to_datetime(song_df["timestamp"])
        song_df["_month_period"] = ts_s.dt.to_period("M")
        song_df["_hour"] = ts_s.dt.hour
        song_df["_day_num"] = ts_s.dt.weekday

        # Per-artist monthly plays
        artist_monthly = (
            artist_df.groupby(["artistName", "_month_period"])
            .agg(plays=("msPlayed", "size"), total_ms=("msPlayed", "sum"))
            .reset_index()
        )
        artist_monthly.rename(columns={"_month_period": "month"}, inplace=True)
        artist_monthly["month_str"] = artist_monthly["month"].astype(str)

        # Per-artist yearly plays
        artist_yearly = (
            artist_df.groupby(["artistName", "year"])
            .agg(plays=("msPlayed", "size"), total_ms=("msPlayed", "sum"))
            .reset_index()
        )

        # Per-artist summary stats
        artist_summary = (
            artist_df.groupby("artistName")
            .agg(
                total_plays=("msPlayed", "size"),
                total_ms=("msPlayed", "sum"),
                unique_songs=("trackName", "nunique"),
                first_listen=("timestamp", "min"),
                last_listen=("timestamp", "max"),
            )
            .reset_index()
        )

        # Per-artist hourly/daily pattern
        artist_hour_day = (
            artist_df.groupby(["artistName", "_hour", "_day_num"])
            .size()
            .reset_index(name="plays")
        )
        artist_hour_day.rename(
            columns={"_hour": "hour", "_day_num": "day_num"}, inplace=True
        )

        # Per-artist top songs per year (for stacked bar, Item 21)
        artist_song_year = (
            artist_df.groupby(["artistName", "trackName", "year"])
            .size()
            .reset_index(name="plays")
        )

        # Per-song monthly plays
        song_monthly = (
            song_df.groupby(["artistName", "trackName", "_month_period"])
            .agg(plays=("msPlayed", "size"), total_ms=("msPlayed", "sum"))
            .reset_index()
        )
        song_monthly.rename(columns={"_month_period": "month"}, inplace=True)
        song_monthly["month_str"] = song_monthly["month"].astype(str)

        # Per-song yearly plays
        song_yearly = (
            song_df.groupby(["artistName", "trackName", "year"])
            .agg(plays=("msPlayed", "size"), total_ms=("msPlayed", "sum"))
            .reset_index()
        )

        # Per-song summary stats
        song_summary = (
            song_df.groupby(["artistName", "trackName"])
            .agg(
                total_plays=("msPlayed", "size"),
                total_ms=("msPlayed", "sum"),
                first_listen=("timestamp", "min"),
                last_listen=("timestamp", "max"),
            )
            .reset_index()
        )

        # Keep play-derived counts and dates, but include skip time in each total.
        for result, source, keys in [
            (artist_monthly, self._data["expanded_records"], ["artistName", "month"]),
            (artist_yearly, self._data["expanded_records"], ["artistName", "year"]),
            (artist_summary, self._data["expanded_records"], ["artistName"]),
            (song_monthly, self._data["records"], ["artistName", "trackName", "month"]),
            (song_yearly, self._data["records"], ["artistName", "trackName", "year"]),
            (song_summary, self._data["records"], ["artistName", "trackName"]),
        ]:
            time_source = source.copy()
            time_source["month"] = pd.to_datetime(
                time_source["timestamp"]
            ).dt.to_period("M")
            totals = time_source.groupby(keys)["msPlayed"].sum()
            result["total_ms"] = (
                pd.MultiIndex.from_frame(result[keys]).map(totals)
                if len(keys) > 1
                else result[keys[0]].map(totals)
            )

        # Per-song hourly/daily pattern
        song_hour_day = (
            song_df.groupby(["artistName", "trackName", "_hour", "_day_num"])
            .size()
            .reset_index(name="plays")
        )
        song_hour_day.rename(
            columns={"_hour": "hour", "_day_num": "day_num"}, inplace=True
        )

        # Global averages for comparison (Item 22) — use song_df (non-expanded)
        total_plays = len(song_df)
        total_months = song_df["_month_period"].nunique()
        global_avg_plays_per_month = total_plays / max(total_months, 1)

        return {
            "artist_monthly": artist_monthly,
            "artist_yearly": artist_yearly,
            "artist_summary": artist_summary,
            "artist_hour_day": artist_hour_day,
            "artist_song_year": artist_song_year,
            "song_monthly": song_monthly,
            "song_yearly": song_yearly,
            "song_summary": song_summary,
            "song_hour_day": song_hour_day,
            "global_avg_plays_per_month": global_avg_plays_per_month,
            "total_months": total_months,
        }

    # ── Layout ───────────────────────────────────────────────────────────

    def get_layout(self) -> html.Div:
        """Build the Lookup tab layout with search dropdowns and comparison toggle.

        :return: Div containing lookup tab content
        """
        return html.Div(
            [
                html.H2(
                    "Lookup",
                    style={"color": WHITE, "marginBottom": "20px", "fontWeight": "700"},
                ),
                dbc.Row(
                    [
                        dbc.Col(
                            [
                                html.Label(
                                    "Search Type",
                                    style={
                                        "color": TEXT_SECONDARY,
                                        "fontSize": "12px",
                                    },
                                ),
                                dcc.Dropdown(
                                    id="lookup-type",
                                    options=[
                                        {"label": "Artist", "value": "artist"},
                                        {"label": "Song", "value": "song"},
                                    ],
                                    value="artist",
                                    clearable=False,
                                    style={"backgroundColor": CARD_BG},
                                ),
                            ],
                            md=2,
                        ),
                        dbc.Col(
                            [
                                html.Label(
                                    "Primary Selection",
                                    style={
                                        "color": TEXT_SECONDARY,
                                        "fontSize": "12px",
                                    },
                                ),
                                dcc.Dropdown(
                                    id="lookup-search",
                                    options=self._artist_options,
                                    value=None,
                                    placeholder="Start typing to search...",
                                    searchable=True,
                                    style={"backgroundColor": CARD_BG},
                                ),
                            ],
                            md=5,
                        ),
                        dbc.Col(
                            [
                                html.Label(
                                    "Compare With (optional)",
                                    style={
                                        "color": TEXT_SECONDARY,
                                        "fontSize": "12px",
                                    },
                                ),
                                dcc.Dropdown(
                                    id="lookup-compare",
                                    options=[
                                        {
                                            "label": "Average",
                                            "value": "__average__",
                                        },
                                    ]
                                    + self._artist_options,
                                    value=None,
                                    placeholder="Compare with...",
                                    searchable=True,
                                    style={"backgroundColor": CARD_BG},
                                ),
                            ],
                            md=5,
                        ),
                    ],
                    className="mb-4",
                ),
                html.Div(id="lookup-content"),
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register lookup tab callbacks.

        :param app: Dash app instance
        """

        @app.callback(
            [
                Output("lookup-search", "options"),
                Output("lookup-compare", "options"),
            ],
            Input("lookup-type", "value"),
        )
        def update_search_options(search_type: str):
            if search_type == "song":
                opts = self._song_options
            else:
                opts = self._artist_options
            compare_opts = [{"label": "Average", "value": "__average__"}] + opts
            return opts, compare_opts

        @app.callback(
            Output("lookup-content", "children"),
            [
                Input("lookup-type", "value"),
                Input("lookup-search", "value"),
                Input("lookup-compare", "value"),
            ],
        )
        def update_lookup(
            search_type: str,
            value: Optional[str],
            compare_value: Optional[str],
        ):
            if value is None:
                return html.P(
                    "Select an artist or song to view their profile.",
                    style={"color": TEXT_SECONDARY},
                )
            if search_type == "artist":
                return self._build_artist_profile(value, compare_value)
            return self._build_song_profile(value, compare_value)

    # ── Artist profile ───────────────────────────────────────────────────

    def _build_artist_profile(
        self, artist_name: str, compare_with: Optional[str] = None
    ) -> html.Div:
        """Build a full listening profile for an artist.

        :param artist_name: Artist name to look up
        :param compare_with: Optional second artist or '__average__'
        :return: Div with artist profile
        """
        pc = self._precomputed
        summary = pc["artist_summary"]
        row = summary[summary["artistName"] == artist_name]

        if row.empty:
            return html.P(
                f"No data found for '{artist_name}'.",
                style={"color": TEXT_SECONDARY},
            )

        row = row.iloc[0]
        total_hours = row["total_ms"] / 3_600_000
        total_plays_count = int(row["total_plays"])
        unique_songs = int(row["unique_songs"])
        first_listen = pd.to_datetime(row["first_listen"])
        last_listen = pd.to_datetime(row["last_listen"])

        yearly = pc["artist_yearly"]
        artist_yearly = yearly[yearly["artistName"] == artist_name]
        if not artist_yearly.empty:
            top_year = artist_yearly.loc[artist_yearly["plays"].idxmax(), "year"]
            top_year_count = int(artist_yearly["plays"].max())
        else:
            top_year = "N/A"
            top_year_count = 0

        stat_cards = create_stat_cards_row(
            [
                create_stat_card("Total Hours", f"{total_hours:.1f}", highlight=True),
                create_stat_card("Total Plays", format_number(total_plays_count)),
                create_stat_card("Unique Songs", format_number(unique_songs)),
                create_stat_card("Top Year", f"{top_year}", f"{top_year_count} plays"),
                create_stat_card(
                    "First Listen",
                    first_listen.strftime("%B %Y"),
                ),
            ]
        )

        monthly = pc["artist_monthly"]
        artist_monthly = monthly[monthly["artistName"] == artist_name].sort_values(
            "month_str"
        )
        hour_day = pc["artist_hour_day"]
        artist_hd = hour_day[hour_day["artistName"] == artist_name]

        children = [
            html.H3(
                artist_name,
                style={
                    "color": ACCENT,
                    "fontWeight": "700",
                    "marginBottom": "16px",
                },
            ),
            stat_cards,
            create_section_header("Monthly Plays"),
            self._build_monthly_area_chart(artist_monthly, artist_name, compare_with),
            create_section_header("Listening Heatmap (Hour x Day)"),
            self._build_hour_day_heatmap_precomputed(artist_hd),
            create_section_header("Yearly Breakdown"),
            self._build_yearly_bar(artist_yearly, artist_name, compare_with),
            create_section_header(f"Top {_TOP_N} Songs"),
            self._build_top_songs_for_artist(artist_name),
            create_section_header("Songs × Year"),
            self._build_artist_songs_by_year(artist_name),
        ]

        return html.Div(children)

    # ── Song profile ─────────────────────────────────────────────────────

    def _build_song_profile(
        self, song_key: str, compare_with: Optional[str] = None
    ) -> html.Div:
        """Build a full listening profile for a song.

        :param song_key: "artist|||track" key string
        :param compare_with: Optional second song key or '__average__'
        :return: Div with song profile
        """
        parts = song_key.split("|||")
        if len(parts) != 2:
            return html.P("Invalid selection.", style={"color": TEXT_SECONDARY})

        artist_name, track_name = parts
        pc = self._precomputed
        summary = pc["song_summary"]
        row = summary[
            (summary["artistName"] == artist_name)
            & (summary["trackName"] == track_name)
        ]

        if row.empty:
            return html.P(
                f"No data found for '{track_name}' by {artist_name}.",
                style={"color": TEXT_SECONDARY},
            )

        row = row.iloc[0]
        total_hours = row["total_ms"] / 3_600_000
        total_plays_count = int(row["total_plays"])
        first_listen = pd.to_datetime(row["first_listen"])

        yearly = pc["song_yearly"]
        song_yearly = yearly[
            (yearly["artistName"] == artist_name) & (yearly["trackName"] == track_name)
        ]
        if not song_yearly.empty:
            top_year = song_yearly.loc[song_yearly["plays"].idxmax(), "year"]
        else:
            top_year = "N/A"

        stat_cards = create_stat_cards_row(
            [
                create_stat_card("Total Hours", f"{total_hours:.1f}", highlight=True),
                create_stat_card("Total Plays", format_number(total_plays_count)),
                create_stat_card("Top Year", f"{top_year}"),
                create_stat_card(
                    "First Listen",
                    first_listen.strftime("%B %Y"),
                ),
            ]
        )

        monthly = pc["song_monthly"]
        song_monthly = monthly[
            (monthly["artistName"] == artist_name)
            & (monthly["trackName"] == track_name)
        ].sort_values("month_str")

        hour_day = pc["song_hour_day"]
        song_hd = hour_day[
            (hour_day["artistName"] == artist_name)
            & (hour_day["trackName"] == track_name)
        ]

        children = [
            html.H3(
                track_name,
                style={
                    "color": ACCENT,
                    "fontWeight": "700",
                    "marginBottom": "4px",
                },
            ),
            html.P(
                artist_name,
                style={
                    "color": TEXT_SECONDARY,
                    "fontSize": "16px",
                    "marginBottom": "16px",
                },
            ),
            stat_cards,
            create_section_header("Monthly Plays"),
            self._build_monthly_area_chart_song(
                song_monthly, artist_name, track_name, compare_with
            ),
            create_section_header("Listening Heatmap (Hour x Day)"),
            self._build_hour_day_heatmap_precomputed(song_hd),
            create_section_header("Yearly Breakdown"),
            self._build_yearly_bar_song(
                song_yearly, artist_name, track_name, compare_with
            ),
        ]

        return html.Div(children)

    # ── Shared chart builders ────────────────────────────────────────────

    def _build_monthly_area_chart(
        self,
        artist_monthly: pd.DataFrame,
        artist_name: str,
        compare_with: Optional[str],
    ) -> dcc.Graph:
        """Build a monthly area chart for an artist (Item 20).

        Optionally overlay comparison artist or average.

        :param artist_monthly: Pre-filtered artist monthly data
        :param artist_name: Primary artist name
        :param compare_with: Optional comparison target
        :return: Plotly Graph component
        """
        fig = go.Figure()

        fig.add_trace(
            go.Scatter(
                x=artist_monthly["month_str"],
                y=artist_monthly["plays"],
                name=artist_name,
                fill="tozeroy",
                line=dict(color=ACCENT, width=2),
                fillcolor="rgba(34, 211, 238, 0.2)",
                hovertemplate=(
                    f"{artist_name}<br>%{{x}}<br>%{{y}} plays<extra></extra>"
                ),
            )
        )

        if compare_with and compare_with != "__average__":
            comp_monthly = self._precomputed["artist_monthly"]
            comp_data = comp_monthly[
                comp_monthly["artistName"] == compare_with
            ].sort_values("month_str")
            if not comp_data.empty:
                fig.add_trace(
                    go.Scatter(
                        x=comp_data["month_str"],
                        y=comp_data["plays"],
                        name=compare_with,
                        fill="tozeroy",
                        line=dict(color=CHART_COLOURS[1], width=2),
                        fillcolor="rgba(176, 38, 255, 0.15)",
                        hovertemplate=(
                            f"{compare_with}<br>%{{x}}<br>%{{y}} plays<extra></extra>"
                        ),
                    )
                )
        elif compare_with == "__average__":
            avg = self._precomputed["global_avg_plays_per_month"]
            fig.add_hline(
                y=avg,
                line_dash="dash",
                line_color=CHART_COLOURS[3],
                annotation_text=f"Avg ({avg:.0f}/mo)",
                annotation_font_color=CHART_COLOURS[3],
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None, tickangle=45, dtick=6),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            legend=dict(font=dict(size=11)),
            height=350,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_monthly_area_chart_song(
        self,
        song_monthly: pd.DataFrame,
        artist_name: str,
        track_name: str,
        compare_with: Optional[str],
    ) -> dcc.Graph:
        """Build a monthly area chart for a song (Item 20).

        :param song_monthly: Pre-filtered song monthly data
        :param artist_name: Artist name
        :param track_name: Track name
        :param compare_with: Optional comparison target
        :return: Plotly Graph component
        """
        fig = go.Figure()

        fig.add_trace(
            go.Scatter(
                x=song_monthly["month_str"],
                y=song_monthly["plays"],
                name=track_name[:30],
                fill="tozeroy",
                line=dict(color=ACCENT, width=2),
                fillcolor="rgba(34, 211, 238, 0.2)",
                hovertemplate=(
                    f"{track_name}<br>%{{x}}<br>%{{y}} plays<extra></extra>"
                ),
            )
        )

        if compare_with and compare_with not in ("__average__", None):
            comp_parts = compare_with.split("|||")
            if len(comp_parts) == 2:
                comp_artist, comp_track = comp_parts
                comp_monthly = self._precomputed["song_monthly"]
                comp_data = comp_monthly[
                    (comp_monthly["artistName"] == comp_artist)
                    & (comp_monthly["trackName"] == comp_track)
                ].sort_values("month_str")
                if not comp_data.empty:
                    fig.add_trace(
                        go.Scatter(
                            x=comp_data["month_str"],
                            y=comp_data["plays"],
                            name=comp_track[:30],
                            fill="tozeroy",
                            line=dict(color=CHART_COLOURS[1], width=2),
                            fillcolor="rgba(176, 38, 255, 0.15)",
                            hovertemplate=(
                                f"{comp_track}<br>%{{x}}<br>%{{y}} plays<extra></extra>"
                            ),
                        )
                    )
        elif compare_with == "__average__":
            avg = self._precomputed["global_avg_plays_per_month"]
            # Average per song is much lower — scale to total songs
            songs_count = self._precomputed["song_summary"]["trackName"].nunique()
            song_avg = avg / max(songs_count, 1) * 100  # rough normalisation
            fig.add_hline(
                y=song_avg,
                line_dash="dash",
                line_color=CHART_COLOURS[3],
                annotation_text=f"Avg song (~{song_avg:.1f}/mo)",
                annotation_font_color=CHART_COLOURS[3],
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None, tickangle=45, dtick=6),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            legend=dict(font=dict(size=11)),
            height=350,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_hour_day_heatmap_precomputed(
        self, hour_day_data: pd.DataFrame
    ) -> dcc.Graph:
        """Build a 7x24 heatmap from pre-computed hour/day data.

        :param hour_day_data: Pre-filtered hour×day DataFrame
        :return: Plotly Graph component
        """
        day_names = [
            "Monday",
            "Tuesday",
            "Wednesday",
            "Thursday",
            "Friday",
            "Saturday",
            "Sunday",
        ]
        hours = list(range(24))

        # Build full grid
        full_grid = pd.DataFrame(
            list(itertools.product(range(7), hours)),
            columns=["day_num", "hour"],
        )

        if hour_day_data.empty:
            merged = full_grid.copy()
            merged["plays"] = 0
        else:
            agg = (
                hour_day_data.groupby(["day_num", "hour"])["plays"].sum().reset_index()
            )
            merged = full_grid.merge(agg, on=["day_num", "hour"], how="left")
            merged["plays"] = merged["plays"].fillna(0)

        z_matrix = []
        for d in range(7):
            day_data = merged[merged["day_num"] == d].sort_values("hour")
            z_matrix.append(day_data["plays"].tolist())

        fig = go.Figure()
        fig.add_trace(
            go.Heatmap(
                z=z_matrix,
                x=[f"{h}:00" for h in hours],
                y=day_names,
                colorscale=[
                    [0, DARK_SURFACE],
                    [0.5, "rgba(34, 211, 238, 0.5)"],
                    [1, ACCENT],
                ],
                showscale=False,
                hovertemplate="%{y} %{x}<br>%{z} plays<extra></extra>",
                xgap=2,
                ygap=2,
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(title=None, showgrid=False),
            yaxis=dict(title=None, showgrid=False, autorange="reversed"),
            height=260,
            margin=dict(l=100, r=20, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_yearly_bar(
        self,
        artist_yearly: pd.DataFrame,
        artist_name: str,
        compare_with: Optional[str],
    ) -> dcc.Graph:
        """Build a bar chart of yearly play counts with optional comparison.

        :param artist_yearly: Pre-filtered artist yearly data
        :param artist_name: Primary artist name
        :param compare_with: Optional comparison target
        :return: Plotly Graph component
        """
        fig = go.Figure()

        fig.add_trace(
            go.Bar(
                x=artist_yearly["year"],
                y=artist_yearly["plays"],
                name=artist_name,
                marker_color=ACCENT,
                hovertemplate=(
                    f"{artist_name}<br>%{{x}}<br>%{{y:,}} plays<extra></extra>"
                ),
            )
        )

        if compare_with and compare_with != "__average__":
            comp_yearly = self._precomputed["artist_yearly"]
            comp_data = comp_yearly[comp_yearly["artistName"] == compare_with]
            if not comp_data.empty:
                fig.add_trace(
                    go.Bar(
                        x=comp_data["year"],
                        y=comp_data["plays"],
                        name=compare_with,
                        marker_color=CHART_COLOURS[1],
                        hovertemplate=(
                            f"{compare_with}<br>%{{x}}<br>%{{y:,}} plays<extra></extra>"
                        ),
                    )
                )
                fig.update_layout(barmode="group")

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None, dtick=1),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            legend=dict(font=dict(size=11)),
            height=300,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_yearly_bar_song(
        self,
        song_yearly: pd.DataFrame,
        artist_name: str,
        track_name: str,
        compare_with: Optional[str],
    ) -> dcc.Graph:
        """Build a bar chart of yearly play counts for a song with optional comparison.

        :param song_yearly: Pre-filtered song yearly data
        :param artist_name: Artist name
        :param track_name: Track name
        :param compare_with: Optional comparison target
        :return: Plotly Graph component
        """
        fig = go.Figure()

        fig.add_trace(
            go.Bar(
                x=song_yearly["year"],
                y=song_yearly["plays"],
                name=track_name[:30],
                marker_color=ACCENT,
                hovertemplate=(
                    f"{track_name}<br>%{{x}}<br>%{{y:,}} plays<extra></extra>"
                ),
            )
        )

        if compare_with and compare_with not in ("__average__", None):
            comp_parts = compare_with.split("|||")
            if len(comp_parts) == 2:
                comp_artist, comp_track = comp_parts
                comp_yearly = self._precomputed["song_yearly"]
                comp_data = comp_yearly[
                    (comp_yearly["artistName"] == comp_artist)
                    & (comp_yearly["trackName"] == comp_track)
                ]
                if not comp_data.empty:
                    fig.add_trace(
                        go.Bar(
                            x=comp_data["year"],
                            y=comp_data["plays"],
                            name=comp_track[:30],
                            marker_color=CHART_COLOURS[1],
                            hovertemplate=(
                                f"{comp_track}<br>"
                                "%{x}<br>"
                                "%{y:,} plays<extra></extra>"
                            ),
                        )
                    )
                    fig.update_layout(barmode="group")

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None, dtick=1),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            legend=dict(font=dict(size=11)),
            height=300,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_top_songs_for_artist(self, artist_name: str) -> dcc.Graph:
        """Build horizontal bar of top 20 songs for a specific artist (Item 19).

        :param artist_name: Artist name
        :return: Plotly Graph component
        """
        song_year = self._precomputed["artist_song_year"]
        artist_songs = song_year[song_year["artistName"] == artist_name]

        if artist_songs.empty:
            return dcc.Graph(
                figure=go.Figure().update_layout(**PLOTLY_LAYOUT, height=200),
                config={"displayModeBar": False},
            )

        # Get top 20 songs by total plays
        song_totals = (
            artist_songs.groupby("trackName")["plays"]
            .sum()
            .reset_index()
            .nlargest(_TOP_N, "plays")
        )
        top_song_names = song_totals["trackName"].tolist()

        colours = generate_bar_colours(len(top_song_names))
        top_df = song_totals.iloc[::-1]

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=top_df["plays"],
                y=top_df["trackName"],
                orientation="h",
                marker_color=list(reversed(colours[: len(top_df)])),
                hovertemplate="%{y}<br>%{x:,} plays<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(showgrid=False, title=None),
            showlegend=False,
            height=max(30 * _TOP_N, 400),
            margin=dict(l=200, r=20, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_artist_songs_by_year(self, artist_name: str) -> dcc.Graph:
        """Build stacked bar: top songs as segments by year (Item 21).

        X-axis is year, each segment is a song, stacked to show total.
        Top 8 songs shown individually, rest grouped as "Other".

        :param artist_name: Artist name
        :return: Plotly Graph component
        """
        song_year = self._precomputed["artist_song_year"]
        artist_data = song_year[song_year["artistName"] == artist_name]

        if artist_data.empty:
            return dcc.Graph(
                figure=go.Figure().update_layout(**PLOTLY_LAYOUT, height=200),
                config={"displayModeBar": False},
            )

        # Top 8 songs by total plays
        song_totals = artist_data.groupby("trackName")["plays"].sum().reset_index()
        top_songs = song_totals.nlargest(8, "plays")["trackName"].tolist()
        years = sorted(artist_data["year"].unique())

        fig = go.Figure()

        for i, song in enumerate(top_songs):
            song_data = artist_data[artist_data["trackName"] == song]
            year_map = dict(zip(song_data["year"], song_data["plays"]))
            values = [int(year_map.get(y, 0)) for y in years]

            fig.add_trace(
                go.Bar(
                    x=years,
                    y=values,
                    name=song[:30],
                    marker_color=CHART_COLOURS[i % len(CHART_COLOURS)],
                    hovertemplate=(
                        f"{song[:30]}<br>%{{x}}<br>%{{y:,}} plays<extra></extra>"
                    ),
                )
            )

        # "Other" category
        other_data = artist_data[~artist_data["trackName"].isin(top_songs)]
        if not other_data.empty:
            other_by_year = other_data.groupby("year")["plays"].sum()
            other_values = [int(other_by_year.get(y, 0)) for y in years]
            fig.add_trace(
                go.Bar(
                    x=years,
                    y=other_values,
                    name="Other",
                    marker_color=CARD_BORDER,
                    hovertemplate="Other<br>%{x}<br>%{y:,} plays<extra></extra>",
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title=None, dtick=1),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            legend=dict(font=dict(size=10)),
            height=400,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    # ── Option builders ──────────────────────────────────────────────────

    def _build_artist_options(self) -> list[dict]:
        """Build dropdown options for artist search.

        :return: List of label/value dicts sorted by play count
        """
        artists = self._data.get("plays_per_artist", pd.DataFrame())
        if artists.empty:
            return []

        return [
            {"label": row["artistName"], "value": row["artistName"]}
            for _, row in artists.head(500).iterrows()
        ]

    def _build_song_options(self) -> list[dict]:
        """Build dropdown options for song search.

        :return: List of label/value dicts sorted by play count
        """
        songs = self._data.get("plays_per_song", pd.DataFrame())
        if songs.empty:
            return []

        return [
            {
                "label": f"{row['trackName']} - {row['artistName']}",
                "value": f"{row['artistName']}|||{row['trackName']}",
            }
            for _, row in songs.head(500).iterrows()
        ]
