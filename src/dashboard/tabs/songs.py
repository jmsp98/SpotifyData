"""Songs deep-dive tab — top songs, listening patterns, completion, and lifecycle."""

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


class SongsTab:
    """Songs deep-dive with interactive table, temporal charts, and completion analysis.

    Visualisations:
      - Rich top-songs table
      - Top N song listening over time (heatmap)
      - Song completion distribution
      - Song lifecycle arcs
      - One-hit vs sustained scatter
    """

    def __init__(self, data: dict) -> None:
        self._data = data

    def get_layout(self, start_date: str = None, end_date: str = None) -> html.Div:
        """Build the Songs tab layout.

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
                dbc.Row(
                    [
                        dbc.Col(
                            [
                                html.Label(
                                    "Top N",
                                    style={"color": TEXT_SECONDARY, "fontSize": "12px"},
                                ),
                                dcc.Dropdown(
                                    id="songs-topn",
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
                    ],
                    className="mb-4",
                ),
                html.Div(id="songs-content"),
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register song tab callbacks.

        :param app: Dash app instance
        """

        @app.callback(
            Output("songs-content", "children"),
            Input("songs-topn", "value"),
        )
        def update_songs(top_n):
            if top_n is None:
                top_n = 10
            return self._build_content(top_n)

    def _build_content(self, top_n: int) -> html.Div:
        """Build the full songs tab content.

        :param top_n: Number of top songs to display
        :return: Div with all song visualisations
        """
        songs_df = self._data["plays_per_song"]
        songs_month = self._data["plays_per_month"]
        song_listening = self._data.get("song_listening_per_song", pd.DataFrame())

        top_songs = songs_df.nlargest(top_n, "play_count")

        children = [
            create_section_header(f"Top {top_n} Songs"),
            self._build_songs_table(top_songs),
            create_section_header("Listening Over Time"),
            self._build_songs_heatmap(songs_month, top_songs.head(10)),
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
                self._build_lifecycle_chart(songs_month, top_songs.head(10)),
                create_section_header("One-hit vs Sustained"),
                self._build_onehit_scatter(songs_month, top_songs.head(50)),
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
                            html.Th("Song", style={"color": TEXT_SECONDARY}),
                            html.Th("Artist", style={"color": TEXT_SECONDARY}),
                            html.Th("Plays", style={"color": TEXT_SECONDARY}),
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

    def _build_songs_heatmap(
        self, songs_month: pd.DataFrame, top_songs: pd.DataFrame
    ) -> dcc.Graph:
        """Build a heatmap showing when each top song was popular.

        :param songs_month: Monthly song plays DataFrame
        :param top_songs: Top songs DataFrame for filtering
        :return: Plotly Graph component
        """
        fig = go.Figure()

        song_keys = list(zip(top_songs["artistName"], top_songs["trackName"]))

        for i, (artist, track) in enumerate(song_keys):
            song_data = songs_month[
                (songs_month["artistName"] == artist)
                & (songs_month["trackName"] == track)
            ].copy()

            if song_data.empty:
                continue

            song_data["month_str"] = song_data["month"].astype(str)
            song_data = song_data.sort_values("month_str")
            label = f"{track} - {artist}"

            fig.add_trace(
                go.Heatmap(
                    x=song_data["month_str"],
                    y=[label] * len(song_data),
                    z=song_data["plays"],
                    colorscale=[
                        [0, DARK_SURFACE],
                        [1, CHART_COLOURS[i % len(CHART_COLOURS)]],
                    ],
                    showscale=False,
                    hovertemplate=f"{label}<br>%{{x}}: %{{z}} plays<extra></extra>",
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None, tickangle=45, dtick=6),
            yaxis=dict(showgrid=False, title=None, autorange="reversed"),
            height=max(50 * len(song_keys), 200),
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
                    name=row["song_name"][:40],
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
        self, songs_month: pd.DataFrame, top_songs: pd.DataFrame
    ) -> dcc.Graph:
        """Build mini lifecycle charts for top songs showing rise and fall.

        :param songs_month: Monthly plays DataFrame
        :param top_songs: Top songs to plot
        :return: Plotly Graph component
        """
        fig = go.Figure()

        for i, (_, row) in enumerate(top_songs.head(5).iterrows()):
            artist = row["artistName"]
            track = row["trackName"]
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
                    hovertemplate=f"{track} - {artist}<br>%{{x}}: %{{y}} plays<extra></extra>",
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None, tickangle=45, dtick=6),
            yaxis=dict(**AXIS_STYLE, title="Monthly Plays"),
            legend=dict(font=dict(size=10)),
            height=350,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_onehit_scatter(
        self, songs_month: pd.DataFrame, top_songs: pd.DataFrame
    ) -> dcc.Graph:
        """Build scatter plot: peak month plays vs months with plays.

        Top-right = sustained favourites, top-left = one-hit obsessions.

        :param songs_month: Monthly plays DataFrame
        :param top_songs: Top songs to analyse
        :return: Plotly Graph component
        """
        points = []
        for _, row in top_songs.iterrows():
            artist = row["artistName"]
            track = row["trackName"]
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
        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=pdf["months"],
                y=pdf["peak"],
                mode="markers",
                marker=dict(
                    color=GREEN,
                    size=10,
                    opacity=0.7,
                    line=dict(width=1, color=WHITE),
                ),
                text=pdf["label"],
                hovertemplate="%{text}<br>Peak: %{y} plays/month<br>Active: %{x} months<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title="Months Active"),
            yaxis=dict(**AXIS_STYLE, title="Peak Month Plays"),
            showlegend=False,
            height=400,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})
