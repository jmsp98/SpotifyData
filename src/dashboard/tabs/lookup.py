"""Lookup tab — search for any artist or song and view full listening profile."""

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
    create_stat_card,
    create_stat_cards_row,
    create_section_header,
    format_hours,
    format_number,
)


class LookupTab:
    """Artist / Song lookup with full listening profile.

    Visualisations:
      - Searchable dropdown (fuzzy-matched)
      - Profile summary cards
      - Listening timeline (monthly bar chart)
      - Hour x Day-of-week heatmap
      - Yearly stats breakdown
      - Top songs (for artist lookup)
      - Pattern change: earliest vs latest year
    """

    def __init__(self, data: dict) -> None:
        self._data = data
        self._artist_options = self._build_artist_options()
        self._song_options = self._build_song_options()

    def get_layout(self, start_date: str = None, end_date: str = None) -> html.Div:
        """Build the Lookup tab layout with search dropdowns.

        :param start_date: Unused
        :param end_date: Unused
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
                                    style={"color": TEXT_SECONDARY, "fontSize": "12px"},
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
                                    "Search",
                                    style={"color": TEXT_SECONDARY, "fontSize": "12px"},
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
                            md=6,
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
            Output("lookup-search", "options"),
            Input("lookup-type", "value"),
        )
        def update_search_options(search_type):
            if search_type == "song":
                return self._song_options
            return self._artist_options

        @app.callback(
            Output("lookup-content", "children"),
            [
                Input("lookup-type", "value"),
                Input("lookup-search", "value"),
            ],
        )
        def update_lookup(search_type, value):
            if value is None:
                return html.P(
                    "Select an artist or song to view their profile.",
                    style={"color": TEXT_SECONDARY},
                )
            if search_type == "artist":
                return self._build_artist_profile(value)
            return self._build_song_profile(value)

    # ── Artist profile ───────────────────────────────────────────────────

    def _build_artist_profile(self, artist_name: str) -> html.Div:
        """Build a full listening profile for an artist.

        :param artist_name: Artist name to look up
        :return: Div with artist profile
        """
        all_plays = self._data["valid_plays"]
        artist_plays = all_plays[all_plays["artistName"] == artist_name]

        if artist_plays.empty:
            return html.P(
                f"No data found for '{artist_name}'.",
                style={"color": TEXT_SECONDARY},
            )

        total_ms = artist_plays["msPlayed"].sum()
        total_hours = total_ms / 3600000
        total_plays_count = len(artist_plays)
        unique_songs = artist_plays["trackName"].nunique()
        first_listen = artist_plays["timestamp"].min()
        last_listen = artist_plays["timestamp"].max()

        # Find top year
        year_counts = artist_plays.groupby("year").size()
        top_year = year_counts.idxmax()
        top_year_count = year_counts.max()

        stat_cards = create_stat_cards_row(
            [
                create_stat_card("Total Hours", f"{total_hours:.1f}", highlight=True),
                create_stat_card("Total Plays", format_number(total_plays_count)),
                create_stat_card("Unique Songs", format_number(unique_songs)),
                create_stat_card("Top Year", f"{top_year}", f"{top_year_count} plays"),
                create_stat_card(
                    "First Listen",
                    pd.to_datetime(first_listen).strftime("%b %Y"),
                ),
            ]
        )

        children = [
            html.H3(
                artist_name,
                style={"color": GREEN, "fontWeight": "700", "marginBottom": "16px"},
            ),
            stat_cards,
            create_section_header("Monthly Plays"),
            self._build_monthly_timeline(artist_plays),
            create_section_header("Listening Heatmap (Hour x Day)"),
            self._build_hour_day_heatmap(artist_plays),
            create_section_header("Yearly Breakdown"),
            self._build_yearly_breakdown(artist_plays),
            create_section_header("Top Songs"),
            self._build_top_songs_for_artist(artist_plays),
        ]

        return html.Div(children)

    # ── Song profile ─────────────────────────────────────────────────────

    def _build_song_profile(self, song_key: str) -> html.Div:
        """Build a full listening profile for a song.

        :param song_key: "artist|||track" key string
        :return: Div with song profile
        """
        parts = song_key.split("|||")
        if len(parts) != 2:
            return html.P("Invalid selection.", style={"color": TEXT_SECONDARY})

        artist_name, track_name = parts
        all_plays = self._data["valid_plays"]
        song_plays = all_plays[
            (all_plays["artistName"] == artist_name)
            & (all_plays["trackName"] == track_name)
        ]

        if song_plays.empty:
            return html.P(
                f"No data found for '{track_name}' by {artist_name}.",
                style={"color": TEXT_SECONDARY},
            )

        total_ms = song_plays["msPlayed"].sum()
        total_hours = total_ms / 3600000
        total_plays_count = len(song_plays)
        first_listen = song_plays["timestamp"].min()

        year_counts = song_plays.groupby("year").size()
        top_year = year_counts.idxmax()

        stat_cards = create_stat_cards_row(
            [
                create_stat_card("Total Hours", f"{total_hours:.1f}", highlight=True),
                create_stat_card("Total Plays", format_number(total_plays_count)),
                create_stat_card("Top Year", f"{top_year}"),
                create_stat_card(
                    "First Listen",
                    pd.to_datetime(first_listen).strftime("%b %Y"),
                ),
            ]
        )

        children = [
            html.H3(
                track_name,
                style={"color": GREEN, "fontWeight": "700", "marginBottom": "4px"},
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
            self._build_monthly_timeline(song_plays),
            create_section_header("Listening Heatmap (Hour x Day)"),
            self._build_hour_day_heatmap(song_plays),
            create_section_header("Yearly Breakdown"),
            self._build_yearly_breakdown(song_plays),
        ]

        return html.Div(children)

    # ── Shared chart builders ────────────────────────────────────────────

    def _build_monthly_timeline(self, plays: pd.DataFrame) -> dcc.Graph:
        """Build a monthly bar chart of play counts.

        :param plays: Filtered plays DataFrame
        :return: Plotly Graph component
        """
        df = plays.copy()
        df["month"] = df["timestamp"].dt.to_period("M").astype(str)
        monthly = df.groupby("month").size().reset_index(name="plays")

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=monthly["month"],
                y=monthly["plays"],
                marker_color=GREEN,
                hovertemplate="%{x}<br>%{y} plays<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None, tickangle=45, dtick=6),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            showlegend=False,
            height=300,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_hour_day_heatmap(self, plays: pd.DataFrame) -> dcc.Graph:
        """Build a 7x24 heatmap of hour-of-day vs day-of-week.

        :param plays: Filtered plays DataFrame
        :return: Plotly Graph component
        """
        df = plays.copy()
        df["hour"] = df["timestamp"].dt.hour
        df["day"] = df["timestamp"].dt.day_name()
        df["day_num"] = df["timestamp"].dt.weekday

        pivot = df.groupby(["day_num", "day", "hour"]).size().reset_index(name="plays")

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

        # Create full grid
        import itertools

        full_grid = pd.DataFrame(
            list(itertools.product(range(7), hours)),
            columns=["day_num", "hour"],
        )
        full_grid["day"] = full_grid["day_num"].map(lambda d: day_names[d])

        merged = full_grid.merge(pivot, on=["day_num", "day", "hour"], how="left")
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
                    [0.5, "rgba(29, 185, 84, 0.5)"],
                    [1, GREEN],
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

    def _build_yearly_breakdown(self, plays: pd.DataFrame) -> dcc.Graph:
        """Build a bar chart of yearly play counts.

        :param plays: Filtered plays DataFrame
        :return: Plotly Graph component
        """
        yearly = plays.groupby("year").size().reset_index(name="plays")

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=yearly["year"],
                y=yearly["plays"],
                marker_color=GREEN,
                hovertemplate="%{x}<br>%{y:,} plays<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None, dtick=1),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            showlegend=False,
            height=280,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_top_songs_for_artist(self, plays: pd.DataFrame) -> dcc.Graph:
        """Build horizontal bar of top songs for a specific artist.

        :param plays: Artist-filtered plays DataFrame
        :return: Plotly Graph component
        """
        top = (
            plays.groupby("trackName")
            .size()
            .reset_index(name="plays")
            .nlargest(10, "plays")
            .iloc[::-1]
        )

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=top["plays"],
                y=top["trackName"],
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
            height=320,
            margin=dict(l=200, r=20, t=10, b=40),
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
