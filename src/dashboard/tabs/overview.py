"""Overview tab — all-time summary stats and listening patterns.

UI feedback round changes:
  1. Album stat card: show "Artist - N plays" subtitle.
  2. Listening Over Time: green only, no purple rolling avg line.
  3. Listening Clock → "Daily Listening Behaviour": TWO separate polar charts
     side by side — green L12M left, purple all-time right.
  4. Day of Week → "Weekly Listening Behaviour": keep existing side-by-side.
  5. Top 20 Artists: color by song rank position (same colour across all
     artists for same rank), grey "Other" for songs ≤5 plays, hover
     "Song - Artist\\nN plays", reduced height.
  6. Top 20 Songs: increased left margin, colour by year with legend above
     plot below title, reduced height.
  7. Top 20 Albums: single artist per album (plays_per_album.artistName),
     same stacking/colour/grey-other as Top 20 Artists, reduced height.
"""

from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from dash import html, dcc
import dash_bootstrap_components as dbc

from src.dashboard.theme import (
    CHART_COLOURS,
    DARK_SURFACE,
    GREEN,
    PURPLE,
    PLOTLY_LAYOUT,
    AXIS_STYLE,
    WHITE,
    TEXT_SECONDARY,
    CARD_BG,
    CARD_BORDER,
    DEFAULT_MARGIN,
)
from src.dashboard.components import (
    create_stat_card,
    create_stat_cards_row,
    create_section_header,
    format_hours,
    format_number,
    format_song_label,
)

_TOP_N = 20
_MIN_ALBUM_TRACKS = 5
_OTHER_THRESHOLD = 5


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


