"""Overview tab — all-time summary stats and listening patterns.

Phase 2 redesign:
  - Row 1: 6 stat cards
  - Row 2: 3 highlight cards (top artist/song/album)
  - Row 3: 2 highlight cards (most listened day / most played in a day)
  - Listening Over Time: weekly area + 30-day rolling average
  - Cumulative Listening by Year: multi-line, x-axis = month names
  - Listening Clock + Day of Week side by side (50/50)
  - Top 20 Artists/Songs/Albums: horizontal stacked bars (by songs/artists)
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
_OTHER_LABEL = "Other"
_STACKED_SONGS_PER_ARTIST = 5


class OverviewTab:
    """Renders the Overview tab with all-time summary statistics and patterns.

    Visualisations (top to bottom):
      - Summary stat cards (6)
      - Highlight cards: top artist / song / album (3)
      - Highlight cards: most listened day / most played in a day (2)
      - Listening over time (weekly area + 30-day rolling average)
      - Cumulative listening by year (multi-line)
      - Listening clock + day of week (side by side)
      - Top 20 artists (horizontal stacked by songs)
      - Top 20 songs (horizontal stacked by songs, same style)
      - Top 20 albums (horizontal stacked by songs)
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
        top_album_name, top_album_plays = self._get_top_item(
            albums, "albumName", "play_count"
        )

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
                    subtitle=f"{format_number(top_album_plays)} plays",
                ),
            ]
        )

        # Row 3 — day highlights
        most_day_date, most_day_hours = self._get_most_listened_day(daily)
        most_played_song, most_played_artist, most_played_count = (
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
                    subtitle=f"{most_played_artist} - {most_played_count} plays",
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
                day_highlight_row,
                create_section_header("Listening Over Time"),
                self._build_listening_over_time(daily),
                create_section_header("Cumulative Listening by Year"),
                self._build_cumulative_by_year(daily),
                create_section_header("Listening Clock & Day of Week"),
                self._build_clock_and_dow(hourly, daily, all_plays),
                create_section_header("Top 20 Artists"),
                self._build_top_artists_stacked(artists, all_plays),
                create_section_header("Top 20 Songs"),
                self._build_top_songs_stacked(songs),
                create_section_header("Top 20 Albums"),
                self._build_top_albums_stacked(albums, all_plays),
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register any interactive callbacks for the overview tab.

        :param app: Dash app instance
        """
        pass

    # ── Chart builders ───────────────────────────────────────────────────

    def _build_listening_over_time(self, daily: pd.DataFrame) -> dcc.Graph:
        """Build weekly area chart (green) with 30-day rolling average (purple).

        :param daily: Daily listening DataFrame
        :return: Plotly Graph component
        """
        df = daily.copy()
        df["date"] = pd.to_datetime(df["date"])
        weekly = df.resample("W", on="date")["hours_listened"].sum().reset_index()

        # 30-day rolling average on daily data, then sample at weekly points
        df_sorted = df.sort_values("date").set_index("date")
        rolling = df_sorted["hours_listened"].rolling("30D").mean() * 7  # weekly equiv
        rolling = rolling.reset_index()
        rolling.columns = ["date", "rolling_avg"]

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=weekly["date"],
                y=weekly["hours_listened"],
                fill="tozeroy",
                line=dict(color=GREEN, width=1),
                fillcolor="rgba(29, 185, 84, 0.3)",
                name="Weekly",
                hovertemplate="%{x|%b %d, %Y}<br>%{y:.1f} hours<extra></extra>",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=rolling["date"],
                y=rolling["rolling_avg"],
                line=dict(color=PURPLE, width=2.5),
                name="30-Day Average",
                hovertemplate=("%{x|%b %d, %Y}<br>%{y:.1f} hours (avg)<extra></extra>"),
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None),
            yaxis=dict(**AXIS_STYLE, title="Hours"),
            legend=dict(font=dict(size=11), orientation="h", y=1.08, x=0),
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
                        f"{year}<br>" "Day %{x}<br>" "%{y:,.0f} hours<extra></extra>"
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
                ],
            ),
            yaxis=dict(**AXIS_STYLE, title="Cumulative Hours"),
            legend=dict(font=dict(size=11)),
            height=380,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_clock_and_dow(
        self,
        hourly: pd.DataFrame,
        daily: pd.DataFrame,
        all_plays: pd.DataFrame,
    ) -> dbc.Row:
        """Build listening clock (polar) + day of week (clustered bar) side by side.

        Left: Single polar chart with All Time (purple, behind) and Last 12 Months
        (green, front), both with transparency and legend.
        Right: Clustered bar chart with both periods, green + purple.

        :param hourly: Hourly listening pattern DataFrame
        :param daily: Daily listening DataFrame
        :param all_plays: Valid plays DataFrame
        :return: Row with two charts
        """
        # ── All-time hourly data ────────────────────────────────────────
        all_time_avg = hourly.groupby("time_of_day")["avg_minutes_listened"].mean()
        all_time_avg = all_time_avg.reset_index()
        all_time_avg["hour"] = all_time_avg["time_of_day"].str[:2].astype(int)
        all_time_avg = all_time_avg.sort_values("hour")

        # ── L12M hourly data ────────────────────────────────────────────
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

        # ── Polar chart (both periods overlaid) ─────────────────────────
        hours_labels = [f"{h}:00" for h in range(24)]

        polar_fig = go.Figure()
        # All time behind (purple)
        polar_fig.add_trace(
            go.Barpolar(
                r=all_time_avg["avg_minutes_listened"],
                theta=hours_labels,
                name="All Time",
                marker_color=PURPLE,
                opacity=0.4,
                hovertemplate="%{theta}<br>%{r:.1f} min/day<extra>All Time</extra>",
            )
        )
        # L12M front (green)
        polar_fig.add_trace(
            go.Barpolar(
                r=l12m_avg["avg_minutes"],
                theta=hours_labels,
                name="Last 12 Months",
                marker_color=GREEN,
                opacity=0.7,
                hovertemplate=(
                    "%{theta}<br>%{r:.1f} min/day<extra>Last 12 Months</extra>"
                ),
            )
        )
        polar_fig.update_layout(
            **PLOTLY_LAYOUT,
            polar=dict(
                bgcolor=DARK_SURFACE,
                radialaxis=dict(
                    showticklabels=True,
                    tickfont=dict(color=TEXT_SECONDARY, size=9),
                    gridcolor="#333333",
                ),
                angularaxis=dict(
                    tickfont=dict(color=WHITE, size=10),
                    gridcolor="#333333",
                    direction="clockwise",
                    period=24,
                ),
            ),
            legend=dict(font=dict(size=11), orientation="h", y=-0.05, x=0.1),
            height=420,
            margin=dict(l=40, r=40, t=30, b=50),
        )

        # ── Day of week clustered bar ───────────────────────────────────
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
        l12m_avg_dow = (
            l12m_df.groupby(["day_num", "day_name"])["hours_listened"]
            .mean()
            .reset_index()
            .sort_values("day_num")
        )

        dow_fig = go.Figure()
        dow_fig.add_trace(
            go.Bar(
                x=all_avg["day_name"],
                y=all_avg["hours_listened"],
                name="All Time",
                marker_color=PURPLE,
                opacity=0.7,
                hovertemplate="%{x}<br>%{y:.2f} hours/day<extra>All Time</extra>",
            )
        )
        dow_fig.add_trace(
            go.Bar(
                x=l12m_avg_dow["day_name"],
                y=l12m_avg_dow["hours_listened"],
                name="Last 12 Months",
                marker_color=GREEN,
                opacity=0.85,
                hovertemplate=(
                    "%{x}<br>%{y:.2f} hours/day<extra>Last 12 Months</extra>"
                ),
            )
        )
        dow_fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="group",
            xaxis=dict(
                **AXIS_STYLE,
                title=None,
                categoryorder="array",
                categoryarray=day_order,
            ),
            yaxis=dict(**AXIS_STYLE, title="Avg Hours / Day"),
            legend=dict(font=dict(size=11), orientation="h", y=-0.12, x=0.2),
            height=420,
            margin=dict(l=50, r=20, t=30, b=60),
        )

        return dbc.Row(
            [
                dbc.Col(
                    dcc.Graph(figure=polar_fig, config={"displayModeBar": False}),
                    md=6,
                ),
                dbc.Col(
                    dcc.Graph(figure=dow_fig, config={"displayModeBar": False}),
                    md=6,
                ),
            ]
        )

    def _build_top_artists_stacked(
        self, artists: pd.DataFrame, all_plays: pd.DataFrame
    ) -> dcc.Graph:
        """Build top 20 artists as horizontal stacked bars subdivided by songs.

        Each bar is subdivided by the artist's top songs + "Other". Legend on right.

        :param artists: Plays per artist DataFrame
        :param all_plays: Valid plays DataFrame
        :return: Plotly Graph component
        """
        if artists.empty:
            return self._empty_chart()

        top = artists.nlargest(_TOP_N, "play_count")
        top_names = top["artistName"].tolist()

        # Get per-artist per-song play counts
        artist_songs = (
            all_plays[all_plays["artistName"].isin(top_names)]
            .groupby(["artistName", "trackName"])
            .size()
            .reset_index(name="plays")
        )

        # Build song segments
        all_song_labels = set()
        artist_song_map = {}
        for artist in top_names:
            a_songs = artist_songs[artist_songs["artistName"] == artist].sort_values(
                "plays", ascending=False
            )
            top_songs = a_songs.head(_STACKED_SONGS_PER_ARTIST)
            other_plays = a_songs.iloc[_STACKED_SONGS_PER_ARTIST:]["plays"].sum()
            song_dict = dict(zip(top_songs["trackName"], top_songs["plays"]))
            if other_plays > 0:
                song_dict[_OTHER_LABEL] = int(other_plays)
            artist_song_map[artist] = song_dict
            all_song_labels.update(song_dict.keys())

        # Assign colours to song labels
        sorted_labels = sorted(all_song_labels - {_OTHER_LABEL})
        colour_map = {
            label: CHART_COLOURS[i % len(CHART_COLOURS)]
            for i, label in enumerate(sorted_labels)
        }
        colour_map[_OTHER_LABEL] = "#555555"

        # Build traces — one per unique song label
        reversed_names = list(reversed(top_names))
        fig = go.Figure()
        shown_labels = set()

        for label in sorted_labels + [_OTHER_LABEL]:
            values = []
            for artist in reversed_names:
                values.append(artist_song_map.get(artist, {}).get(label, 0))

            if sum(values) == 0:
                continue

            fig.add_trace(
                go.Bar(
                    x=values,
                    y=reversed_names,
                    orientation="h",
                    name=label[:30] if label != _OTHER_LABEL else _OTHER_LABEL,
                    marker_color=colour_map[label],
                    showlegend=label not in shown_labels,
                    legendgroup=label,
                    hovertemplate=f"{label}<br>%{{y}}<br>%{{x:,}} plays<extra></extra>",
                )
            )
            shown_labels.add(label)

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(showgrid=False, title=None, ticksuffix="  "),
            legend=dict(
                font=dict(size=9),
                orientation="v",
                yanchor="top",
                y=1,
                xanchor="left",
                x=1.02,
            ),
            height=max(45 * _TOP_N, 500),
            margin=dict(l=160, r=200, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_top_songs_stacked(self, songs: pd.DataFrame) -> dcc.Graph:
        """Build top 20 songs as horizontal stacked bars by year.

        Label format: "Song Name (Remix Info)\\nArtist Name"

        :param songs: Plays per song DataFrame
        :return: Plotly Graph component
        """
        if songs.empty:
            return self._empty_chart()

        top = songs.nlargest(_TOP_N, "play_count")
        top_keys = list(zip(top["artistName"], top["trackName"]))
        labels = [format_song_label(track, artist) for artist, track in top_keys]

        # Get yearly breakdown from plays_per_year
        songs_year = self._data.get("plays_per_year", pd.DataFrame())

        if songs_year.empty:
            # Fallback to simple bars
            reversed_labels = list(reversed(labels))
            top_rev = top.iloc[::-1]
            fig = go.Figure()
            fig.add_trace(
                go.Bar(
                    x=top_rev["play_count"].tolist(),
                    y=reversed_labels,
                    orientation="h",
                    marker_color=GREEN,
                    hovertemplate="%{y}<br>%{x:,} plays<extra></extra>",
                )
            )
            fig.update_layout(
                **PLOTLY_LAYOUT,
                xaxis=dict(**AXIS_STYLE, title="Plays"),
                yaxis=dict(showgrid=False, title=None, ticksuffix="  "),
                showlegend=False,
                height=max(55 * _TOP_N, 500),
                margin=dict(l=220, r=20, t=10, b=40),
            )
            return dcc.Graph(figure=fig, config={"displayModeBar": False})

        years = sorted(songs_year["year"].unique())
        reversed_labels = list(reversed(labels))
        reversed_keys = list(reversed(top_keys))

        fig = go.Figure()
        for i, year in enumerate(years):
            year_data = songs_year[songs_year["year"] == year]
            year_values = []
            for artist, track in reversed_keys:
                match = year_data[
                    (year_data["artistName"] == artist)
                    & (year_data["trackName"] == track)
                ]
                year_values.append(
                    int(match["plays"].iloc[0]) if not match.empty else 0
                )

            fig.add_trace(
                go.Bar(
                    x=year_values,
                    y=reversed_labels,
                    orientation="h",
                    name=str(year),
                    marker_color=CHART_COLOURS[i % len(CHART_COLOURS)],
                    hovertemplate=(
                        f"{year}<br>%{{y}}<br>%{{x:,}} plays<extra></extra>"
                    ),
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(showgrid=False, title=None, ticksuffix="  "),
            legend=dict(
                font=dict(size=10),
                orientation="v",
                yanchor="top",
                y=1,
                xanchor="left",
                x=1.02,
            ),
            height=max(55 * _TOP_N, 500),
            margin=dict(l=220, r=120, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_top_albums_stacked(
        self, albums: pd.DataFrame, all_plays: pd.DataFrame
    ) -> dcc.Graph:
        """Build top 20 albums as horizontal stacked bars subdivided by songs.

        Label format: "Album Name\\nArtist Name" (or "Multiple Artists" if >1).

        :param albums: Plays per album DataFrame
        :param all_plays: Valid plays DataFrame
        :return: Plotly Graph component
        """
        if albums.empty:
            return self._empty_chart()

        top = albums.nlargest(_TOP_N, "play_count")

        # Build labels — album + artist(s)
        labels = []
        top_album_names = []
        for _, row in top.iterrows():
            album = row["albumName"]
            top_album_names.append(album)
            # Get artists for this album
            album_plays = all_plays[all_plays["albumName"] == album]
            artists = album_plays["artistName"].unique()
            if len(artists) == 1:
                labels.append(f"{album}<br>{artists[0]}")
            elif len(artists) <= 3:
                labels.append(f"{album}<br>{', '.join(artists[:3])}")
            else:
                labels.append(f"{album}<br>Multiple Artists")

        # Get per-album per-song play counts
        album_songs = (
            all_plays[all_plays["albumName"].isin(top_album_names)]
            .groupby(["albumName", "trackName"])
            .size()
            .reset_index(name="plays")
        )

        all_song_labels = set()
        album_song_map = {}
        for album in top_album_names:
            a_songs = album_songs[album_songs["albumName"] == album].sort_values(
                "plays", ascending=False
            )
            top_songs = a_songs.head(_STACKED_SONGS_PER_ARTIST)
            other_plays = a_songs.iloc[_STACKED_SONGS_PER_ARTIST:]["plays"].sum()
            song_dict = dict(zip(top_songs["trackName"], top_songs["plays"]))
            if other_plays > 0:
                song_dict[_OTHER_LABEL] = int(other_plays)
            album_song_map[album] = song_dict
            all_song_labels.update(song_dict.keys())

        sorted_labels = sorted(all_song_labels - {_OTHER_LABEL})
        colour_map = {
            label: CHART_COLOURS[i % len(CHART_COLOURS)]
            for i, label in enumerate(sorted_labels)
        }
        colour_map[_OTHER_LABEL] = "#555555"

        reversed_albums = list(reversed(top_album_names))
        reversed_labels = list(reversed(labels))

        fig = go.Figure()
        shown_labels = set()

        for label in sorted_labels + [_OTHER_LABEL]:
            values = []
            for album in reversed_albums:
                values.append(album_song_map.get(album, {}).get(label, 0))

            if sum(values) == 0:
                continue

            fig.add_trace(
                go.Bar(
                    x=values,
                    y=reversed_labels,
                    orientation="h",
                    name=label[:30] if label != _OTHER_LABEL else _OTHER_LABEL,
                    marker_color=colour_map[label],
                    showlegend=label not in shown_labels,
                    legendgroup=label,
                    hovertemplate=f"{label}<br>%{{y}}<br>%{{x:,}} plays<extra></extra>",
                )
            )
            shown_labels.add(label)

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(showgrid=False, title=None, ticksuffix="  "),
            legend=dict(
                font=dict(size=9),
                orientation="v",
                yanchor="top",
                y=1,
                xanchor="left",
                x=1.02,
            ),
            height=max(55 * _TOP_N, 500),
            margin=dict(l=220, r=200, t=10, b=40),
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
        date_str = row["date"].strftime("%A %d %b %Y")
        return (date_str, float(row["hours_listened"]))

    @staticmethod
    def _get_most_played_in_a_day(all_plays: pd.DataFrame) -> tuple[str, str, int]:
        """Find the song with the most plays in a single day.

        :param all_plays: Valid plays DataFrame
        :return: Tuple of (track_name, artist_name, count)
        """
        df = all_plays.copy()
        df["date"] = pd.to_datetime(df["timestamp"]).dt.date
        day_song = (
            df.groupby(["date", "trackName", "artistName"])
            .size()
            .reset_index(name="plays")
        )
        if day_song.empty:
            return ("N/A", "N/A", 0)
        idx = day_song["plays"].idxmax()
        row = day_song.loc[idx]
        return (str(row["trackName"]), str(row["artistName"]), int(row["plays"]))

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
