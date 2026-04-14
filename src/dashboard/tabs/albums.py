"""Albums deep-dive tab — top albums, trends, track distribution, and completion.

Implements Items 16-18 from Round 2 feedback (for albums):
 16. Performance fix — pre-filter to albums with 3+ plays
 17. Redesigned plots (stacked bar, normalised bar, heatmap, track distribution)
 18. Fixed top N to 20 (removed dropdown selector)
"""

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from dash import html, dcc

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

# Minimum plays for an album to appear in analysis (Item 16)
_MIN_PLAYS_THRESHOLD = 3
_TOP_N = 20


def _format_album_label(album_name: str, artist_name: str) -> str:
    """Format an album label with artist on second line.

    :param album_name: Album name
    :param artist_name: Artist name
    :return: HTML-formatted multi-line label
    """
    return f"{album_name}<br>{artist_name}"


class AlbumsTab:
    """Albums deep-dive with table, temporal charts, track analysis, and completion.

    Visualisations:
      - Top 20 albums table
      - Top 20 stacked bar (absolute plays per year)
      - Top 20 normalised stacked bar (proportional year breakdown)
      - Album heatmap (monthly listening intensity, self-normalised)
      - Album completion (unique tracks listened per album)
      - Album discovery timeline
    """

    def __init__(self, data: dict) -> None:
        self._data = data
        # Pre-compute filtered data (Item 16)
        self._albums_df = self._prefilter_albums()

    def _prefilter_albums(self) -> pd.DataFrame:
        """Filter albums to those with enough plays to be meaningful.

        :return: Filtered plays_per_album DataFrame
        """
        df = self._data.get("plays_per_album", pd.DataFrame())
        if df.empty:
            return df
        return df[df["play_count"] >= _MIN_PLAYS_THRESHOLD]

    def get_layout(self, start_date: str = None, end_date: str = None) -> html.Div:
        """Build the Albums tab layout with fixed top-20.

        :param start_date: Optional global date-range start
        :param end_date: Optional global date-range end
        :return: Div containing albums tab content
        """
        if self._albums_df.empty:
            return html.Div(
                html.P(
                    "No album data available.",
                    style={"color": TEXT_SECONDARY, "fontSize": "16px"},
                ),
            )

        return html.Div(
            [
                html.H2(
                    "Albums",
                    style={"color": WHITE, "marginBottom": "20px", "fontWeight": "700"},
                ),
                self._build_content(),
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register album tab callbacks.

        :param app: Dash app instance
        """
        # No callbacks needed — top N is fixed at 20
        pass

    def _build_content(self) -> html.Div:
        """Build the full albums tab content.

        :return: Div with all album visualisations
        """
        albums_year = self._data.get("plays_per_album_year", pd.DataFrame())
        top_albums = self._albums_df.nlargest(_TOP_N, "play_count")
        top_keys = list(zip(top_albums["albumName"], top_albums["artistName"]))

        children = [
            create_section_header(f"Top {_TOP_N} Albums"),
            self._build_albums_table(top_albums),
        ]

        if not albums_year.empty:
            children.extend(
                [
                    create_section_header("Top Albums — Plays by Year"),
                    self._build_stacked_bar(albums_year, top_keys),
                    create_section_header("Top Albums — Proportional Year Breakdown"),
                    self._build_normalised_stacked_bar(albums_year, top_keys),
                    create_section_header("Album Heatmap"),
                    self._build_album_heatmap(albums_year, top_keys),
                ]
            )

        children.extend(
            [
                create_section_header("Album Completion"),
                self._build_album_completion(top_albums),
                create_section_header("Album Discovery Timeline"),
                self._build_discovery_timeline(top_keys[:10]),
            ]
        )

        return html.Div(children)

    # ── Chart builders ───────────────────────────────────────────────────

    def _build_albums_table(self, albums: pd.DataFrame) -> html.Div:
        """Build a rich styled table of top albums.

        :param albums: Top albums DataFrame
        :return: Div with styled table
        """
        rows = []
        for rank, (_, row) in enumerate(albums.iterrows(), 1):
            hours = f"{row['time_played_mins'] / 60:.1f}h"
            tracks = int(row.get("unique_tracks", 0))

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
                            row["albumName"],
                            style={"color": WHITE, "fontWeight": "600"},
                        ),
                        html.Td(row["artistName"], style={"color": TEXT_SECONDARY}),
                        html.Td(
                            format_number(int(row["play_count"])),
                            style={"color": TEXT_SECONDARY},
                        ),
                        html.Td(hours, style={"color": TEXT_SECONDARY}),
                        html.Td(str(tracks), style={"color": TEXT_SECONDARY}),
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
                            html.Th("Album", style={"color": TEXT_SECONDARY}),
                            html.Th("Artist", style={"color": TEXT_SECONDARY}),
                            html.Th("Plays", style={"color": TEXT_SECONDARY}),
                            html.Th("Hours", style={"color": TEXT_SECONDARY}),
                            html.Th("Tracks", style={"color": TEXT_SECONDARY}),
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
        albums_year: pd.DataFrame,
        top_keys: list[tuple[str, str]],
    ) -> dcc.Graph:
        """Build stacked horizontal bar chart of top albums (absolute plays per year).

        :param albums_year: Yearly album plays DataFrame (albumName, artistName, year, plays)
        :param top_keys: Ordered list of (album, artist) tuples
        :return: Plotly Graph component
        """
        years = sorted(albums_year["year"].unique())
        labels = [_format_album_label(album, artist) for album, artist in top_keys]
        fig = go.Figure()

        for i, year in enumerate(years):
            year_data = albums_year[albums_year["year"] == year]
            year_map = {}
            for _, r in year_data.iterrows():
                year_map[(r["albumName"], r["artistName"])] = int(r["plays"])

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
        albums_year: pd.DataFrame,
        top_keys: list[tuple[str, str]],
    ) -> dcc.Graph:
        """Build normalised (0-100%) horizontal stacked bar for year proportions.

        :param albums_year: Yearly album plays DataFrame
        :param top_keys: Ordered list of (album, artist) tuples
        :return: Plotly Graph component
        """
        years = sorted(albums_year["year"].unique())
        labels = [_format_album_label(album, artist) for album, artist in top_keys]

        # Calculate totals per album for normalisation
        totals = {}
        for key in top_keys:
            album, artist = key
            album_data = albums_year[
                (albums_year["albumName"] == album)
                & (albums_year["artistName"] == artist)
            ]
            totals[key] = max(album_data["plays"].sum(), 1)

        fig = go.Figure()
        for i, year in enumerate(years):
            year_data = albums_year[albums_year["year"] == year]
            year_map = {}
            for _, r in year_data.iterrows():
                year_map[(r["albumName"], r["artistName"])] = int(r["plays"])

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

    def _build_album_heatmap(
        self,
        albums_year: pd.DataFrame,
        top_keys: list[tuple[str, str]],
    ) -> dcc.Graph:
        """Build a heatmap of yearly listening intensity for top albums.

        Self-normalised per album (0-1 scale).

        :param albums_year: Yearly album plays DataFrame
        :param top_keys: List of (album, artist) tuples
        :return: Plotly Graph component
        """
        fig = go.Figure()
        years = sorted(albums_year["year"].unique())

        for i, (album, artist) in enumerate(top_keys):
            album_data = albums_year[
                (albums_year["albumName"] == album)
                & (albums_year["artistName"] == artist)
            ].copy()

            if album_data.empty:
                continue

            album_data = album_data.sort_values("year")
            max_val = album_data["plays"].max()
            if max_val > 0:
                album_data["normalised"] = album_data["plays"] / max_val
            else:
                album_data["normalised"] = 0

            label = _format_album_label(album, artist).replace("<br>", " - ")

            fig.add_trace(
                go.Heatmap(
                    x=album_data["year"],
                    y=[label] * len(album_data),
                    z=album_data["normalised"],
                    colorscale=[
                        [0, DARK_SURFACE],
                        [1, CHART_COLOURS[i % len(CHART_COLOURS)]],
                    ],
                    showscale=False,
                    hovertemplate=(
                        f"{album} - {artist}<br>"
                        "%{x}<br>"
                        "%{customdata:,} plays"
                        "<extra></extra>"
                    ),
                    customdata=album_data["plays"],
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None, dtick=1),
            yaxis=dict(showgrid=False, title=None, autorange="reversed"),
            height=max(30 * len(top_keys), 300),
            margin=dict(l=220, r=20, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_album_completion(self, top_albums: pd.DataFrame) -> dcc.Graph:
        """Build bar chart showing how many tracks were listened to per album.

        :param top_albums: Top albums DataFrame (must have unique_tracks column)
        :return: Plotly Graph component
        """
        valid_plays = self._data["valid_plays"]

        rows = []
        for _, row in top_albums.iterrows():
            album = row["albumName"]
            artist = row["artistName"]

            album_plays = valid_plays[
                (valid_plays.get("albumName", pd.Series()) == album)
                & (valid_plays["artistName"] == artist)
            ]
            tracks_listened = album_plays["trackName"].nunique()
            rows.append(
                {
                    "label": _format_album_label(album[:30], artist).replace(
                        "<br>", " - "
                    ),
                    "tracks_listened": tracks_listened,
                }
            )

        df = pd.DataFrame(rows).iloc[::-1]
        colours = generate_bar_colours(len(df))

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=df["tracks_listened"],
                y=df["label"],
                orientation="h",
                marker_color=list(reversed(colours[: len(df)])),
                hovertemplate="%{y}<br>%{x} unique tracks<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title="Unique Tracks Listened"),
            yaxis=dict(showgrid=False, title=None),
            showlegend=False,
            height=max(30 * len(rows), 300),
            margin=dict(l=220, r=20, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_discovery_timeline(self, top_keys: list[tuple[str, str]]) -> dcc.Graph:
        """Build a timeline showing when each top album was first listened to.

        :param top_keys: List of (album, artist) tuples
        :return: Plotly Graph component
        """
        valid_plays = self._data["valid_plays"]
        if "albumName" not in valid_plays.columns:
            return dcc.Graph(
                figure=go.Figure().update_layout(**PLOTLY_LAYOUT, height=200),
                config={"displayModeBar": False},
            )

        discovery_rows = []
        for album, artist in top_keys:
            album_plays = valid_plays[
                (valid_plays["albumName"] == album)
                & (valid_plays["artistName"] == artist)
            ]
            if album_plays.empty:
                continue

            first_listen = pd.to_datetime(album_plays["timestamp"].min())
            total_plays = len(album_plays)
            discovery_rows.append(
                {
                    "label": f"{album[:30]} - {artist}",
                    "first_listen": first_listen,
                    "total_plays": total_plays,
                }
            )

        if not discovery_rows:
            return dcc.Graph(
                figure=go.Figure().update_layout(**PLOTLY_LAYOUT, height=200),
                config={"displayModeBar": False},
            )

        df = pd.DataFrame(discovery_rows).sort_values("first_listen")
        colours = generate_bar_colours(len(df))

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=df["first_listen"],
                y=df["label"],
                mode="markers",
                marker=dict(
                    size=df["total_plays"]
                    .clip(upper=df["total_plays"].quantile(0.95))
                    .apply(lambda x: max(8, min(30, x / 10))),
                    color=colours[: len(df)],
                    opacity=0.85,
                    line=dict(width=1, color=WHITE),
                ),
                text=[
                    f"{r['label']}<br>First: {r['first_listen'].strftime('%b %Y')}<br>{r['total_plays']:,} total plays"
                    for _, r in df.iterrows()
                ],
                hovertemplate="%{text}<extra></extra>",
            )
        )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title="First Listen Date"),
            yaxis=dict(showgrid=False, title=None),
            showlegend=False,
            height=max(35 * len(df), 300),
            margin=dict(l=220, r=20, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})
