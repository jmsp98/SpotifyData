"""Artists deep-dive tab — top artists, trends, rank progression, and diversity.

Implements Items 16-18 from Round 2 feedback:
 16. Performance fix — pre-filter to artists with 5+ plays
 17. Redesigned plots based on original notebooks (stacked bar, heatmap, bump)
 18. Fixed top N to 20 (removed dropdown selector)
"""

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from dash import html, dcc, Input, Output
import dash_bootstrap_components as dbc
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
    generate_bar_colours,
)

# Minimum plays for an artist to appear in analysis (Item 16)
_MIN_PLAYS_THRESHOLD = 5
_TOP_N = 20


class ArtistsTab:
    """Artists deep-dive with table, temporal charts, and diversity metrics.

    Visualisations:
      - Top 20 artists table
      - Top 20 stacked bar (absolute plays per year)
      - Top 20 normalised stacked bar (proportional year breakdown)
      - Artist heatmap (daily listening intensity, rolling 30-day avg)
      - Rank progression (bump chart)
      - Role breakdown (primary / featured / remix)
      - Artist diversity over time (entropy)
    """

    def __init__(self, data: dict) -> None:
        self._data = data
        # Pre-compute filtered data (Item 16)
        self._artists_df = self._prefilter_artists()

    def _prefilter_artists(self) -> pd.DataFrame:
        """Filter artists to those with enough plays to be meaningful.

        :return: Filtered plays_per_artist DataFrame
        """
        df = self._data["plays_per_artist"]
        return df[df["play_count"] >= _MIN_PLAYS_THRESHOLD]

    def get_layout(self, start_date: str = None, end_date: str = None) -> html.Div:
        """Build the Artists tab layout with fixed top-20.

        :param start_date: Optional global date-range start
        :param end_date: Optional global date-range end
        :return: Div containing artists tab content
        """
        return html.Div(
            [
                html.H2(
                    "Artists",
                    style={"color": WHITE, "marginBottom": "20px", "fontWeight": "700"},
                ),
                self._build_content(),
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register artist tab callbacks.

        :param app: Dash app instance
        """
        # No callbacks needed — top N is fixed at 20
        pass

    def _build_content(self) -> html.Div:
        """Build the full artists tab content.

        :return: Div with all artist visualisations
        """
        artists_year = self._data["plays_per_artist_year"]
        artists_month = self._data["plays_per_artist_month"]
        catalog = self._data.get("artist_catalog")

        top_artists = self._artists_df.nlargest(_TOP_N, "play_count")
        top_names = top_artists["artistName"].tolist()

        children = [
            create_section_header(f"Top {_TOP_N} Artists"),
            self._build_artists_table(top_artists),
            create_section_header("Top Artists — Plays by Year"),
            self._build_stacked_bar(artists_year, top_names),
            create_section_header("Top Artists — Proportional Year Breakdown"),
            self._build_normalised_stacked_bar(artists_year, top_names),
            create_section_header("Artist Heatmap"),
            self._build_artist_heatmap(top_names),
            create_section_header("Rank Progression"),
            self._build_rank_progression(catalog, top_names[:10]),
        ]

        # Role breakdown if featured/remix data exists
        if "featured_artist_plays" in top_artists.columns:
            children.extend(
                [
                    create_section_header("Role Breakdown"),
                    self._build_role_breakdown(top_artists.head(10)),
                ]
            )

        children.extend(
            [
                create_section_header("Listening Diversity"),
                self._build_diversity_chart(artists_month),
            ]
        )

        return html.Div(children)

    # ── Chart builders ───────────────────────────────────────────────────

    def _build_artists_table(self, artists: pd.DataFrame) -> html.Div:
        """Build a rich styled table of top artists.

        :param artists: Top artists DataFrame
        :return: Div with styled table
        """
        rows = []
        for rank, (_, row) in enumerate(artists.iterrows(), 1):
            name = row["artistName"]
            plays = format_number(int(row["play_count"]))
            hours = f"{row['time_played_mins'] / 60:.1f}h"

            top_song = ""
            if "top1_title" in row and pd.notna(row.get("top1_title")):
                top_song = str(row["top1_title"])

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
                        html.Td(name, style={"color": WHITE, "fontWeight": "600"}),
                        html.Td(plays, style={"color": TEXT_SECONDARY}),
                        html.Td(hours, style={"color": TEXT_SECONDARY}),
                        html.Td(
                            top_song,
                            style={
                                "color": TEXT_SECONDARY,
                                "fontSize": "12px",
                                "maxWidth": "250px",
                                "overflow": "hidden",
                                "textOverflow": "ellipsis",
                                "whiteSpace": "nowrap",
                            },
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
                            html.Th("Artist", style={"color": TEXT_SECONDARY}),
                            html.Th("Plays", style={"color": TEXT_SECONDARY}),
                            html.Th("Hours", style={"color": TEXT_SECONDARY}),
                            html.Th("Top Song", style={"color": TEXT_SECONDARY}),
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
        self, artists_year: pd.DataFrame, top_names: list[str]
    ) -> dcc.Graph:
        """Build stacked horizontal bar chart of top artists (absolute plays per year).

        Mirrors the original BarchartPlotter from plotting_topn.py.

        :param artists_year: Yearly artist plays DataFrame
        :param top_names: Ordered list of top artist names
        :return: Plotly Graph component
        """
        years = sorted(artists_year["year"].unique())
        fig = go.Figure()

        for i, year in enumerate(years):
            year_data = artists_year[
                (artists_year["year"] == year)
                & (artists_year["artistName"].isin(top_names))
            ]
            year_map = dict(zip(year_data["artistName"], year_data["plays"]))
            values = [int(year_map.get(name, 0)) for name in reversed(top_names)]

            fig.add_trace(
                go.Bar(
                    x=values,
                    y=list(reversed(top_names)),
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
            height=max(35 * len(top_names), 400),
            margin=dict(l=150, r=20, t=10, b=50),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_normalised_stacked_bar(
        self, artists_year: pd.DataFrame, top_names: list[str]
    ) -> dcc.Graph:
        """Build normalised (0-100%) horizontal stacked bar for year proportions.

        Mirrors the bottom subplot of the original BarchartPlotter.

        :param artists_year: Yearly artist plays DataFrame
        :param top_names: Ordered list of top artist names
        :return: Plotly Graph component
        """
        years = sorted(artists_year["year"].unique())

        # Calculate totals per artist for normalisation
        totals = {}
        for name in top_names:
            artist_data = artists_year[artists_year["artistName"] == name]
            totals[name] = max(artist_data["plays"].sum(), 1)

        fig = go.Figure()
        for i, year in enumerate(years):
            year_data = artists_year[
                (artists_year["year"] == year)
                & (artists_year["artistName"].isin(top_names))
            ]
            year_map = dict(zip(year_data["artistName"], year_data["plays"]))
            values = [
                int(year_map.get(name, 0)) / totals[name] * 100
                for name in reversed(top_names)
            ]

            fig.add_trace(
                go.Bar(
                    x=values,
                    y=list(reversed(top_names)),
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
            height=max(35 * len(top_names), 400),
            margin=dict(l=150, r=20, t=10, b=50),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_artist_heatmap(self, top_names: list[str]) -> dcc.Graph:
        """Build a heatmap of daily listening intensity for top artists.

        Uses 30-day rolling average like the original HeatmapPlotter.

        :param top_names: List of artist names
        :return: Plotly Graph component
        """
        artist_day = self._data["plays_per_artist_day"]
        fig = go.Figure()

        for i, name in enumerate(top_names):
            artist_data = artist_day[artist_day["artistName"] == name].copy()
            if artist_data.empty:
                continue

            artist_data["date"] = pd.to_datetime(artist_data["date"])
            artist_data = artist_data.sort_values("date")

            # 30-day rolling average (like original HeatmapPlotter)
            artist_data["smoothed"] = (
                artist_data["time_played_mins"].rolling(30, min_periods=1).mean()
            )
            # Self-normalise to 0-1
            max_val = artist_data["smoothed"].max()
            if max_val > 0:
                artist_data["normalised"] = artist_data["smoothed"] / max_val
            else:
                artist_data["normalised"] = 0

            fig.add_trace(
                go.Heatmap(
                    x=artist_data["date"],
                    y=[name] * len(artist_data),
                    z=artist_data["normalised"],
                    colorscale=[
                        [0, DARK_SURFACE],
                        [1, CHART_COLOURS[i % len(CHART_COLOURS)]],
                    ],
                    showscale=False,
                    hovertemplate=(
                        f"{name}<br>"
                        "%{x|%b %d, %Y}<br>"
                        "%{customdata:.1f} min/day (30d avg)"
                        "<extra></extra>"
                    ),
                    customdata=artist_data["smoothed"],
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None),
            yaxis=dict(showgrid=False, title=None, autorange="reversed"),
            height=max(30 * len(top_names), 300),
            margin=dict(l=150, r=20, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_rank_progression(self, catalog, top_names: list[str]) -> dcc.Graph:
        """Build a bump chart showing artist rank progression by year.

        :param catalog: ArtistCatalog instance
        :param top_names: List of artist names to plot
        :return: Plotly Graph component
        """
        fig = go.Figure()

        if catalog is None:
            fig.update_layout(**PLOTLY_LAYOUT, height=300)
            return dcc.Graph(figure=fig, config={"displayModeBar": False})

        for i, name in enumerate(top_names):
            progression = catalog.rank_progression(name, granularity="year")
            if not progression:
                continue

            years = [p[0] for p in progression]
            ranks = [p[1] for p in progression]

            fig.add_trace(
                go.Scatter(
                    x=years,
                    y=ranks,
                    name=name,
                    mode="lines+markers",
                    line=dict(color=CHART_COLOURS[i % len(CHART_COLOURS)], width=2),
                    marker=dict(size=6),
                    hovertemplate=f"{name}<br>%{{x}}: Rank %{{y}}<extra></extra>",
                    connectgaps=False,
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None),
            yaxis=dict(
                **AXIS_STYLE,
                title="Rank",
                autorange="reversed",
                dtick=5,
            ),
            legend=dict(font=dict(size=11)),
            height=400,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_role_breakdown(self, top_artists: pd.DataFrame) -> dcc.Graph:
        """Build stacked bar chart showing artist role breakdown.

        :param top_artists: Top artists DataFrame with role columns
        :return: Plotly Graph component
        """
        df = top_artists.iloc[::-1].copy()
        roles = []
        for col, label, colour in [
            ("main_artist_plays", "Primary", GREEN),
            ("featured_artist_plays", "Featured", CHART_COLOURS[1]),
            ("remix_artist_plays", "Remix", CHART_COLOURS[2]),
        ]:
            if col in df.columns:
                values = df[col].fillna(0)
                roles.append((label, values, colour))

        fig = go.Figure()
        for label, values, colour in roles:
            fig.add_trace(
                go.Bar(
                    x=values,
                    y=df["artistName"],
                    orientation="h",
                    name=label,
                    marker_color=colour,
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(showgrid=False, title=None),
            legend=dict(font=dict(size=11)),
            height=350,
            margin=dict(l=150, r=20, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_diversity_chart(self, artists_month: pd.DataFrame) -> dcc.Graph:
        """Build a line chart of listening diversity (Shannon entropy) over time.

        :param artists_month: Monthly artist plays DataFrame
        :return: Plotly Graph component
        """
        months = sorted(artists_month["month"].astype(str).unique())
        entropies = []

        for month in months:
            month_data = artists_month[artists_month["month"].astype(str) == month]
            plays = month_data["plays"].values
            total = plays.sum()
            if total == 0:
                entropies.append(0)
                continue
            probs = plays / total
            probs = probs[probs > 0]
            entropy = -np.sum(probs * np.log2(probs))
            entropies.append(entropy)

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=months,
                y=entropies,
                line=dict(color=GREEN, width=2),
                fill="tozeroy",
                fillcolor="rgba(29, 185, 84, 0.15)",
                hovertemplate="%{x}<br>Diversity: %{y:.2f}<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None, tickangle=45, dtick=6),
            yaxis=dict(**AXIS_STYLE, title="Shannon Entropy (bits)"),
            showlegend=False,
            height=300,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})
