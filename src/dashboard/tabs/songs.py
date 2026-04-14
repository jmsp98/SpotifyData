"""Songs deep-dive tab — top songs, trends, listening patterns, and lifecycle.

Implements Items 16-18 from Round 2 feedback (for songs):
 16. Performance fix — pre-filter to songs with 3+ plays
 17. Redesigned plots (stacked bar, heatmap, bump chart, completion, lifecycle)
 18. Fixed top N to 20 (removed dropdown selector)
"""

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from dash import html, dcc
import dash

from src.dashboard.theme import (
    CHART_COLOURS,
    DARK_SURFACE,
    GREEN,
    PLOTLY_LAYOUT,
    AXIS_STYLE,
    WHITE,
    TEXT_SECONDARY,
    CARD_BG,
    CARD_BORDER,
    DEFAULT_MARGIN,
)
from src.dashboard.components import (
    create_section_header,
    format_number,
    format_song_label,
    generate_bar_colours,
)

# Minimum plays for a song to appear in analysis (Item 16)
_MIN_PLAYS_THRESHOLD = 3
_TOP_N = 20


class SongsTab:
    """Songs deep-dive with table, temporal charts, and lifecycle analysis.

    Visualisations:
      - Top 20 songs table
      - Top 20 stacked bar (absolute plays per year)
      - Top 20 normalised stacked bar (proportional year breakdown)
      - Song heatmap (daily listening intensity, rolling 30-day avg)
      - Song completion patterns
      - Song lifecycle arcs
      - One-hit vs sustained scatter
    """

    def __init__(self, data: dict) -> None:
        self._data = data
        # Pre-compute filtered data (Item 16)
        self._songs_df = self._prefilter_songs()

    def _prefilter_songs(self) -> pd.DataFrame:
        """Filter songs to those with enough plays to be meaningful.

        :return: Filtered plays_per_song DataFrame
        """
        df = self._data["plays_per_song"]
        return df[df["play_count"] >= _MIN_PLAYS_THRESHOLD]

    def get_layout(self, start_date: str = None, end_date: str = None) -> html.Div:
        """Build the Songs tab layout with fixed top-20.

        :param start_date: Optional global date-range start
        :param end_date: Optional global date-range end
        :return: Div containing songs tab content
        """
        return html.Div(
            [
                html.H2(
                    "Songs",
                    style={"color": WHITE, "marginBottom": "20px", "fontWeight": "700"},
                ),
                self._build_content(),
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register song tab callbacks.

        :param app: Dash app instance
        """
        # No callbacks needed — top N is fixed at 20
        pass

    def _build_content(self) -> html.Div:
        """Build the full songs tab content.

        :return: Div with all song visualisations
        """
        songs_year = self._data["plays_per_year"]
        songs_month = self._data["plays_per_month"]
        song_listening = self._data.get("song_listening_per_song", pd.DataFrame())

        top_songs = self._songs_df.nlargest(_TOP_N, "play_count")
        top_keys = list(zip(top_songs["artistName"], top_songs["trackName"]))

        children = [
            create_section_header(f"Top {_TOP_N} Songs"),
            self._build_songs_table(top_songs),
            create_section_header("Top Songs — Plays by Year"),
            self._build_stacked_bar(songs_year, top_keys),
            create_section_header("Top Songs — Proportional Year Breakdown"),
            self._build_normalised_stacked_bar(songs_year, top_keys),
            create_section_header("Song Heatmap"),
            self._build_song_heatmap(songs_month, top_keys),
        ]

        if not song_listening.empty:
            children.extend(
                [
                    create_section_header("Song Completion Patterns"),
                    self._build_completion_chart(song_listening),
                ]
            )

        children.extend(
            [
                create_section_header("Song Lifecycle"),
                self._build_lifecycle_chart(songs_month, top_keys[:10]),
                create_section_header("One-hit vs Sustained"),
                self._build_onehit_scatter(songs_month, top_keys),
            ]
        )

        return html.Div(children)

    # ── Chart builders ───────────────────────────────────────────────────

    def _build_songs_table(self, songs: pd.DataFrame) -> html.Div:
        """Build a rich styled table of top songs.

        :param songs: Top songs DataFrame
        :return: Div with styled table
        """
        rows = []
        for rank, (_, row) in enumerate(songs.iterrows(), 1):
            rows.append(
                html.Tr(
                    [
                        html.Td(
                            str(rank),
                            style={
                                "color": GREEN,
                                "fontWeight": "700",
                                "width": "40px",
                            },
                        ),
                        html.Td(
                            row["trackName"],
                            style={"color": WHITE, "fontWeight": "600"},
                        ),
                        html.Td(row["artistName"], style={"color": TEXT_SECONDARY}),
                        html.Td(
                            format_number(int(row["play_count"])),
                            style={"color": TEXT_SECONDARY},
                        ),
                    ],
                    style={
                        "borderBottom": f"1px solid {CARD_BORDER}",
                        "cursor": "pointer",
                    },
                )
            )

        table = html.Table(
            [
                html.Thead(
                    html.Tr(
                        [
                            html.Th(
                                "#", style={"color": TEXT_SECONDARY, "width": "40px"}
                            ),
                            html.Th("Song", style={"color": TEXT_SECONDARY}),
                            html.Th("Artist", style={"color": TEXT_SECONDARY}),
                            html.Th("Plays", style={"color": TEXT_SECONDARY}),
                        ],
                        style={"borderBottom": f"2px solid {CARD_BORDER}"},
                    )
                ),
                html.Tbody(rows),
            ],
            style={
                "width": "100%",
                "borderCollapse": "collapse",
                "fontSize": "14px",
            },
        )

        return html.Div(
            table,
            style={
                "backgroundColor": CARD_BG,
                "borderRadius": "8px",
                "padding": "16px",
                "border": f"1px solid {CARD_BORDER}",
                "overflowX": "auto",
            },
        )

    def _build_stacked_bar(
        self,
        songs_year: pd.DataFrame,
        top_keys: list[tuple[str, str]],
    ) -> dcc.Graph:
        """Build stacked horizontal bar chart of top songs (absolute plays per year).

        Mirrors the approach from the artists tab stacked bar.

        :param songs_year: Yearly song plays DataFrame (artistName, trackName, year, plays)
        :param top_keys: Ordered list of (artist, track) tuples
        :return: Plotly Graph component
        """
        years = sorted(songs_year["year"].unique())
        labels = [format_song_label(track, artist) for artist, track in top_keys]
        fig = go.Figure()

        for i, year in enumerate(years):
            year_data = songs_year[songs_year["year"] == year]
            # Build a lookup dict: (artist, track) -> plays
            year_map = {}
            for _, r in year_data.iterrows():
                year_map[(r["artistName"], r["trackName"])] = int(r["plays"])

            values = [year_map.get(key, 0) for key in reversed(top_keys)]

            fig.add_trace(
                go.Bar(
                    x=values,
                    y=list(reversed(labels)),
                    orientation="h",
                    name=str(year),
                    marker_color=CHART_COLOURS[i % len(CHART_COLOURS)],
                    hovertemplate=(
                        f"{year}<br>" "%{y}<br>" "%{x:,} plays<extra></extra>"
                    ),
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(showgrid=False, title=None),
            legend=dict(font=dict(size=10), orientation="h", y=-0.12),
            height=max(40 * len(top_keys), 500),
            margin=dict(l=200, r=20, t=10, b=50),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_normalised_stacked_bar(
        self,
        songs_year: pd.DataFrame,
        top_keys: list[tuple[str, str]],
    ) -> dcc.Graph:
        """Build normalised (0-100%) horizontal stacked bar for year proportions.

        :param songs_year: Yearly song plays DataFrame
        :param top_keys: Ordered list of (artist, track) tuples
        :return: Plotly Graph component
        """
        years = sorted(songs_year["year"].unique())
        labels = [format_song_label(track, artist) for artist, track in top_keys]

        # Calculate totals per song for normalisation
        totals = {}
        for key in top_keys:
            artist, track = key
            song_data = songs_year[
                (songs_year["artistName"] == artist)
                & (songs_year["trackName"] == track)
            ]
            totals[key] = max(song_data["plays"].sum(), 1)

        fig = go.Figure()
        for i, year in enumerate(years):
            year_data = songs_year[songs_year["year"] == year]
            year_map = {}
            for _, r in year_data.iterrows():
                year_map[(r["artistName"], r["trackName"])] = int(r["plays"])

            values = [
                year_map.get(key, 0) / totals[key] * 100 for key in reversed(top_keys)
            ]

            fig.add_trace(
                go.Bar(
                    x=values,
                    y=list(reversed(labels)),
                    orientation="h",
                    name=str(year),
                    marker_color=CHART_COLOURS[i % len(CHART_COLOURS)],
                    hovertemplate=(f"{year}<br>" "%{y}<br>" "%{x:.1f}%<extra></extra>"),
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title="% of Total Plays", range=[0, 100]),
            yaxis=dict(showgrid=False, title=None),
            legend=dict(font=dict(size=10), orientation="h", y=-0.12),
            height=max(40 * len(top_keys), 500),
            margin=dict(l=200, r=20, t=10, b=50),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_song_heatmap(
        self,
        songs_month: pd.DataFrame,
        top_keys: list[tuple[str, str]],
    ) -> dcc.Graph:
        """Build a heatmap of monthly listening intensity for top songs.

        Uses self-normalisation per song (0-1 scale) like the artist heatmap.

        :param songs_month: Monthly song plays DataFrame (artistName, trackName, month, plays)
        :param top_keys: List of (artist, track) tuples
        :return: Plotly Graph component
        """
        fig = go.Figure()

        for i, (artist, track) in enumerate(top_keys):
            song_data = songs_month[
                (songs_month["artistName"] == artist)
                & (songs_month["trackName"] == track)
            ].copy()

            if song_data.empty:
                continue

            song_data["month_str"] = song_data["month"].astype(str)
            song_data = song_data.sort_values("month_str")

            # Self-normalise to 0-1
            max_val = song_data["plays"].max()
            if max_val > 0:
                song_data["normalised"] = song_data["plays"] / max_val
            else:
                song_data["normalised"] = 0

            label = format_song_label(track, artist).replace("<br>", " ")

            fig.add_trace(
                go.Heatmap(
                    x=song_data["month_str"],
                    y=[label] * len(song_data),
                    z=song_data["normalised"],
                    colorscale=[
                        [0, DARK_SURFACE],
                        [1, CHART_COLOURS[i % len(CHART_COLOURS)]],
                    ],
                    showscale=False,
                    hovertemplate=(
                        f"{track} - {artist}<br>"
                        "%{x}<br>"
                        "%{customdata} plays"
                        "<extra></extra>"
                    ),
                    customdata=song_data["plays"],
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None, tickangle=45, dtick=6),
            yaxis=dict(showgrid=False, title=None, autorange="reversed"),
            height=max(30 * len(top_keys), 300),
            margin=dict(l=220, r=20, t=10, b=60),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_completion_chart(self, song_listening: pd.DataFrame) -> dcc.Graph:
        """Build per-song completion distribution for top songs.

        :param song_listening: Per-song listening distribution DataFrame
        :return: Plotly Graph component
        """
        if song_listening.empty or "song_name" not in song_listening.columns:
            return dcc.Graph(
                figure=go.Figure().update_layout(**PLOTLY_LAYOUT, height=200),
                config={"displayModeBar": False},
            )

        # Show top 5 songs by total_plays
        top5 = song_listening.nlargest(5, "total_plays")
        bin_cols = [c for c in top5.columns if c.endswith("%")]

        fig = go.Figure()
        for i, (_, row) in enumerate(top5.iterrows()):
            values = [int(row[col]) for col in bin_cols]
            fig.add_trace(
                go.Bar(
                    x=bin_cols,
                    y=values,
                    name=str(row["song_name"])[:40],
                    marker_color=CHART_COLOURS[i % len(CHART_COLOURS)],
                    opacity=0.8,
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="group",
            xaxis=dict(**AXIS_STYLE, title="Completion %", tickangle=45, dtick=4),
            yaxis=dict(**AXIS_STYLE, title="Listens"),
            legend=dict(font=dict(size=10)),
            height=350,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_lifecycle_chart(
        self,
        songs_month: pd.DataFrame,
        top_keys: list[tuple[str, str]],
    ) -> dcc.Graph:
        """Build lifecycle charts for top songs showing rise and fall over time.

        :param songs_month: Monthly plays DataFrame
        :param top_keys: Top song (artist, track) tuples to plot
        :return: Plotly Graph component
        """
        fig = go.Figure()

        for i, (artist, track) in enumerate(top_keys):
            song_data = songs_month[
                (songs_month["artistName"] == artist)
                & (songs_month["trackName"] == track)
            ].copy()

            if song_data.empty:
                continue

            song_data["month_str"] = song_data["month"].astype(str)
            song_data = song_data.sort_values("month_str")

            fig.add_trace(
                go.Scatter(
                    x=song_data["month_str"],
                    y=song_data["plays"],
                    name=f"{track[:30]}",
                    line=dict(color=CHART_COLOURS[i % len(CHART_COLOURS)], width=2),
                    hovertemplate=(
                        f"{track} - {artist}<br>" "%{x}: %{y} plays<extra></extra>"
                    ),
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None, tickangle=45, dtick=6),
            yaxis=dict(**AXIS_STYLE, title="Monthly Plays"),
            legend=dict(font=dict(size=10)),
            height=400,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_onehit_scatter(
        self,
        songs_month: pd.DataFrame,
        top_keys: list[tuple[str, str]],
    ) -> dcc.Graph:
        """Build scatter plot: peak month plays vs months with plays.

        Top-right = sustained favourites, top-left = one-hit obsessions.

        :param songs_month: Monthly plays DataFrame
        :param top_keys: Top song (artist, track) tuples to analyse
        :return: Plotly Graph component
        """
        # Extend to top 50 filtered songs for richer scatter
        all_songs = self._songs_df.nlargest(50, "play_count")
        scatter_keys = list(zip(all_songs["artistName"], all_songs["trackName"]))

        points = []
        for artist, track in scatter_keys:
            song_data = songs_month[
                (songs_month["artistName"] == artist)
                & (songs_month["trackName"] == track)
            ]

            if song_data.empty:
                continue

            peak = int(song_data["plays"].max())
            months_active = len(song_data[song_data["plays"] > 0])
            points.append(
                {
                    "label": f"{track} - {artist}",
                    "peak": peak,
                    "months": months_active,
                }
            )

        if not points:
            return dcc.Graph(
                figure=go.Figure().update_layout(**PLOTLY_LAYOUT, height=300),
                config={"displayModeBar": False},
            )

        pdf = pd.DataFrame(points)
        colours = generate_bar_colours(len(pdf))

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=pdf["months"],
                y=pdf["peak"],
                mode="markers",
                marker=dict(
                    color=colours[: len(pdf)],
                    size=10,
                    opacity=0.8,
                    line=dict(width=1, color=WHITE),
                ),
                text=pdf["label"],
                hovertemplate=(
                    "%{text}<br>"
                    "Peak: %{y} plays/month<br>"
                    "Active: %{x} months"
                    "<extra></extra>"
                ),
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title="Months Active"),
            yaxis=dict(**AXIS_STYLE, title="Peak Month Plays"),
            showlegend=False,
            height=400,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})
