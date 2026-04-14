"""Wrapped tab — Spotify Wrapped-style yearly stats with year comparison.

Implements Items 12-15 from Round 2 feedback:
 12. Replace most-in-a-row with most-in-a-day
 13. Fix compare dropdown to show actual delta cards
 14. Monthly breakdown as stacked artist bars
 15. New insightful plots: listening streak for year, hour distribution
     shift, genre diversity, top new discovery deep-dive, seasonal patterns
"""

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
    generate_bar_colours,
)


class WrappedTab:
    """Spotify Wrapped-style yearly breakdown with optional year comparison.

    Visualisations:
      - Year summary cards (with delta comparison when compare is set)
      - Top 10 artists / songs / albums for the selected year
      - Most listened day callout
      - Most played in a day callout (replaces most-in-a-row)
      - Monthly breakdown as stacked artist bars
      - New artist discoveries list
      - Listening streak for the year
      - Hour distribution comparison (this year vs previous)
      - Seasonal listening pattern
      - Top new discovery profile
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

        # Most played in a day (Item 12 — replaces most-in-a-row)
        most_day_song, most_day_song_count = self._find_most_played_in_a_day(year_plays)

        # Listening streak for the year
        year_streak = self._calculate_year_streak(year_daily)

        # Build stat cards (with optional comparison)
        if compare is not None:
            cards = self._build_comparison_cards(
                year,
                compare,
                total_hours,
                total_plays_count,
                unique_artists,
                unique_songs,
            )
        else:
            cards = [
                create_stat_card(
                    "Total Listening", format_hours(total_hours), highlight=True
                ),
                create_stat_card("Total Plays", format_number(total_plays_count)),
                create_stat_card("Unique Artists", format_number(unique_artists)),
                create_stat_card("Unique Songs", format_number(unique_songs)),
                create_stat_card("Streak", f"{year_streak} days"),
            ]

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
                        "Most Played In A Day",
                        most_day_song if most_day_song else "N/A",
                        (
                            f"{most_day_song_count} plays in one day"
                            if most_day_song
                            else ""
                        ),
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

        # Monthly breakdown as stacked artist bars (Item 14)
        children.extend(
            [
                create_section_header("Monthly Breakdown"),
                self._build_monthly_stacked(year_plays, year),
            ]
        )

        if new_artists:
            children.extend(
                [
                    create_section_header(f"New Discoveries — {year}"),
                    self._build_discoveries_list(new_artists),
                ]
            )

        # Item 15: Additional insightful visualisations
        children.extend(
            [
                create_section_header("Listening Hours Distribution"),
                self._build_hour_distribution(year_plays, year),
                create_section_header("Seasonal Listening Pattern"),
                self._build_seasonal_pattern(year_plays, year),
                create_section_header("Top Discovery Deep-Dive"),
                self._build_top_discovery_profile(all_plays, year),
            ]
        )

        return html.Div(children)

    # ── Chart builders ───────────────────────────────────────────────────

    def _build_top_bar(
        self, df: pd.DataFrame, name_col: str, value_col: str
    ) -> dcc.Graph:
        """Build a horizontal bar chart for top items with varied colours.

        :param df: DataFrame with name and value columns
        :param name_col: Column for labels
        :param value_col: Column for values
        :return: Plotly Graph component
        """
        top = df.iloc[::-1]
        colours = generate_bar_colours(len(top))
        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=top[value_col],
                y=top[name_col],
                orientation="h",
                marker_color=list(reversed(colours)),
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
        """Build a horizontal bar for top songs in a year with multi-line labels.

        :param songs_df: Year-filtered songs DataFrame
        :return: Plotly Graph component
        """
        top = songs_df.iloc[::-1]
        labels = [
            format_song_label(row["trackName"], row["artistName"])
            for _, row in top.iterrows()
        ]
        colours = generate_bar_colours(len(top))

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=top["plays"],
                y=labels,
                orientation="h",
                marker_color=list(reversed(colours)),
                hovertemplate="%{y}<br>%{x:,} plays<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(showgrid=False, title=None),
            showlegend=False,
            height=380,
            margin=dict(l=220, r=20, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_monthly_stacked(self, year_plays: pd.DataFrame, year: int) -> dcc.Graph:
        """Build monthly listening as stacked bars by top artists.

        Item 14: Stacked bars coloured by artist, with "Other".

        :param year_plays: Plays for the selected year
        :param year: Year being displayed
        :return: Plotly Graph component
        """
        df = year_plays.copy()
        df["month_num"] = pd.to_datetime(df["timestamp"]).dt.month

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

        # Top 8 artists for the year
        top_artists = df.groupby("artistName").size().nlargest(8).index.tolist()

        fig = go.Figure()
        for i, artist in enumerate(top_artists):
            artist_monthly = df[df["artistName"] == artist].groupby("month_num").size()
            values = [int(artist_monthly.get(m, 0)) for m in range(1, 13)]

            fig.add_trace(
                go.Bar(
                    x=month_names,
                    y=values,
                    name=artist[:25],
                    marker_color=CHART_COLOURS[i % len(CHART_COLOURS)],
                    hovertemplate=f"{artist}<br>%{{x}}: %{{y:,}}<extra></extra>",
                )
            )

        # "Other"
        total_monthly = df.groupby("month_num").size()
        top_monthly = df[df["artistName"].isin(top_artists)].groupby("month_num").size()
        other_monthly = total_monthly.subtract(top_monthly, fill_value=0)
        other_values = [int(other_monthly.get(m, 0)) for m in range(1, 13)]

        fig.add_trace(
            go.Bar(
                x=month_names,
                y=other_values,
                name="Other",
                marker_color="#555555",
                hovertemplate="Other<br>%{x}: %{y:,}<extra></extra>",
            )
        )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title=None),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            legend=dict(font=dict(size=10)),
            height=350,
            margin=DEFAULT_MARGIN,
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

    # ── Item 15: New insightful plots ────────────────────────────────────

    def _build_hour_distribution(
        self, year_plays: pd.DataFrame, year: int
    ) -> dcc.Graph:
        """Build hour-of-day distribution for the year vs. the previous year.

        Lets users see how their listening schedule shifted year over year.

        :param year_plays: Plays for the selected year
        :param year: Year being displayed
        :return: Plotly Graph component
        """
        all_plays = self._data["valid_plays"]
        prev_plays = all_plays[all_plays["year"] == year - 1]

        def _hour_dist(plays_df: pd.DataFrame) -> list[float]:
            if plays_df.empty:
                return [0.0] * 24
            hours = pd.to_datetime(plays_df["timestamp"]).dt.hour
            counts = hours.value_counts().reindex(range(24), fill_value=0)
            total = counts.sum()
            if total == 0:
                return [0.0] * 24
            return (counts / total * 100).tolist()

        year_dist = _hour_dist(year_plays)
        prev_dist = _hour_dist(prev_plays)
        hour_labels = [f"{h}:00" for h in range(24)]

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=hour_labels,
                y=year_dist,
                name=str(year),
                marker_color=GREEN,
                opacity=0.85,
                hovertemplate=f"{year}<br>%{{x}}: %{{y:.1f}}%<extra></extra>",
            )
        )
        if not prev_plays.empty:
            fig.add_trace(
                go.Scatter(
                    x=hour_labels,
                    y=prev_dist,
                    name=str(year - 1),
                    mode="lines+markers",
                    line=dict(color=CHART_COLOURS[1], width=2, dash="dot"),
                    marker=dict(size=5),
                    hovertemplate=(f"{year - 1}<br>%{{x}}: %{{y:.1f}}%<extra></extra>"),
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None),
            yaxis=dict(**AXIS_STYLE, title="% of Plays"),
            legend=dict(font=dict(size=11)),
            height=300,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_seasonal_pattern(self, year_plays: pd.DataFrame, year: int) -> dcc.Graph:
        """Build a week-by-week heatmap showing day × week listening intensity.

        Shows seasonal patterns: holidays, exam periods, summer, etc.

        :param year_plays: Plays for the selected year
        :param year: Year being displayed
        :return: Plotly Graph component
        """
        df = year_plays.copy()
        df["date"] = pd.to_datetime(df["timestamp"]).dt.date
        daily = df.groupby("date")["msPlayed"].sum().reset_index()
        daily["hours"] = daily["msPlayed"] / 3600000
        daily["date"] = pd.to_datetime(daily["date"])
        daily["week"] = daily["date"].dt.isocalendar().week.astype(int)
        daily["weekday"] = daily["date"].dt.weekday

        day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        weeks = sorted(daily["week"].unique())

        # Build z-matrix
        z_matrix = []
        for d in range(7):
            row = []
            for w in weeks:
                match = daily[(daily["week"] == w) & (daily["weekday"] == d)]
                row.append(float(match["hours"].sum()) if not match.empty else 0)
            z_matrix.append(row)

        fig = go.Figure()
        fig.add_trace(
            go.Heatmap(
                z=z_matrix,
                x=[f"W{w}" for w in weeks],
                y=day_names,
                colorscale=[
                    [0, "#161b22"],
                    [0.3, "rgba(29, 185, 84, 0.3)"],
                    [0.6, "rgba(29, 185, 84, 0.6)"],
                    [1, GREEN],
                ],
                showscale=True,
                colorbar=dict(
                    title=dict(
                        text="Hours",
                        font=dict(color=WHITE, size=10),
                    ),
                    tickfont=dict(color=TEXT_SECONDARY, size=9),
                    len=0.8,
                ),
                hovertemplate="%{y} %{x}<br>%{z:.1f} hours<extra></extra>",
                xgap=1,
                ygap=1,
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(title=None, showgrid=False, tickangle=0, dtick=4),
            yaxis=dict(title=None, showgrid=False, autorange="reversed"),
            height=220,
            margin=dict(l=40, r=60, t=10, b=30),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_top_discovery_profile(
        self, all_plays: pd.DataFrame, year: int
    ) -> html.Div:
        """Build a mini-profile for the top new discovery of the year.

        Shows the artist discovered that year who was played the most,
        with their play count, top song, and listening timeline.

        :param all_plays: Full valid plays DataFrame
        :param year: Year to check
        :return: Div with discovery profile or placeholder
        """
        new_artists = self._find_new_discoveries(all_plays, year)
        if not new_artists:
            return html.P(
                "No new discoveries this year.",
                style={"color": TEXT_SECONDARY},
            )

        top_discovery = new_artists[0]
        discovery_plays = all_plays[
            (all_plays["artistName"] == top_discovery) & (all_plays["year"] == year)
        ]
        play_count = len(discovery_plays)
        total_hours = discovery_plays["msPlayed"].sum() / 3600000
        top_song = discovery_plays.groupby("trackName").size().idxmax()

        # Monthly timeline for the discovery year
        discovery_plays = discovery_plays.copy()
        discovery_plays["month_num"] = pd.to_datetime(
            discovery_plays["timestamp"]
        ).dt.month
        monthly = discovery_plays.groupby("month_num").size()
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
        values = [int(monthly.get(m, 0)) for m in range(1, 13)]

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=month_names,
                y=values,
                marker_color=GREEN,
                hovertemplate="%{x}: %{y} plays<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            showlegend=False,
            height=200,
            margin=dict(l=40, r=20, t=10, b=30),
        )

        return html.Div(
            [
                dbc.Row(
                    [
                        dbc.Col(
                            [
                                html.H4(
                                    top_discovery,
                                    style={
                                        "color": GREEN,
                                        "fontWeight": "700",
                                        "margin": "0",
                                    },
                                ),
                                html.P(
                                    f"{play_count} plays · {total_hours:.1f} hours · "
                                    f'Top song: "{top_song}"',
                                    style={
                                        "color": TEXT_SECONDARY,
                                        "fontSize": "13px",
                                        "margin": "4px 0 12px 0",
                                    },
                                ),
                            ]
                        ),
                    ]
                ),
                dcc.Graph(figure=fig, config={"displayModeBar": False}),
            ],
            style={
                "backgroundColor": CARD_BG,
                "borderRadius": "8px",
                "padding": "16px",
                "border": f"1px solid {CARD_BORDER}",
            },
        )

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

    def _find_most_played_in_a_day(self, year_plays: pd.DataFrame) -> tuple[str, int]:
        """Find the song played most times in a single day.

        Item 12: Replaces most-in-a-row which produced incorrect results.

        :param year_plays: Plays DataFrame for one year
        :return: (song label, count) or (None, 0)
        """
        if year_plays.empty:
            return None, 0

        df = year_plays.copy()
        df["date"] = pd.to_datetime(df["timestamp"]).dt.date
        df["song_key"] = df["artistName"] + " — " + df["trackName"]

        day_song_counts = df.groupby(["date", "song_key"]).size()
        if day_song_counts.empty:
            return None, 0

        max_idx = day_song_counts.idxmax()
        max_count = int(day_song_counts.max())
        return max_idx[1], max_count

    def _calculate_year_streak(self, year_daily: pd.DataFrame) -> int:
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

    def _build_comparison_cards(
        self,
        year: int,
        compare,
        total_hours: float,
        total_plays: int,
        unique_artists: int,
        unique_songs: int,
    ) -> list:
        """Build stat cards with delta indicators for year comparison.

        Item 13: Actually compute and display deltas between years.

        :param year: Primary year
        :param compare: Comparison target (year int or "avg")
        :param total_hours: Hours for primary year
        :param total_plays: Plays for primary year
        :param unique_artists: Unique artists for primary year
        :param unique_songs: Unique songs for primary year
        :return: List of stat cards with deltas
        """
        all_plays = self._data["valid_plays"]

        if compare == "avg":
            # All-time average per year
            years = sorted(all_plays["year"].unique())
            n_years = len(years)
            compare_hours = all_plays["msPlayed"].sum() / 3600000 / max(n_years, 1)
            compare_plays = len(all_plays) / max(n_years, 1)
            compare_artists = all_plays.groupby("year")["artistName"].nunique().mean()
            compare_songs = (
                all_plays.groupby("year")
                .apply(
                    lambda g: g[["artistName", "trackName"]].drop_duplicates().shape[0]
                )
                .mean()
            )
            compare_label = "avg"
        else:
            compare_year = int(compare)
            compare_plays_df = all_plays[all_plays["year"] == compare_year]
            compare_hours = compare_plays_df["msPlayed"].sum() / 3600000
            compare_plays = len(compare_plays_df)
            compare_artists = compare_plays_df["artistName"].nunique()
            compare_songs = (
                compare_plays_df[["artistName", "trackName"]].drop_duplicates().shape[0]
            )
            compare_label = str(compare_year)

        def _delta_str(current: float, baseline: float) -> tuple[str, bool]:
            if baseline == 0:
                return "+100%", True
            pct = (current - baseline) / baseline * 100
            sign = "+" if pct >= 0 else ""
            return f"{sign}{pct:.0f}% vs {compare_label}", pct >= 0

        h_delta, h_pos = _delta_str(total_hours, compare_hours)
        p_delta, p_pos = _delta_str(total_plays, compare_plays)
        a_delta, a_pos = _delta_str(unique_artists, compare_artists)
        s_delta, s_pos = _delta_str(unique_songs, compare_songs)

        return [
            create_stat_card_with_delta(
                "Total Listening",
                format_hours(total_hours),
                h_delta,
                h_pos,
                highlight=True,
            ),
            create_stat_card_with_delta(
                "Total Plays",
                format_number(total_plays),
                p_delta,
                p_pos,
            ),
            create_stat_card_with_delta(
                "Unique Artists",
                format_number(unique_artists),
                a_delta,
                a_pos,
            ),
            create_stat_card_with_delta(
                "Unique Songs",
                format_number(unique_songs),
                s_delta,
                s_pos,
            ),
        ]
