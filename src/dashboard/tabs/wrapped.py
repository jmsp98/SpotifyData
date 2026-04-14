"""Wrapped tab — Spotify Wrapped-style yearly stats with year comparison."""

import pandas as pd
import plotly.graph_objects as go
from dash import html, dcc, Input, Output, State
import dash_bootstrap_components as dbc
import dash

from src.dashboard.theme import (
    CHART_COLOURS,
    DARK_SURFACE,
    GREEN,
    GREEN_LIGHT,
    PLOTLY_LAYOUT,
    AXIS_STYLE,
    WHITE,
    TEXT_SECONDARY,
    CARD_BG,
    CARD_BORDER,
    POSITIVE_DELTA,
    NEGATIVE_DELTA,
)
from src.dashboard.components import (
    create_stat_card,
    create_stat_card_with_delta,
    create_stat_cards_row,
    create_section_header,
    format_hours,
    format_number,
)


class WrappedTab:
    """Spotify Wrapped-style yearly breakdown with optional year comparison.

    Visualisations:
      - Year summary cards
      - Top 10 artists / songs / albums for the selected year
      - Most listened day callout
      - Most-in-a-row song callout
      - Monthly breakdown area chart
      - New artist discoveries list
      - Stacked bar chart of top artists across all years
      - Side-by-side year comparison
    """

    def __init__(self, data: dict) -> None:
        self._data = data
        self._years = self._get_available_years()

    def get_layout(self, start_date: str = None, end_date: str = None) -> html.Div:
        """Build the Wrapped tab layout with year selectors and content area.

        :param start_date: Unused (Wrapped is year-based)
        :param end_date: Unused
        :return: Div containing wrapped tab components
        """
        year_options = [{"label": str(y), "value": y} for y in self._years]
        compare_options = [{"label": "All-time Average", "value": "avg"}] + year_options

        default_year = self._years[-1] if self._years else None

        return html.Div(
            [
                html.H2(
                    "Wrapped",
                    style={"color": WHITE, "marginBottom": "20px", "fontWeight": "700"},
                ),
                dbc.Row(
                    [
                        dbc.Col(
                            [
                                html.Label(
                                    "Year",
                                    style={"color": TEXT_SECONDARY, "fontSize": "12px"},
                                ),
                                dcc.Dropdown(
                                    id="wrapped-year",
                                    options=year_options,
                                    value=default_year,
                                    clearable=False,
                                    style={"backgroundColor": CARD_BG, "color": WHITE},
                                ),
                            ],
                            md=3,
                        ),
                        dbc.Col(
                            [
                                html.Label(
                                    "Compare with",
                                    style={"color": TEXT_SECONDARY, "fontSize": "12px"},
                                ),
                                dcc.Dropdown(
                                    id="wrapped-compare",
                                    options=compare_options,
                                    value=None,
                                    placeholder="None",
                                    style={"backgroundColor": CARD_BG, "color": WHITE},
                                ),
                            ],
                            md=3,
                        ),
                    ],
                    className="mb-4",
                ),
                html.Div(id="wrapped-content"),
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register year selector and comparison callbacks.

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

        # Most listened day
        most_day, most_day_hours = self._find_most_listened_day(year_daily)

        # Most in a row
        most_row_song, most_row_count = self._find_most_in_a_row(year_plays)

        # Build stat cards
        cards = [
            create_stat_card(
                "Total Listening", format_hours(total_hours), highlight=True
            ),
            create_stat_card("Total Plays", format_number(total_plays_count)),
            create_stat_card("Unique Artists", format_number(unique_artists)),
            create_stat_card("Unique Songs", format_number(unique_songs)),
        ]

        # Comparison cards if compare is set
        if compare is not None:
            cards = self._build_comparison_cards(year, compare, cards)

        stat_row = create_stat_cards_row(cards)

        # Callout cards
        callouts = dbc.Row(
            [
                dbc.Col(
                    self._build_callout_card(
                        "Most Listened Day",
                        most_day if most_day else "N/A",
                        f"{most_day_hours:.1f} hours" if most_day else "",
                    ),
                    md=6,
                ),
                dbc.Col(
                    self._build_callout_card(
                        "Most Played In A Row",
                        most_row_song if most_row_song else "N/A",
                        f"{most_row_count} consecutive plays" if most_row_song else "",
                    ),
                    md=6,
                ),
            ],
            className="mb-3",
        )

        # Top 10s
        year_artist_df = artists_year[artists_year["year"] == year].nlargest(
            10, "plays"
        )
        year_songs_df = songs_year[songs_year["year"] == year].nlargest(10, "plays")

        # New discoveries
        new_artists = self._find_new_discoveries(all_plays, year)

        children = [
            stat_row,
            callouts,
            create_section_header(f"Top 10 Artists — {year}"),
            self._build_top_bar(year_artist_df, "artistName", "plays"),
        ]

        if not year_songs_df.empty:
            children.extend(
                [
                    create_section_header(f"Top 10 Songs — {year}"),
                    self._build_top_songs_year(year_songs_df),
                ]
            )

        if not albums_year.empty:
            year_albums_df = albums_year[albums_year["year"] == year].nlargest(
                10, "plays"
            )
            if not year_albums_df.empty:
                children.extend(
                    [
                        create_section_header(f"Top 10 Albums — {year}"),
                        self._build_top_bar(year_albums_df, "albumName", "plays"),
                    ]
                )

        children.extend(
            [
                create_section_header("Monthly Breakdown"),
                self._build_monthly_breakdown(year_daily, year),
            ]
        )

        if new_artists:
            children.extend(
                [
                    create_section_header(f"New Discoveries — {year}"),
                    self._build_discoveries_list(new_artists),
                ]
            )

        children.extend(
            [
                create_section_header("Top Artists Across Years"),
                self._build_stacked_bar_across_years(),
            ]
        )

        return html.Div(children)

    # ── Chart builders ───────────────────────────────────────────────────

    def _build_top_bar(
        self, df: pd.DataFrame, name_col: str, value_col: str
    ) -> dcc.Graph:
        """Build a horizontal bar chart for top items.

        :param df: DataFrame with name and value columns
        :param name_col: Column for labels
        :param value_col: Column for values
        :return: Plotly Graph component
        """
        top = df.iloc[::-1]
        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=top[value_col],
                y=top[name_col],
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
            margin=dict(l=150, r=20, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_top_songs_year(self, songs_df: pd.DataFrame) -> dcc.Graph:
        """Build a horizontal bar for top songs in a year.

        :param songs_df: Year-filtered songs DataFrame
        :return: Plotly Graph component
        """
        top = songs_df.iloc[::-1]
        labels = top["trackName"] + " - " + top["artistName"]

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=top["plays"],
                y=labels,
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
            margin=dict(l=220, r=20, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_monthly_breakdown(
        self, year_daily: pd.DataFrame, year: int
    ) -> dcc.Graph:
        """Build monthly listening area chart for a specific year.

        :param year_daily: Daily data filtered to the selected year
        :param year: The year being displayed
        :return: Plotly Graph component
        """
        df = year_daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        df["month_name"] = df["date"].dt.strftime("%b")
        monthly = df.groupby(df["date"].dt.month)["hours_listened"].sum().reset_index()
        monthly.columns = ["month_num", "hours"]
        month_names = [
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
        monthly["month"] = monthly["month_num"].apply(lambda m: month_names[int(m) - 1])

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=monthly["month"],
                y=monthly["hours"],
                fill="tozeroy",
                line=dict(color=GREEN, width=2),
                fillcolor="rgba(29, 185, 84, 0.3)",
                hovertemplate="%{x} %{y:.1f} hours<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None),
            yaxis=dict(**AXIS_STYLE, title="Hours"),
            showlegend=False,
            height=280,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_stacked_bar_across_years(self) -> dcc.Graph:
        """Build a stacked bar chart of top 10 artists across all years.

        :return: Plotly Graph component
        """
        artists_year = self._data["plays_per_artist_year"]
        top_artists = (
            artists_year.groupby("artistName")["plays"]
            .sum()
            .nlargest(10)
            .index.tolist()
        )

        df = artists_year[artists_year["artistName"].isin(top_artists)]

        fig = go.Figure()
        for i, artist in enumerate(top_artists):
            artist_data = df[df["artistName"] == artist].sort_values("year")
            fig.add_trace(
                go.Bar(
                    x=artist_data["year"],
                    y=artist_data["plays"],
                    name=artist,
                    marker_color=CHART_COLOURS[i % len(CHART_COLOURS)],
                    hovertemplate=f"{artist}<br>%{{x}}: %{{y:,}} plays<extra></extra>",
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title=None, dtick=1),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            legend=dict(font=dict(size=11)),
            height=400,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_callout_card(self, title: str, value: str, subtitle: str) -> dbc.Card:
        """Build a highlighted callout card for special stats.

        :param title: Card title
        :param value: Main value text
        :param subtitle: Supporting text
        :return: Card component
        """
        return dbc.Card(
            dbc.CardBody(
                [
                    html.P(
                        title,
                        style={
                            "color": TEXT_SECONDARY,
                            "fontSize": "12px",
                            "textTransform": "uppercase",
                            "letterSpacing": "1px",
                            "margin": "0",
                        },
                    ),
                    html.H4(
                        value,
                        style={
                            "color": GREEN,
                            "margin": "6px 0 2px 0",
                            "fontWeight": "700",
                        },
                    ),
                    html.P(
                        subtitle,
                        style={
                            "color": TEXT_SECONDARY,
                            "fontSize": "13px",
                            "margin": "0",
                        },
                    ),
                ],
                style={"padding": "16px"},
            ),
            style={
                "backgroundColor": CARD_BG,
                "border": f"1px solid {CARD_BORDER}",
                "borderLeft": f"4px solid {GREEN}",
                "borderRadius": "8px",
            },
        )

    def _build_discoveries_list(self, artists: list[str]) -> html.Div:
        """Build a list of newly discovered artists.

        :param artists: List of artist names
        :return: Div with artist badges
        """
        badges = []
        for name in artists[:20]:
            badges.append(
                dbc.Badge(
                    name,
                    color="dark",
                    className="me-2 mb-2",
                    style={
                        "fontSize": "13px",
                        "padding": "6px 12px",
                        "border": f"1px solid {CARD_BORDER}",
                    },
                )
            )
        return html.Div(badges)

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

    def _find_most_listened_day(self, year_daily: pd.DataFrame) -> tuple[str, float]:
        """Find the day with the most listening in the given year.

        :param year_daily: Daily data for one year
        :return: (date string, hours) or (None, 0)
        """
        if year_daily.empty:
            return None, 0

        idx = year_daily["hours_listened"].idxmax()
        row = year_daily.loc[idx]
        date_str = pd.to_datetime(row["date"]).strftime("%B %d")
        return date_str, float(row["hours_listened"])

    def _find_most_in_a_row(self, year_plays: pd.DataFrame) -> tuple[str, int]:
        """Find the song played most consecutively in a year.

        :param year_plays: Plays DataFrame for one year
        :return: (song label, count) or (None, 0)
        """
        if year_plays.empty:
            return None, 0

        df = year_plays.sort_values("timestamp")
        df["song_key"] = df["artistName"] + " — " + df["trackName"]

        max_count = 1
        max_song = None
        current_count = 1

        keys = df["song_key"].values
        for i in range(1, len(keys)):
            if keys[i] == keys[i - 1]:
                current_count += 1
                if current_count > max_count:
                    max_count = current_count
                    max_song = keys[i]
            else:
                current_count = 1

        return max_song, max_count

    def _find_new_discoveries(self, all_plays: pd.DataFrame, year: int) -> list[str]:
        """Find artists first listened to in a given year.

        :param all_plays: Full valid plays DataFrame
        :param year: Year to check
        :return: List of newly discovered artist names
        """
        first_year = all_plays.groupby("artistName")["year"].min()
        new = first_year[first_year == year].index.tolist()

        # Sort by play count in the discovery year
        year_plays = all_plays[all_plays["year"] == year]
        counts = (
            year_plays[year_plays["artistName"].isin(new)].groupby("artistName").size()
        )
        return counts.sort_values(ascending=False).index.tolist()

    def _build_comparison_cards(self, year: int, compare, base_cards: list) -> list:
        """Enhance stat cards with delta indicators for comparison.

        :param year: Primary year
        :param compare: Comparison target (year or "avg")
        :param base_cards: Original stat cards
        :return: Updated list of cards (unchanged for now — full implementation pending)
        """
        # Comparison logic will be enhanced in a future iteration
        return base_cards