class OverviewTab:
    """Renders the Overview tab with all-time summary statistics and patterns.

    Visualisations (top to bottom):
      - Summary stat cards (6)
      - Highlight cards: top artist / song / album (3)
      - Highlight cards: most listened day / most played in a day (2)
      - Listening over time (weekly area, green only)
      - Cumulative listening by year (multi-line)
      - Daily Listening Behaviour (two separate polar clocks)
      - Weekly Listening Behaviour (green L12M left, purple all-time right)
      - Top 20 artists (color by song rank position)
      - Top 20 songs (color by year with legend)
      - Top 20 albums (single artist, color by song rank position)
    """

    def __init__(self, data: dict) -> None:
        """Initialise with pipeline data.

        :param data: Dictionary of pipeline outputs
        """
        self._data = data

    def get_layout(self) -> html.Div:
        """Build the complete Overview tab layout.

        :return: Div containing all overview components
        """
        summary = self._data["play_summary"]
        daily = self._data["listeningpattern_daily"]
        hourly = self._data["listeningpattern_hourly"]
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
        streak = self._calculate_listening_streak(daily)

        # Row 1 — stat cards
        stat_cards = create_stat_cards_row(
            [
                create_stat_card(
                    "Total Listening", format_hours(total_hours), highlight=True
                ),
                create_stat_card("Total Plays", format_number(total_plays)),
                create_stat_card("Unique Artists", format_number(unique_artists)),
                create_stat_card("Unique Songs", format_number(unique_songs)),
                create_stat_card("Unique Albums", format_number(unique_albums)),
                create_stat_card("Longest Streak", f"{streak} days"),
            ]
        )

        # Row 2 — top highlights
        top_artist_name, top_artist_plays = self._get_top_item(
            artists, "artistName", "play_count"
        )
        top_song_track, top_song_artist, top_song_plays = self._get_top_song(songs)
        top_album_name, top_album_artist, top_album_plays = self._get_top_album(albums)

        highlight_row = create_stat_cards_row(
            [
                create_stat_card(
                    "Most Listened Artist",
                    top_artist_name,
                    subtitle=f"{format_number(top_artist_plays)} plays",
                ),
                create_stat_card(
                    "Most Listened Song",
                    top_song_track,
                    subtitle=f"{top_song_artist} - {format_number(top_song_plays)} plays",
                ),
                create_stat_card(
                    "Most Listened Album",
                    top_album_name,
                    subtitle=f"{top_album_artist} - {format_number(top_album_plays)} plays",
                ),
            ]
        )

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
                    subtitle=f"{most_day_hours:.1f} hours",
                ),
                create_stat_card(
                    "Most Played In A Day",
                    most_played_song,
                    subtitle=f"{most_played_artist} - {most_played_count} plays - {most_played_date}",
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
                    subtitle=f"{week_end} - {format_number(week_plays)} plays",
                ),
                create_stat_card(
                    "Most Played In A Week",
                    week_song,
                    subtitle=f"{week_song_artist} - {week_song_plays} plays - {week_song_start} to {week_song_end}",
                ),
            ]
        )

        return html.Div(
            [
                html.H2(
                    "Overview",
                    style={
                        "color": WHITE,
                        "marginBottom": "20px",
                        "fontWeight": "700",
                    },
                ),
                stat_cards,
                highlight_row,
                create_section_header("Listening Over Time"),
                self._build_listening_over_time(daily),
                create_section_header("Cumulative Listening by Year"),
                self._build_cumulative_by_year(daily),
                create_section_header("Daily Listening Behaviour"),
                day_highlight_row,
                self._build_listening_clock(hourly, all_plays),
                create_section_header("Weekly Listening Behaviour"),
                week_highlight_row,
                self._build_day_of_week(daily, all_plays),
                create_section_header("Top 20 Artists"),
                self._build_top_artists(expanded),
                create_section_header("Top 20 Songs"),
                self._build_top_songs(songs),
                create_section_header("Top 20 Albums"),
                self._build_top_albums(albums, all_plays),
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register any interactive callbacks for the overview tab.

        :param app: Dash app instance
        """
        pass

    # ── Chart builders ───────────────────────────────────────────────────

    def _build_listening_over_time(self, daily: pd.DataFrame) -> dcc.Graph:
        """Build weekly area chart — green only, no purple rolling average.

        :param daily: Daily listening DataFrame
        :return: Plotly Graph component
        """
        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        weekly = df.resample("W", on="date")["hours_listened"].sum().reset_index()

        fig = go.Figure()
        # Green area only
        fig.add_trace(
            go.Scatter(
                x=weekly["date"],
                y=weekly["hours_listened"],
                fill="tozeroy",
                line=dict(color=GREEN, width=1),
                fillcolor="rgba(29, 185, 84, 0.3)",
                name="Weekly",
                showlegend=False,
                hovertemplate="%{x|%B %d, %Y}<br>%{y:.1f} hours<extra></extra>",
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

    def _build_cumulative_by_year(self, daily: pd.DataFrame) -> dcc.Graph:
        """Build cumulative listening lines per year, x-axis = month names.

        :param daily: Daily listening DataFrame
        :return: Plotly Graph component
        """
        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        df["year"] = df["date"].dt.year
        df["day_of_year"] = df["date"].dt.dayofyear

        years = sorted(df["year"].unique())

        fig = go.Figure()
        for i, year in enumerate(years):
            year_data = df[df["year"] == year].sort_values("day_of_year")
            year_data["cumulative"] = year_data["hours_listened"].cumsum()
            colour = CHART_COLOURS[i % len(CHART_COLOURS)]

            fig.add_trace(
                go.Scatter(
                    x=year_data["day_of_year"],
                    y=year_data["cumulative"],
                    name=str(year),
                    line=dict(color=colour, width=2),
                    hovertemplate=(
                        f"{year}<br>Day %{{x}}<br>%{{y:,.0f}} hours<extra></extra>"
                    ),
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(
                **AXIS_STYLE,
                title=None,
                tickvals=[1, 32, 60, 91, 121, 152, 182, 213, 244, 274, 305, 335],
                ticktext=[
                    "January",
                    "February",
                    "March",
                    "April",
                    "May",
                    "June",
                    "July",
                    "August",
                    "September",
                    "October",
                    "November",
                    "December",
                ],
            ),
            yaxis=dict(**AXIS_STYLE, title="Cumulative Hours"),
            legend=dict(font=dict(size=11)),
            height=380,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_listening_clock(
        self, hourly: pd.DataFrame, all_plays: pd.DataFrame
    ) -> html.Div:
        """Build two separate polar charts side by side.

        Left: Last 12 Months (green). Right: All Time (purple).

        :param hourly: Hourly listening pattern DataFrame
        :param all_plays: Valid plays DataFrame
        :return: Div containing two side-by-side polar charts
        """
        # All-time hourly data
        all_time_avg = hourly.groupby("time_of_day")["avg_minutes_listened"].mean()
        all_time_avg = all_time_avg.reset_index()
        all_time_avg["hour"] = all_time_avg["time_of_day"].str[:2].astype(int)
        all_time_avg = all_time_avg.sort_values("hour")

        # L12M hourly data
        cutoff = datetime.now() - timedelta(days=365)
        l12m_plays = all_plays[pd.to_datetime(all_plays["timestamp"]) >= cutoff].copy()
        l12m_plays["hour"] = pd.to_datetime(l12m_plays["timestamp"]).dt.hour
        l12m_by_hour = (
            l12m_plays.groupby("hour")["msPlayed"]
            .sum()
            .reindex(range(24), fill_value=0)
        )
        n_days_l12m = max((datetime.now() - cutoff).days, 1)
        l12m_avg = (l12m_by_hour / 60000 / n_days_l12m).reset_index()
        l12m_avg.columns = ["hour", "avg_minutes"]

        hours_labels = [f"{h}:00" for h in range(24)]
        theta_vals = [h * 15 for h in range(24)]

        # Compute shared radial max so both clocks use the same scale
        shared_r_max = (
            max(
                float(l12m_avg["avg_minutes"].max()),
                float(all_time_avg["avg_minutes_listened"].max()),
            )
            * 1.1
        )  # 10% headroom

        polar_layout = dict(
            bgcolor=DARK_SURFACE,
            radialaxis=dict(
                showticklabels=True,
                tickfont=dict(color=TEXT_SECONDARY, size=9),
                gridcolor="#333333",
                range=[0, shared_r_max],
            ),
            angularaxis=dict(
                tickfont=dict(color=WHITE, size=10),
                gridcolor="#333333",
                direction="clockwise",
                period=360,
                tickmode="array",
                tickvals=theta_vals,
                ticktext=hours_labels,
            ),
        )

        # Left chart — L12M green
        fig_l12m = go.Figure()
        fig_l12m.add_trace(
            go.Barpolar(
                r=l12m_avg["avg_minutes"].tolist(),
                theta=theta_vals,
                width=[12] * 24,
                name="Last 12 Months",
                marker_color=GREEN,
                opacity=0.75,
                hovertemplate=(
                    "%{customdata}<br>%{r:.1f} min/day<extra>Last 12 Months</extra>"
                ),
                customdata=hours_labels,
            )
        )
        fig_l12m.update_layout(
            **PLOTLY_LAYOUT,
            polar=polar_layout,
            showlegend=False,
            title=dict(
                text="Last 12 Months",
                font=dict(color=WHITE, size=14),
                x=0.5,
                xanchor="center",
            ),
            height=400,
            margin=dict(l=40, r=40, t=50, b=40),
        )

        # Right chart — All Time purple
        fig_all = go.Figure()
        fig_all.add_trace(
            go.Barpolar(
                r=all_time_avg["avg_minutes_listened"].tolist(),
                theta=theta_vals,
                width=[12] * 24,
                name="All Time",
                marker_color=PURPLE,
                opacity=0.6,
                hovertemplate=(
                    "%{customdata}<br>%{r:.1f} min/day<extra>All Time</extra>"
                ),
                customdata=hours_labels,
            )
        )
        fig_all.update_layout(
            **PLOTLY_LAYOUT,
            polar=polar_layout,
            showlegend=False,
            title=dict(
                text="All Time",
                font=dict(color=WHITE, size=14),
                x=0.5,
                xanchor="center",
            ),
            height=400,
            margin=dict(l=40, r=40, t=50, b=40),
        )

        return html.Div(
            [
                html.Div(
                    dcc.Graph(figure=fig_l12m, config={"displayModeBar": False}),
                    style={"flex": "1", "minWidth": "0"},
                ),
                html.Div(
                    dcc.Graph(figure=fig_all, config={"displayModeBar": False}),
                    style={"flex": "1", "minWidth": "0"},
                ),
            ],
            style={"display": "flex", "gap": "16px"},
        )

    def _build_day_of_week(
        self, daily: pd.DataFrame, all_plays: pd.DataFrame
    ) -> dcc.Graph:
        """Build day of week clustered bar chart.

        Green on LEFT (L12M), purple on RIGHT (All Time). Legend in top right.

        :param daily: Daily listening DataFrame
        :param all_plays: Valid plays DataFrame
        :return: Plotly Graph component
        """
        cutoff = datetime.now() - timedelta(days=365)

        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        df["day_name"] = df["date"].dt.day_name()
        df["day_num"] = df["date"].dt.dayofweek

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
        # Green LEFT (L12M first in trace order = left position)
        fig.add_trace(
            go.Bar(
                x=l12m_avg["day_name"],
                y=l12m_avg["hours_listened"],
                name="Last 12 Months",
                marker_color=GREEN,
                opacity=0.85,
                hovertemplate=(
                    "%{x}<br>%{y:.2f} hours/day<extra>Last 12 Months</extra>"
                ),
            )
        )
        # Purple RIGHT (All Time second = right position)
        fig.add_trace(
            go.Bar(
                x=all_avg["day_name"],
                y=all_avg["hours_listened"],
                name="All Time",
                marker_color=PURPLE,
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

    def _build_top_artists(self, expanded: pd.DataFrame) -> dcc.Graph:
        """Build top 20 artists with color by song rank position.

        Color 1 (green) = each artist's #1 most-played song, color 2
        (purple) = #2, etc. Same colour across all 20 artists for the same
        song rank. Songs with ≤5 plays are aggregated into grey "Other" bar.
        Hover: "Song - Artist\\nN plays".

        :param expanded: expanded_valid_plays DataFrame
        :return: Plotly Graph component
        """
        if expanded.empty:
            return self._empty_chart()

        # Get top 20 artists by total plays from expanded DF
        artist_counts = (
            expanded.groupby("artistName").size().reset_index(name="play_count")
        )
        top = artist_counts.nlargest(_TOP_N, "play_count")
        top_names = top["artistName"].tolist()

        # Get per-artist per-song play counts, keeping original artist for hover
        subset = expanded[expanded["artistName"].isin(top_names)].copy()
        # originalArtistName is the song's creator; use it for hover text
        artist_songs = (
            subset.groupby(["artistName", "trackName", "originalArtistName"])
            .size()
            .reset_index(name="plays")
        )
        # Where multiple originalArtistName values exist per (artist, track),
        # keep the one with the most plays (should be consistent, but guard it)
        artist_songs = (
            artist_songs.sort_values("plays", ascending=False)
            .drop_duplicates(subset=["artistName", "trackName"])
            .reset_index(drop=True)
        )

        # For each artist, rank songs by plays and assign rank position
        artist_songs["rank"] = (
            artist_songs.groupby("artistName")["plays"]
            .rank(method="first", ascending=False)
            .astype(int)
        )

        reversed_names = list(reversed(top_names))

        # Pre-index artist songs by artist name for fast lookups
        above_threshold = artist_songs[artist_songs["plays"] > _OTHER_THRESHOLD]
        below_threshold = artist_songs[artist_songs["plays"] <= _OTHER_THRESHOLD]

        # Build lookup: artist -> {rank -> row_dict}
        artist_rank_lookup: dict[str, dict[int, dict]] = {}
        for aname, rank_val, plays, track, orig in zip(
            above_threshold["artistName"],
            above_threshold["rank"].astype(int),
            above_threshold["plays"].astype(int),
            above_threshold["trackName"],
            above_threshold["originalArtistName"],
        ):
            if aname not in artist_rank_lookup:
                artist_rank_lookup[aname] = {}
            artist_rank_lookup[aname][rank_val] = {
                "plays": plays,
                "trackName": track,
                "originalArtistName": str(orig),
            }

        # Find the maximum rank needed
        max_rank = (
            int(above_threshold["rank"].max()) if not above_threshold.empty else 0
        )

        # Other data
        other_data: dict[str, int] = {}
        if not below_threshold.empty:
            other_agg = below_threshold.groupby("artistName")["plays"].sum()
            for aname in top_names:
                if aname in other_agg.index:
                    other_data[aname] = int(other_agg[aname])

        fig = go.Figure()

        # Add traces by rank position (rank 1 first in stack, etc.)
        for rank in range(1, max_rank + 1):
            x_values = []
            y_values = []
            hover_texts = []

            for artist in reversed_names:
                rank_data = artist_rank_lookup.get(artist, {}).get(rank)
                if rank_data:
                    x_values.append(rank_data["plays"])
                    y_values.append(artist)
                    hover_texts.append(
                        f"{rank_data['trackName']} - {rank_data['originalArtistName']}<br>{rank_data['plays']} plays"
                    )
                else:
                    x_values.append(0)
                    y_values.append(artist)
                    hover_texts.append("")

            colour = CHART_COLOURS[(rank - 1) % len(CHART_COLOURS)]

            fig.add_trace(
                go.Bar(
                    x=x_values,
                    y=y_values,
                    orientation="h",
                    marker_color=colour,
                    opacity=0.85,
                    showlegend=False,
                    hovertemplate="%{customdata}<extra></extra>",
                    customdata=hover_texts,
                )
            )

        # Add grey "Other" bar for songs with ≤5 plays
        if other_data:
            x_values = []
            y_values = []
            hover_texts = []
            for artist in reversed_names:
                plays = other_data.get(artist, 0)
                x_values.append(plays)
                y_values.append(artist)
                hover_texts.append(f"Other<br>{plays} plays" if plays > 0 else "")

            fig.add_trace(
                go.Bar(
                    x=x_values,
                    y=y_values,
                    orientation="h",
                    marker_color="rgba(150, 150, 150, 0.4)",
                    showlegend=False,
                    hovertemplate="%{customdata}<extra></extra>",
                    customdata=hover_texts,
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(showgrid=False, title=None, ticksuffix="  "),
            showlegend=False,
            height=max(30 * _TOP_N, 400),
            margin=dict(l=160, r=20, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_top_songs(self, songs: pd.DataFrame) -> dcc.Graph:
        """Build top 20 songs as horizontal stacked bars by year.

        Labels: "Song Name<br>Artist Name" — two lines.
        Colour assigned by year from CHART_COLOURS palette.
        Year legend above plot below title (1 row).
        Increased left margin for label spacing.
        Reduced height to ~2/3 of original.

        :param songs: Plays per song DataFrame
        :return: Plotly Graph component
        """
        if songs.empty:
            return self._empty_chart()

        top = songs.nlargest(_TOP_N, "play_count")
        top_keys = list(zip(top["artistName"], top["trackName"]))
        labels = [format_song_label(track, artist) for artist, track in top_keys]

        songs_year = self._data.get("plays_per_year", pd.DataFrame())

        if songs_year.empty:
            reversed_labels = list(reversed(labels))
            top_rev = top.iloc[::-1]
            fig = go.Figure()
            fig.add_trace(
                go.Bar(
                    x=top_rev["play_count"].tolist(),
                    y=reversed_labels,
                    orientation="h",
                    marker_color=GREEN,
                    opacity=0.85,
                    showlegend=False,
                    hovertemplate="%{x:,} plays<extra></extra>",
                )
            )
            fig.update_layout(
                **PLOTLY_LAYOUT,
                xaxis=dict(**AXIS_STYLE, title="Plays"),
                yaxis=dict(
                    showgrid=False,
                    title=None,
                    ticksuffix="  ",
                    tickfont=dict(size=10),
                ),
                showlegend=False,
                height=max(36 * _TOP_N, 400),
                margin=dict(l=260, r=20, t=10, b=40),
            )
            return dcc.Graph(figure=fig, config={"displayModeBar": False})

        years = sorted(songs_year["year"].unique())
        year_colours = {
            year: CHART_COLOURS[i % len(CHART_COLOURS)] for i, year in enumerate(years)
        }
        reversed_labels = list(reversed(labels))
        reversed_keys = list(reversed(top_keys))

        fig = go.Figure()
        # Pre-index year data by (artist, track, year) for O(1) lookups
        year_lookup = dict(
            zip(
                zip(
                    songs_year["artistName"],
                    songs_year["trackName"],
                    songs_year["year"],
                ),
                songs_year["plays"].astype(int),
            )
        )

        for year in years:
            year_values = []
            for artist, track in reversed_keys:
                year_values.append(year_lookup.get((artist, track, year), 0))

            if sum(year_values) == 0:
                continue

            fig.add_trace(
                go.Bar(
                    x=year_values,
                    y=reversed_labels,
                    orientation="h",
                    name=str(year),
                    marker_color=year_colours[year],
                    opacity=0.85,
                    showlegend=True,
                    hovertemplate=f"{year}<br>%{{x:,}} plays<extra></extra>",
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(
                showgrid=False,
                title=None,
                ticksuffix="  ",
                tickfont=dict(size=10),
            ),
            showlegend=True,
            legend=dict(
                font=dict(size=11),
                orientation="h",
                yanchor="bottom",
                y=1.02,
                xanchor="left",
                x=0,
            ),
            height=max(36 * _TOP_N, 400),
            margin=dict(l=260, r=20, t=40, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_top_albums(
        self, albums: pd.DataFrame, all_plays: pd.DataFrame
    ) -> dcc.Graph:
        """Build top 20 albums with color by song rank position.

        Single artist per album (uses plays_per_album.artistName as canonical).
        Same stacking/colour/grey-other style as Top 20 Artists.
        Hover: "Song - Artist\\nN plays".

        :param albums: Plays per album DataFrame
        :param all_plays: Valid plays DataFrame
        :return: Plotly Graph component
        """
        if albums.empty:
            return self._empty_chart()

        # Filter albums with 5+ unique tracks
        filtered = albums[albums["unique_tracks"] >= _MIN_ALBUM_TRACKS]
        if filtered.empty:
            return self._empty_chart()

        top = filtered.nlargest(_TOP_N, "play_count")

        # Build labels — album + single canonical artist from plays_per_album
        labels = []
        top_album_keys: list[tuple[str, str]] = []  # (albumName, artistName)
        for _, row in top.iterrows():
            album = str(row["albumName"])
            artist = str(row["artistName"])
            top_album_keys.append((album, artist))
            labels.append(f"{album}<br>{artist}")

        top_album_names = [k[0] for k in top_album_keys]
        top_album_artists = [k[1] for k in top_album_keys]

        # Get per-album per-song play counts from valid_plays
        # Filter by (albumName, artistName) pairs to avoid cross-artist pooling
        top_album_keys_df = pd.DataFrame(
            list(top_album_keys), columns=["albumName", "artistName"]
        )
        album_plays_subset = all_plays.merge(
            top_album_keys_df, on=["albumName", "artistName"], how="inner"
        )
        album_song_data = (
            album_plays_subset.groupby(["albumName", "artistName", "trackName"])
            .size()
            .reset_index(name="plays")
        )

        # Assign rank within each (album, artist)
        album_song_data["rank"] = (
            album_song_data.groupby(["albumName", "artistName"])["plays"]
            .rank(method="first", ascending=False)
            .astype(int)
        )

        reversed_labels = list(reversed(labels))
        reversed_keys = list(reversed(top_album_keys))

        # Pre-index album song data for fast lookups
        above_threshold = album_song_data[album_song_data["plays"] > _OTHER_THRESHOLD]
        below_threshold = album_song_data[album_song_data["plays"] <= _OTHER_THRESHOLD]

        # Build lookup: (album, artist) -> {rank -> row_dict}
        album_rank_lookup: dict[tuple, dict[int, dict]] = {}
        for album_name, artist_name, rank_val, plays, track in zip(
            above_threshold["albumName"],
            above_threshold["artistName"],
            above_threshold["rank"].astype(int),
            above_threshold["plays"].astype(int),
            above_threshold["trackName"],
        ):
            key = (album_name, artist_name)
            if key not in album_rank_lookup:
                album_rank_lookup[key] = {}
            album_rank_lookup[key][rank_val] = {
                "plays": plays,
                "trackName": track,
            }

        max_rank = (
            int(above_threshold["rank"].max()) if not above_threshold.empty else 0
        )

        other_data: dict[tuple[str, str], int] = {}
        if not below_threshold.empty:
            other_agg = below_threshold.groupby(["albumName", "artistName"])[
                "plays"
            ].sum()
            for album, artist in top_album_keys:
                if (album, artist) in other_agg.index:
                    other_data[(album, artist)] = int(other_agg[(album, artist)])

        fig = go.Figure()

        # Add traces by rank position
        for rank in range(1, max_rank + 1):
            x_values = []
            y_values = []
            hover_texts = []

            for i, (album, artist) in enumerate(reversed_keys):
                rank_data = album_rank_lookup.get((album, artist), {}).get(rank)
                if rank_data:
                    x_values.append(rank_data["plays"])
                    y_values.append(reversed_labels[i])
                    hover_texts.append(
                        f"{rank_data['trackName']} - {artist}<br>"
                        f"{rank_data['plays']} plays"
                    )
                else:
                    x_values.append(0)
                    y_values.append(reversed_labels[i])
                    hover_texts.append("")

            colour = CHART_COLOURS[(rank - 1) % len(CHART_COLOURS)]

            fig.add_trace(
                go.Bar(
                    x=x_values,
                    y=y_values,
                    orientation="h",
                    marker_color=colour,
                    opacity=0.85,
                    showlegend=False,
                    hovertemplate="%{customdata}<extra></extra>",
                    customdata=hover_texts,
                )
            )

        # Add grey "Other" bar for songs with ≤5 plays
        if other_data:
            x_values = []
            y_values = []
            hover_texts = []
            for i, (album, artist) in enumerate(reversed_keys):
                plays = other_data.get((album, artist), 0)
                x_values.append(plays)
                y_values.append(reversed_labels[i])
                hover_texts.append(f"Other<br>{plays} plays" if plays > 0 else "")

            fig.add_trace(
                go.Bar(
                    x=x_values,
                    y=y_values,
                    orientation="h",
                    marker_color="rgba(150, 150, 150, 0.4)",
                    showlegend=False,
                    hovertemplate="%{customdata}<extra></extra>",
                    customdata=hover_texts,
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(
                showgrid=False,
                title=None,
                ticksuffix="  ",
                tickfont=dict(size=10),
            ),
            showlegend=False,
            height=max(30 * _TOP_N, 400),
            margin=dict(l=260, r=20, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    # ── Helpers ──────────────────────────────────────────────────────────

    @staticmethod
    def _empty_chart() -> dcc.Graph:
        """Return an empty chart placeholder.

        :return: Empty Plotly Graph
        """
        return dcc.Graph(
            figure=go.Figure().update_layout(**PLOTLY_LAYOUT, height=200),
            config={"displayModeBar": False},
        )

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
        # Monday-based week start
        df["week_start"] = df["date_dt"] - pd.to_timedelta(
            df["date_dt"].dt.dayofweek, unit="D"
        )

        weekly_counts = df.groupby("week_start").size().reset_index(name="plays")
        if weekly_counts.empty:
            return ("N/A", "", 0)

        best = weekly_counts.loc[weekly_counts["plays"].idxmax()]
        monday = best["week_start"]
        sunday = monday + timedelta(days=6)

        def _fmt_date(dt: pd.Timestamp) -> str:
            return f"{dt.strftime('%A')} {_ordinal(dt.day)} " f"{dt.strftime('%B %Y')}"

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
            df["date_dt"].dt.dayofweek, unit="D"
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
        date_str = f"{row['date'].strftime('%A')} {_ordinal(row['date'].day)} {row['date'].strftime('%B %Y')}"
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
        albums = valid_plays["albumName"].dropna()
        albums = albums[albums != ""]
        return albums.nunique()

    @staticmethod
    def _calculate_listening_streak(daily: pd.DataFrame) -> int:
        """Calculate longest consecutive days with listening activity.

        :param daily: Daily listening DataFrame
        :return: Longest streak in days
        """
        df = daily.copy()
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
