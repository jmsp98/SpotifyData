"""Albums deep-dive tab — top albums, listening timeline, and track distribution."""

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
)
from src.dashboard.components import (
    create_section_header,
    format_number,
)


class AlbumsTab:
    """Albums deep-dive with top-album table, temporal charts, and track analysis.

    Visualisations:
      - Rich top-albums table
      - Album listening over time
      - Track distribution within a selected album
      - Album completion rate
      - Album discovery timeline
    """

    def __init__(self, data: dict) -> None:
        self._data = data

    def get_layout(self, start_date: str = None, end_date: str = None) -> html.Div:
        """Build the Albums tab layout.

        :param start_date: Optional global date-range start
        :param end_date: Optional global date-range end
        :return: Div containing albums tab content
        """
        albums_df = self._data.get("plays_per_album", pd.DataFrame())

        if albums_df.empty:
            return html.Div(
                html.P(
                    "No album data available.",
                    style={"color": TEXT_SECONDARY, "fontSize": "16px"},
                ),
            )

        album_options = [
            {"label": f"{row['albumName']} - {row['artistName']}", "value": idx}
            for idx, row in albums_df.head(100).iterrows()
        ]

        return html.Div(
            [
                html.H2(
                    "Albums",
                    style={"color": WHITE, "marginBottom": "20px", "fontWeight": "700"},
                ),
                dbc.Row(
                    [
                        dbc.Col(
                            [
                                html.Label(
                                    "Top N",
                                    style={"color": TEXT_SECONDARY, "fontSize": "12px"},
                                ),
                                dcc.Dropdown(
                                    id="albums-topn",
                                    options=[
                                        {"label": str(n), "value": n}
                                        for n in [10, 20, 50, 100]
                                    ],
                                    value=10,
                                    clearable=False,
                                    style={"backgroundColor": CARD_BG},
                                ),
                            ],
                            md=2,
                        ),
                        dbc.Col(
                            [
                                html.Label(
                                    "Select Album",
                                    style={"color": TEXT_SECONDARY, "fontSize": "12px"},
                                ),
                                dcc.Dropdown(
                                    id="albums-select",
                                    options=album_options,
                                    value=None,
                                    placeholder="Choose an album for track breakdown...",
                                    searchable=True,
                                    style={"backgroundColor": CARD_BG},
                                ),
                            ],
                            md=6,
                        ),
                    ],
                    className="mb-4",
                ),
                html.Div(id="albums-content"),
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register album tab callbacks.

        :param app: Dash app instance
        """

        @app.callback(
            Output("albums-content", "children"),
            [
                Input("albums-topn", "value"),
                Input("albums-select", "value"),
            ],
        )
        def update_albums(top_n, selected_album_idx):
            if top_n is None:
                top_n = 10
            return self._build_content(top_n, selected_album_idx)

    def _build_content(self, top_n: int, selected_album_idx=None) -> html.Div:
        """Build the full albums tab content.

        :param top_n: Number of top albums to display
        :param selected_album_idx: Index of selected album for track breakdown
        :return: Div with all album visualisations
        """
        albums_df = self._data.get("plays_per_album", pd.DataFrame())
        albums_year = self._data.get("plays_per_album_year", pd.DataFrame())

        if albums_df.empty:
            return html.Div()

        top_albums = albums_df.nlargest(top_n, "play_count")

        children = [
            create_section_header(f"Top {top_n} Albums"),
            self._build_albums_table(top_albums),
        ]

        if not albums_year.empty:
            children.extend(
                [
                    create_section_header("Albums Over Time"),
                    self._build_albums_over_time(albums_year, top_albums.head(10)),
                ]
            )

        # Track distribution for selected album
        if selected_album_idx is not None:
            row = albums_df.loc[selected_album_idx]
            children.extend(
                [
                    create_section_header(f"Track Breakdown — {row['albumName']}"),
                    self._build_track_distribution(row["albumName"], row["artistName"]),
                ]
            )

        children.extend(
            [
                create_section_header("Album Completion"),
                self._build_album_completion(top_albums.head(20)),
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
                    style={"borderBottom": f"1px solid {CARD_BORDER}"},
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
            style={"width": "100%", "borderCollapse": "collapse", "fontSize": "14px"},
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

    def _build_albums_over_time(
        self, albums_year: pd.DataFrame, top_albums: pd.DataFrame
    ) -> dcc.Graph:
        """Build multi-line chart of yearly listening for top albums.

        :param albums_year: Yearly album plays DataFrame
        :param top_albums: Top albums for filtering
        :return: Plotly Graph component
        """
        fig = go.Figure()

        for i, (_, row) in enumerate(top_albums.iterrows()):
            album = row["albumName"]
            artist = row["artistName"]
            album_data = albums_year[
                (albums_year["albumName"] == album)
                & (albums_year["artistName"] == artist)
            ].sort_values("year")

            if album_data.empty:
                continue

            label = f"{album} - {artist}"
            fig.add_trace(
                go.Bar(
                    x=album_data["year"],
                    y=album_data["plays"],
                    name=label[:40],
                    marker_color=CHART_COLOURS[i % len(CHART_COLOURS)],
                    hovertemplate=f"{label}<br>%{{x}}: %{{y:,}} plays<extra></extra>",
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title=None, dtick=1),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            legend=dict(font=dict(size=10)),
            height=400,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_track_distribution(self, album_name: str, artist_name: str) -> dcc.Graph:
        """Build horizontal bar chart of plays per track in an album.

        :param album_name: Album name
        :param artist_name: Artist name
        :return: Plotly Graph component
        """
        valid_plays = self._data["valid_plays"]
        album_tracks = valid_plays[
            (valid_plays.get("albumName", pd.Series()) == album_name)
            & (valid_plays["artistName"] == artist_name)
        ]

        if album_tracks.empty:
            return dcc.Graph(
                figure=go.Figure().update_layout(**PLOTLY_LAYOUT, height=200),
                config={"displayModeBar": False},
            )

        track_counts = (
            album_tracks.groupby("trackName").size().reset_index(name="plays")
        )
        track_counts = track_counts.sort_values("plays", ascending=True)

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=track_counts["plays"],
                y=track_counts["trackName"],
                orientation="h",
                marker_color=GREEN,
                hovertemplate="%{y}<br>%{x:,} plays<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(showgrid=False, title=None),
            showlegend=False,
            height=max(30 * len(track_counts), 200),
            margin=dict(l=250, r=20, t=10, b=40),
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
                    "album": f"{album[:30]}",
                    "tracks_listened": tracks_listened,
                }
            )

        df = pd.DataFrame(rows).iloc[::-1]

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=df["tracks_listened"],
                y=df["album"],
                orientation="h",
                marker_color=GREEN,
                hovertemplate="%{y}<br>%{x} unique tracks<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title="Unique Tracks Listened"),
            yaxis=dict(showgrid=False, title=None),
            showlegend=False,
            height=max(30 * len(rows), 200),
            margin=dict(l=200, r=20, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})
