"""Lookup tab — search for any artist or song and view full listening profile.

Implements Items 19-24 from Round 2 feedback:
 19. Fix top N to 20 for top-songs listing
 20. Monthly plays as area chart (instead of bars)
 21. Artist lookup: stacked bar where songs are stacked by year
 22. Comparison mode: compare two artists or songs
 23. Speed improvement: pre-compute lookup data
 24. Tab state preservation (via show/hide architecture in app.py)
"""

import itertools
from datetime import datetime, timezone
from functools import lru_cache
from threading import RLock
from typing import Optional

import pandas as pd
import plotly.graph_objects as go
from dash import ALL, ClientsideFunction, html, dcc, Input, Output, State, no_update
import dash_bootstrap_components as dbc

from src.dashboard.theme import (
    CHART_COLOURS,
    DARK_SURFACE,
    ACCENT,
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
    format_number,
    generate_bar_colours,
)
from src.dashboard.artist_discovery import ArtistDiscovery, MAX_RESULTS
from src.pipeline.lookup_analytics import calculate_lookup_data
from src.pipeline.period import select_period

_TOP_N = 20


def _full_date(timestamp: pd.Timestamp) -> str:
    """Format a play date with its day, so same-month plays stay distinct.

    :param timestamp: UTC-naive play timestamp
    :return: Date such as "3 May 2023" with no leading zero on the day
    """
    return f"{timestamp.day} {timestamp:%B %Y}"


def _summarise_song_depth(artist_songs: pd.DataFrame) -> dict | None:
    """Summarise how an artist's plays divide between songs in the selected period.

    Ties on play count are broken by song name so the top song is stable.

    :param artist_songs: Artist rows of the artist_song_year table, with trackName, year and plays
    :return: Dict with top_track, top_plays, total, distinct and top_years (sorted ints),
        or None when the artist has no song-level plays
    """
    if artist_songs.empty:
        return None
    totals = artist_songs.groupby("trackName")["plays"].sum()
    top_track, top_plays = min(totals.items(), key=lambda item: (-item[1], item[0]))
    top_years = sorted(
        int(year)
        for year in artist_songs.loc[
            artist_songs["trackName"] == top_track, "year"
        ].unique()
    )
    return {
        "top_track": top_track,
        "top_plays": int(top_plays),
        "total": int(totals.sum()),
        "distinct": int(len(totals)),
        "top_years": top_years,
    }


class LookupTab:
    """Artist / Song lookup with full listening profile and comparison.

    Visualisations:
      - Artist discovery and searchable song selection
      - Profile summary cards
      - Monthly listening area chart (Item 20)
      - Hour x Day-of-week heatmap
      - Yearly stats breakdown
      - Top 20 songs for artist (Item 19)
      - Artist stacked bar: songs × year (Item 21)
      - Optional comparison panel (Item 22)
    """

    def __init__(self, data: dict, *, all_time: "LookupTab | None" = None) -> None:
        """Build lookup tables for one period of listening history.

        :param data: Pipeline results for the selected period
        :param all_time: All-time tab used to report earliest imported dates
            for a bounded period; None when this tab covers all imported history
        """
        self._data = data
        self._all_time = all_time
        # Pre-compute lookup data for speed (Item 23)
        self._precomputed = calculate_lookup_data(data)
        summary = self._precomputed["artist_summary"]
        self._artist_discovery = ArtistDiscovery(
            summary,
            all_time._precomputed["artist_summary"] if all_time else summary,
            data["expanded_records"],
        )
        self._artist_options = self._build_artist_options()
        self._song_options = self._build_song_options()
        summary = self._precomputed["song_summary"]
        self._all_song_options = {
            f"{artist}|||{track}": {
                "label": f"{track} - {artist}",
                "value": f"{artist}|||{track}",
            }
            for artist, track in summary[["artistName", "trackName"]].itertuples(
                index=False, name=None
            )
            if isinstance(artist, str)
            and artist.strip()
            and "|||" not in artist
            and isinstance(track, str)
            and track.strip()
            and "|||" not in track
            and f"{artist}|||{track}".split("|||") == [artist, track]
        }
        # Pipeline data and cached tables are read-only for the app's lifetime.
        # Cached tabs contain only derived history, never browser selections.
        # Serialize cache misses so simultaneous callbacks do not duplicate work.
        lock = RLock()

        @lru_cache(maxsize=4)
        def period_tab(period, year, start_date, end_date, today):
            selected = select_period(
                self._data,
                period,
                year=year,
                start_date=start_date,
                end_date=end_date,
                today=today,
            )
            return LookupTab(selected, all_time=self)

        def get_period_tab(period, year, start_date, end_date):
            if period == "all":
                return self
            today = datetime.now(timezone.utc).date() if period == "rolling" else None
            with lock:
                return period_tab(
                    period,
                    year if period == "year" else None,
                    start_date if period == "custom" else None,
                    end_date if period == "custom" else None,
                    today,
                )

        self._get_period_tab = get_period_tab

    # ── Layout ───────────────────────────────────────────────────────────

    def song_option(self, artist: object, track: object) -> dict | None:
        """Find an unambiguous song identity in this period's profile data.

        :param artist: Exact pipeline artist name
        :param track: Exact pipeline track name
        :return: Exact dropdown option, or None when missing or ambiguous
        """
        if not isinstance(artist, str) or not isinstance(track, str):
            return None
        if not artist.strip() or not track.strip() or "|||" in artist or "|||" in track:
            return None
        if f"{artist}|||{track}".split("|||") != [artist, track]:
            return None
        return self._all_song_options.get(f"{artist}|||{track}")

    def artist_option(self, artist: object) -> dict | None:
        """Find an exact artist with a profile in this period.

        :param artist: Exact pipeline artist name
        :return: Dropdown option, or None when unavailable
        """
        if not isinstance(artist, str) or not artist.strip():
            return None
        summary = self._precomputed["artist_summary"]
        if not summary["artistName"].eq(artist).any():
            return None
        return {"label": artist, "value": artist}

    def period_option(
        self,
        kind: str,
        artist: object,
        track: object,
        period: str,
        year: int | None,
        start_date: str | None,
        end_date: str | None,
    ) -> dict | None:
        """Resolve an exact identity against the currently selected period.

        :param kind: Artist or song profile type
        :param artist: Exact artist name
        :param track: Exact song name, if applicable
        :param period: Shared period selection
        :param year: Selected year, if applicable
        :param start_date: Inclusive custom start date, if applicable
        :param end_date: Inclusive custom end date, if applicable
        :return: Dropdown option, or None when unavailable
        """
        try:
            tab = self._get_period_tab(period, year, start_date, end_date)
        except (ValueError, KeyError):
            return None
        if kind == "artist":
            return tab.artist_option(artist)
        if kind == "song":
            return tab.song_option(artist, track)
        return None

    def get_layout(
        self, song: dict | None = None, *, artist: dict | None = None
    ) -> html.Div:
        """Build the Lookup tab layout with search dropdowns and comparison toggle.

        :param song: Optional validated song option to select initially
        :param artist: Optional validated artist option to select initially
        :return: Div containing lookup tab content
        """
        return html.Div(
            [
                dbc.Row(
                    [
                        dbc.Col(
                            [
                                html.Label(
                                    "Search Type",
                                    style={
                                        "color": TEXT_SECONDARY,
                                        "fontSize": "12px",
                                    },
                                ),
                                dcc.Dropdown(
                                    id="lookup-type",
                                    options=[
                                        {"label": "Artist", "value": "artist"},
                                        {"label": "Song", "value": "song"},
                                    ],
                                    value="song" if song else "artist",
                                    clearable=False,
                                    style={"backgroundColor": CARD_BG},
                                ),
                            ],
                            md=2,
                        ),
                        dbc.Col(
                            [
                                html.Label(
                                    "Primary Selection",
                                    style={
                                        "color": TEXT_SECONDARY,
                                        "fontSize": "12px",
                                    },
                                ),
                                dcc.Dropdown(
                                    id="lookup-search",
                                    options=(
                                        [song or artist]
                                        if song or artist
                                        else self._artist_options
                                    ),
                                    value=(
                                        (song or artist)["value"]
                                        if song or artist
                                        else None
                                    ),
                                    placeholder="Start typing to search...",
                                    searchable=True,
                                    style={"backgroundColor": CARD_BG},
                                ),
                            ],
                            md=5,
                            id="lookup-primary-control",
                            style={} if song else {"display": "none"},
                        ),
                        dbc.Col(
                            [
                                html.Label(
                                    "Compare With (optional)",
                                    style={
                                        "color": TEXT_SECONDARY,
                                        "fontSize": "12px",
                                    },
                                ),
                                dcc.Dropdown(
                                    id="lookup-compare",
                                    options=self._artist_options,
                                    value=None,
                                    placeholder="Compare with...",
                                    searchable=True,
                                    style={"backgroundColor": CARD_BG},
                                ),
                            ],
                            md=5,
                            id="lookup-compare-control",
                            style={} if song or artist else {"display": "none"},
                        ),
                    ],
                    className="mb-4",
                ),
                self._artist_discovery_layout(hidden=bool(song or artist)),
                html.Div(
                    [
                        html.Button(
                            "Back to artist results",
                            id="lookup-artist-back",
                            n_clicks=0,
                            className="btn btn-outline-light mb-3",
                            hidden=bool(song),
                        ),
                        html.Div(id="lookup-content"),
                    ],
                    id="lookup-profile",
                    hidden=not (song or artist),
                ),
            ]
        )

    def _artist_discovery_layout(self, *, hidden: bool) -> html.Section:
        """Keep the search controls and results mounted during profile navigation.

        :param hidden: Whether a song or an artist profile is initially open
        :return: Search controls and bounded artist results region
        """
        controls = [
            (
                "First heard year",
                dcc.Dropdown(
                    id="lookup-artist-first-year",
                    options=[
                        {"label": str(year), "value": year}
                        for year in self._artist_discovery.first_years
                    ],
                    placeholder="Any year",
                ),
            ),
            (
                "Minimum distinct songs",
                dbc.Input(
                    id="lookup-artist-minimum",
                    type="number",
                    min=1,
                    step=1,
                    debounce=True,
                ),
            ),
            (
                "Genre or style",
                dcc.Dropdown(id="lookup-artist-label", placeholder="Any label"),
            ),
        ]
        return html.Section(
            [
                html.H3("Find an artist"),
                html.P(
                    "Search or browse artists in the selected listening period.",
                    className="text-secondary",
                ),
                dbc.Row(
                    [
                        dbc.Col(
                            html.Label(
                                [
                                    "Search artists",
                                    dbc.Input(
                                        id="lookup-artist-query",
                                        type="search",
                                        debounce=0.25,
                                        placeholder="Type an artist name",
                                    ),
                                ],
                                className="d-block",
                            ),
                            md=8,
                        ),
                        dbc.Col(
                            html.Label(
                                [
                                    "Rank by",
                                    dbc.Select(
                                        id="lookup-artist-measure",
                                        options=[
                                            {"label": "Minutes", "value": "time"},
                                            {"label": "Plays", "value": "plays"},
                                        ],
                                        value="time",
                                    ),
                                ],
                                className="d-block",
                            ),
                            md=4,
                        ),
                    ],
                    className="g-2 mb-3",
                ),
                html.Details(
                    [
                        html.Summary("Filters"),
                        dbc.Row(
                            [
                                dbc.Col(
                                    [html.Label(title, htmlFor=control.id), control],
                                    md=4,
                                )
                                for title, control in controls
                            ],
                            className="g-2 my-1",
                        ),
                        html.P(
                            "First heard uses all loaded history. Genre or style matches credited listening in the selected period; totals still cover the whole period.",
                            className="text-secondary small mb-1",
                        ),
                        html.P(
                            id="lookup-artist-coverage",
                            className="text-secondary small",
                        ),
                    ],
                    className="mb-3",
                ),
                html.Div(id="lookup-artist-results"),
            ],
            id="lookup-artist-discovery",
            hidden=hidden,
        )

    def register_callbacks(self, app) -> None:
        """Register lookup tab callbacks.

        :param app: Dash app instance
        """
        period_inputs = (
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
        )

        @app.callback(
            Output("lookup-artist-label", "options"),
            Output("lookup-artist-label", "disabled"),
            Output("lookup-artist-label", "value"),
            Output("lookup-artist-coverage", "children"),
            *period_inputs,
            State("lookup-artist-label", "value"),
        )
        def discovery_labels(period, year, start, end, selected):
            try:
                labels = self._get_period_tab(
                    period, year, start, end
                )._artist_discovery.labels
            except (ValueError, KeyError):
                return [], True, no_update, "Choose a valid listening period."
            return (
                [{"label": label, "value": label} for label in labels],
                not labels,
                selected if selected in labels else None,
                (
                    ""
                    if labels
                    else "No genre or style labels are available for this period."
                ),
            )

        @app.callback(
            Output("lookup-artist-results", "children"),
            *period_inputs,
            Input("lookup-artist-query", "value"),
            Input("lookup-artist-measure", "value"),
            Input("lookup-artist-first-year", "value"),
            Input("lookup-artist-minimum", "value"),
            Input("lookup-artist-label", "value"),
        )
        def discover_artists(
            period, year, start, end, query, measure, first_year, minimum, label
        ):
            try:
                discovery = self._get_period_tab(
                    period, year, start, end
                )._artist_discovery
            except (ValueError, KeyError):
                return html.P("Choose a valid listening period.", role="status")
            query = query.strip() if isinstance(query, str) else None
            rows = discovery.search(query, measure, first_year, minimum, label)
            if not rows:
                return html.P(
                    "No artists match. Try changing the search, filters or listening period.",
                    role="status",
                )
            heading = (
                f"Artist results (up to {MAX_RESULTS})"
                if any((query, first_year, minimum, label))
                else f"Top {MAX_RESULTS} artists by {'plays' if measure == 'plays' else 'minutes'}"
            )
            return [
                html.Div(html.H4(heading), role="status"),
                html.Ol(
                    [
                        html.Li(
                            html.Button(
                                [
                                    html.Strong(row["artistName"]),
                                    html.Span(
                                        f"{row['total_ms'] / 60_000:,.1f} min · {row['total_plays']:,} plays · {row['unique_songs']:,} songs",
                                        className="text-secondary small",
                                    ),
                                ],
                                id={
                                    "type": "lookup-artist-result",
                                    "artist": row["artistName"],
                                },
                                n_clicks=0,
                                className="lookup-artist-result list-group-item list-group-item-action d-flex flex-column text-start",
                            ),
                            className="mb-2",
                            key=row["artistName"],
                        )
                        for row in rows
                    ],
                    className="ps-4",
                ),
            ]

        app.clientside_callback(
            ClientsideFunction(namespace="artistDiscovery", function_name="select"),
            Output("lookup-search", "value", allow_duplicate=True),
            Input(
                {"type": "lookup-artist-result", "artist": ALL}, "n_clicks_timestamp"
            ),
            Input("lookup-artist-back", "n_clicks_timestamp"),
            State({"type": "lookup-artist-result", "artist": ALL}, "id"),
            prevent_initial_call=True,
        )
        app.clientside_callback(
            ClientsideFunction(namespace="artistDiscovery", function_name="show"),
            Output("lookup-artist-discovery", "hidden"),
            Output("lookup-profile", "hidden"),
            Output("lookup-primary-control", "style"),
            Output("lookup-compare-control", "style"),
            Output("lookup-artist-back", "hidden"),
            Input("lookup-type", "value"),
            Input("lookup-search", "value"),
        )

        @app.callback(
            [
                Output("lookup-search", "options"),
                Output("lookup-compare", "options"),
            ],
            Input("lookup-type", "value"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
            State("lookup-search", "value"),
        )
        def update_search_options(
            search_type, period, year, start_date, end_date, value
        ):
            try:
                tab = self._get_period_tab(period, year, start_date, end_date)
            except (ValueError, KeyError):
                return [], []
            if search_type == "song":
                opts = tab._song_options
                if isinstance(value, str) and value in tab._all_song_options:
                    if not any(option["value"] == value for option in opts):
                        opts = opts + [tab._all_song_options[value]]
            else:
                opts = tab._artist_options
                option = tab.artist_option(value)
                if option is not None and not any(o["value"] == value for o in opts):
                    opts = opts + [option]
            return opts, opts

        @app.callback(
            Output("lookup-search", "value"),
            Output("lookup-compare", "value"),
            Input("lookup-search", "options"),
            State("lookup-search", "value"),
            State("lookup-compare", "value"),
        )
        def prune_selections(options, value, compare_value):
            available = {option["value"] for option in options or []}
            return (
                value if value in available else None,
                compare_value if compare_value in available else None,
            )

        @app.callback(
            Output("lookup-content", "children"),
            [
                Input("lookup-type", "value"),
                Input("lookup-search", "value"),
                Input("lookup-compare", "value"),
                Input("genres-period", "value"),
                Input("genres-year", "value"),
                Input("genres-dates", "start_date"),
                Input("genres-dates", "end_date"),
            ],
        )
        def update_lookup(
            search_type: str,
            value: Optional[str],
            compare_value: Optional[str],
            period: str,
            year: int | None,
            start_date: str | None,
            end_date: str | None,
        ):
            try:
                tab = self._get_period_tab(period, year, start_date, end_date)
            except ValueError:
                return html.P(
                    "Choose a valid date range.", style={"color": TEXT_SECONDARY}
                )
            except KeyError:
                return html.P(
                    "Dates are unavailable for this listening history.",
                    style={"color": TEXT_SECONDARY},
                )
            if tab._data["records"].empty:
                return html.P(
                    "No included listening in this period.",
                    style={"color": TEXT_SECONDARY},
                )
            options = (
                tab._artist_options if search_type == "artist" else tab._song_options
            )
            available = {option["value"] for option in options}
            if search_type == "song":
                available.update(tab._all_song_options)
            elif tab.artist_option(value) is not None:
                available.add(value)
            if value not in available:
                value = None
            if compare_value not in available:
                compare_value = None
            if value is None:
                return html.P(
                    "Select an artist or song to view their profile.",
                    style={"color": TEXT_SECONDARY},
                )
            if search_type == "artist":
                return tab._build_artist_profile(value, compare_value)
            return tab._build_song_profile(value, compare_value)

    # ── Artist profile ───────────────────────────────────────────────────

    def _build_artist_profile(
        self, artist_name: str, compare_with: Optional[str] = None
    ) -> html.Div:
        """Build a full listening profile for an artist.

        :param artist_name: Artist name to look up
        :param compare_with: Optional second artist
        :return: Div with artist profile
        """
        pc = self._precomputed
        summary = pc["artist_summary"]
        row = summary[summary["artistName"] == artist_name]

        if row.empty:
            return html.P(
                f"No data found for '{artist_name}'.",
                style={"color": TEXT_SECONDARY},
            )

        row = row.iloc[0]
        total_hours = row["total_ms"] / 3_600_000
        total_plays_count = int(row["total_plays"])
        unique_songs = int(row["unique_songs"])
        first_listen = pd.to_datetime(row["first_listen"])
        last_listen = pd.to_datetime(row["last_listen"])

        yearly = pc["artist_yearly"]
        artist_yearly = yearly[yearly["artistName"] == artist_name]
        if not artist_yearly.empty:
            top_year = artist_yearly.loc[artist_yearly["plays"].idxmax(), "year"]
            top_year_count = int(artist_yearly["plays"].max())
        else:
            top_year = "N/A"
            top_year_count = 0

        stat_cards = create_stat_cards_row(
            [
                create_stat_card("Total Hours", f"{total_hours:.1f}", highlight=True),
                create_stat_card("Total Plays", format_number(total_plays_count)),
                create_stat_card("Unique Songs", format_number(unique_songs)),
                create_stat_card("Top Year", f"{top_year}", f"{top_year_count} plays"),
                self._build_first_play_card(
                    first_listen,
                    self._imported_first(
                        "artist_summary", "first_listen", artistName=artist_name
                    ),
                ),
                self._build_first_observation_card(
                    row["first_observation"],
                    self._imported_first(
                        "artist_summary", "first_observation", artistName=artist_name
                    ),
                ),
            ]
        )

        monthly = pc["artist_monthly"]
        artist_monthly = monthly[monthly["artistName"] == artist_name].sort_values(
            "month_str"
        )
        hour_day = pc["artist_hour_day"]
        artist_hd = hour_day[hour_day["artistName"] == artist_name]

        children = [
            html.H3(
                artist_name,
                style={
                    "color": ACCENT,
                    "fontWeight": "700",
                    "marginBottom": "16px",
                },
            ),
            stat_cards,
            self._build_first_play_note(artist=True),
            self._build_first_observation_note(artist=True),
            self._build_artist_song_depth_section(artist_name, compare_with),
            create_section_header("Monthly Plays"),
            self._build_monthly_area_chart(artist_monthly, artist_name, compare_with),
            create_section_header("Listening Heatmap (Hour x Day)"),
            self._build_hour_day_heatmap_precomputed(artist_hd),
            create_section_header("Yearly Breakdown"),
            self._build_yearly_bar(artist_yearly, artist_name, compare_with),
            create_section_header(f"Top {_TOP_N} Songs"),
            self._build_top_songs_for_artist(artist_name),
            create_section_header("Songs × Year"),
            self._build_artist_songs_by_year(artist_name),
        ]

        return html.Div(children)

    def _build_artist_song_depth_section(
        self, artist_name: str, compare_with: Optional[str] = None
    ) -> html.Div:
        """Build the Song Depth block, with a second block when comparing artists.

        Each block is computed only from its own artist's rows, so a comparison
        never shows numbers for the wrong artist.

        :param artist_name: Artist being viewed
        :param compare_with: Optional second artist
        :return: Div holding the Song Depth heading and one block per artist
        """
        children: list = [create_section_header("Song Depth")]
        children.append(self._build_artist_song_depth(artist_name, label=None))
        if compare_with and compare_with != artist_name:
            children.append(
                self._build_artist_song_depth(compare_with, label=compare_with)
            )
        return html.Div(children)

    def _build_artist_song_depth(
        self, artist_name: str, label: Optional[str]
    ) -> html.Div:
        """Show how one artist's plays divide between their top song and the rest.

        Shares use the artist's qualifying credits from the artist_song_year table,
        the same counts behind Songs × Year, so the bar and chart agree.

        :param artist_name: Artist to summarise
        :param label: Heading for this block when comparing, or None for the main artist
        :return: Div with a headline, a bar, labelled exact values and scope notes
        """
        pc = self._precomputed
        artist_songs = pc["artist_song_year"]
        artist_songs = artist_songs[artist_songs["artistName"] == artist_name]
        depth = _summarise_song_depth(artist_songs)
        children: list = []
        if label is not None:
            children.append(
                html.H5(label, style={"color": ACCENT, "fontWeight": "600"})
            )
        if depth is None:
            children.append(
                html.P(
                    f"No song-level plays for '{artist_name}' in this period.",
                    style={"color": TEXT_SECONDARY},
                )
            )
            return html.Div(children)

        total = depth["total"]
        top_plays = depth["top_plays"]
        rest = total - top_plays
        others = depth["distinct"] - 1
        top_share = top_plays / total * 100
        rest_share = rest / total * 100
        top_track = depth["top_track"]
        if depth["distinct"] == 1:
            headline = f"All {total:,} plays are of one song: {top_track}."
        elif 2 * top_plays > total:
            headline = f"{top_track} accounts for most of the plays."
        elif 2 * top_plays == total:
            headline = f"{top_track} accounts for half of the plays."
        else:
            headline = "No single song accounts for half of the plays."

        bar = html.Div(
            [
                html.Div(
                    style={
                        "width": f"{top_share:.4f}%",
                        "backgroundColor": ACCENT,
                        "height": "100%",
                    }
                ),
                html.Div(
                    style={
                        "width": f"{rest_share:.4f}%",
                        "backgroundColor": TEXT_SECONDARY,
                        "height": "100%",
                    }
                ),
            ],
            style={
                "display": "flex",
                "height": "14px",
                "borderRadius": "7px",
                "overflow": "hidden",
                "margin": "8px 0",
            },
            **{"aria-hidden": "true"},
        )

        years = depth["top_years"]
        years_text = ", ".join(str(year) for year in years)
        other_text = (
            f"{rest:,} {'play' if rest == 1 else 'plays'} across {others:,} other "
            f"{'song' if others == 1 else 'songs'} ({rest_share:.1f}%)"
            if others > 0
            else "None; every play is of the top song"
        )
        first_listen = pd.to_datetime(
            pc["artist_summary"]
            .loc[pc["artist_summary"]["artistName"] == artist_name, "first_listen"]
            .iloc[0]
        )
        last_listen = pd.to_datetime(
            pc["artist_summary"]
            .loc[pc["artist_summary"]["artistName"] == artist_name, "last_listen"]
            .iloc[0]
        )
        archive = [
            f"Top song: {top_track}, {top_plays:,} of {total:,} plays "
            f"({top_share:.1f}%)",
            f"Other songs: {other_text}",
            f"Distinct songs: {depth['distinct']:,}",
            f"Top song years: {years_text} ({len(years)} "
            f"{'year' if len(years) == 1 else 'years'} with plays)",
            f"Plays run from {first_listen:%B %Y} to {last_listen:%B %Y}",
        ]
        children += [
            html.P(headline, style={"color": WHITE, "fontWeight": "600"}),
            html.P(
                [
                    html.Span(
                        "Top song",
                        style={"color": ACCENT, "marginRight": "16px"},
                    ),
                    html.Span("Other songs", style={"color": TEXT_SECONDARY}),
                ],
                style={"fontSize": "12px", "margin": "0"},
            ),
            bar,
            html.Ul(
                [html.Li(line) for line in archive],
                style={
                    "color": TEXT_SECONDARY,
                    "fontSize": "13px",
                    "listStyle": "none",
                    "paddingLeft": "0",
                },
            ),
            html.P(
                "A play is an included record of at least 30 seconds. Each artist "
                "credit counts separately, so main, featured and remix credits can "
                "count for more than one artist. These are play counts, not listening "
                "time. Month-by-month pattern: see Monthly Plays. Song split by year: "
                "see Songs × Year.",
                style={"color": TEXT_SECONDARY, "fontSize": "12px"},
            ),
        ]
        return html.Div(children)

    # ── Song profile ─────────────────────────────────────────────────────

    def _build_song_profile(
        self, song_key: str, compare_with: Optional[str] = None
    ) -> html.Div:
        """Build a full listening profile for a song.

        :param song_key: "artist|||track" key string
        :param compare_with: Optional second song key
        :return: Div with song profile
        """
        parts = song_key.split("|||")
        if len(parts) != 2:
            return html.P("Invalid selection.", style={"color": TEXT_SECONDARY})

        artist_name, track_name = parts
        pc = self._precomputed
        summary = pc["song_summary"]
        row = summary[
            (summary["artistName"] == artist_name)
            & (summary["trackName"] == track_name)
        ]

        if row.empty:
            return html.P(
                f"No data found for '{track_name}' by {artist_name}.",
                style={"color": TEXT_SECONDARY},
            )

        row = row.iloc[0]
        total_hours = row["total_ms"] / 3_600_000
        total_plays_count = int(row["total_plays"])
        first_listen = pd.to_datetime(row["first_listen"])

        yearly = pc["song_yearly"]
        song_yearly = yearly[
            (yearly["artistName"] == artist_name) & (yearly["trackName"] == track_name)
        ]
        if not song_yearly.empty:
            top_year = song_yearly.loc[song_yearly["plays"].idxmax(), "year"]
        else:
            top_year = "N/A"

        stat_cards = create_stat_cards_row(
            [
                create_stat_card("Total Hours", f"{total_hours:.1f}", highlight=True),
                create_stat_card("Total Plays", format_number(total_plays_count)),
                create_stat_card("Top Year", f"{top_year}"),
                self._build_first_play_card(
                    first_listen,
                    self._imported_first(
                        "song_summary",
                        "first_listen",
                        artistName=artist_name,
                        trackName=track_name,
                    ),
                ),
                self._build_first_observation_card(
                    row["first_observation"],
                    self._imported_first(
                        "song_summary",
                        "first_observation",
                        artistName=artist_name,
                        trackName=track_name,
                    ),
                ),
            ]
        )

        monthly = pc["song_monthly"]
        song_monthly = monthly[
            (monthly["artistName"] == artist_name)
            & (monthly["trackName"] == track_name)
        ].sort_values("month_str")

        hour_day = pc["song_hour_day"]
        song_hd = hour_day[
            (hour_day["artistName"] == artist_name)
            & (hour_day["trackName"] == track_name)
        ]

        children = [
            html.H3(
                track_name,
                style={
                    "color": ACCENT,
                    "fontWeight": "700",
                    "marginBottom": "4px",
                },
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
            self._build_first_play_note(artist=False),
            self._build_first_observation_note(artist=False),
            create_section_header("Monthly Plays"),
            self._build_monthly_area_chart_song(
                song_monthly, artist_name, track_name, compare_with
            ),
            create_section_header("Listening Heatmap (Hour x Day)"),
            self._build_hour_day_heatmap_precomputed(song_hd),
            create_section_header("Yearly Breakdown"),
            self._build_yearly_bar_song(
                song_yearly, artist_name, track_name, compare_with
            ),
        ]

        return html.Div(children)

    # ── First play ───────────────────────────────────────────────────────

    def _imported_first(
        self, table: str, field: str, **keys: str
    ) -> pd.Timestamp | None:
        """Find the earliest date in all imported history for a profile.

        :param table: Precomputed summary table name, either artist_summary or song_summary
        :param field: First-play or first-observation column
        :param keys: Column values identifying the artist or song row
        :return: Earliest all-time timestamp, or None when unavailable or all-time
        """
        if self._all_time is None:
            return None
        summary = self._all_time._precomputed[table]
        mask = pd.Series(True, index=summary.index)
        for column, value in keys.items():
            mask &= summary[column] == value
        matched = summary.loc[mask, field]
        if matched.empty or pd.isna(matched.iloc[0]):
            return None
        return pd.to_datetime(matched.iloc[0])

    def _build_first_observation_card(
        self, first: pd.Timestamp, imported_first: pd.Timestamp | None
    ) -> dbc.Card:
        """Show the earliest included dated record in the selected scope.

        :param first: First observation in selected records, possibly missing
        :param imported_first: First observation across imported records, if available
        :return: Scope-labelled observation card
        """
        if self._all_time is None:
            subtitle = "Earliest observation in included imported history"
        elif imported_first is not None and pd.isna(first):
            subtitle = (
                "First observation in selected period. First observation in imported history: "
                f"{_full_date(imported_first)}"
            )
        elif imported_first is not None and imported_first < first:
            subtitle = (
                "First observation in selected period. Earlier observation in imported history: "
                f"{_full_date(imported_first)}"
            )
        else:
            subtitle = "First observation in selected period"
        return create_stat_card(
            "First Observation",
            "Unavailable" if pd.isna(first) else _full_date(first),
            subtitle,
        )

    def _build_first_observation_note(self, *, artist: bool) -> html.P:
        """Explain record-based observations and their limitations.

        :param artist: True for an artist profile, which counts featured and remix credits
        :return: Small explanatory paragraph
        """
        credits = (
            " Artist credits include featured and remix artists." if artist else ""
        )
        return html.P(
            "First Observation is the earliest dated included record, including skips; "
            "it is not necessarily a qualifying play. Records with unknown duration, "
            "over one hour or no valid timestamp are excluded. Earlier listening outside "
            "the imported history is not included." + credits,
            style={"color": TEXT_SECONDARY, "fontSize": "12px"},
        )

    def _build_first_play_card(
        self, first_play: pd.Timestamp, imported_first: pd.Timestamp | None
    ) -> dbc.Card:
        """Build the First Play card for the selected period or all imported history.

        :param first_play: Earliest qualifying play in this tab's selected data
        :param imported_first: Earliest qualifying play in all imported history, or None when unavailable
        :return: Stat card naming the scope of the first play
        """
        if self._all_time is None:
            subtitle = "Earliest play in imported history"
        elif imported_first is not None and imported_first < first_play:
            subtitle = (
                "First play in selected period. Earlier play in imported history: "
                f"{_full_date(imported_first)}"
            )
        else:
            subtitle = "First play in selected period"
        return create_stat_card(
            "First Play",
            _full_date(first_play),
            subtitle,
        )

    def _build_first_play_note(self, *, artist: bool) -> html.P:
        """Explain which records count towards the First Play card.

        Only included records of at least 30 seconds count. Records with an
        unknown duration, a duration over one hour, or no valid timestamp are
        excluded from the period before it is selected.

        :param artist: True for an artist profile, which also counts featured and remix credits
        :return: Small explanatory paragraph shown below the stat cards
        """
        credits = (
            " For artists, plays where they are credited as a featured or remix "
            "artist also count."
            if artist
            else ""
        )
        return html.P(
            "A play is an included record of at least 30 seconds. Records with an "
            "unknown duration, a duration over one hour, or no valid timestamp are "
            "not counted. First Play is the earliest such play in the imported "
            "export; listening before the export is not included." + credits,
            style={"color": TEXT_SECONDARY, "fontSize": "12px"},
        )

    # ── Shared chart builders ────────────────────────────────────────────

    def _build_monthly_area_chart(
        self,
        artist_monthly: pd.DataFrame,
        artist_name: str,
        compare_with: Optional[str],
    ) -> dcc.Graph:
        """Build a monthly area chart for an artist (Item 20).

        Optionally overlay a comparison artist.

        :param artist_monthly: Pre-filtered artist monthly data
        :param artist_name: Primary artist name
        :param compare_with: Optional comparison target
        :return: Plotly Graph component
        """
        fig = go.Figure()

        fig.add_trace(
            go.Scatter(
                x=artist_monthly["month_str"],
                y=artist_monthly["plays"],
                name=artist_name,
                fill="tozeroy",
                line=dict(color=ACCENT, width=2),
                fillcolor="rgba(34, 211, 238, 0.2)",
                hovertemplate=(
                    f"{artist_name}<br>%{{x}}<br>%{{y}} plays<extra></extra>"
                ),
            )
        )

        if compare_with:
            comp_monthly = self._precomputed["artist_monthly"]
            comp_data = comp_monthly[
                comp_monthly["artistName"] == compare_with
            ].sort_values("month_str")
            if not comp_data.empty:
                fig.add_trace(
                    go.Scatter(
                        x=comp_data["month_str"],
                        y=comp_data["plays"],
                        name=compare_with,
                        fill="tozeroy",
                        line=dict(color=CHART_COLOURS[1], width=2),
                        fillcolor="rgba(176, 38, 255, 0.15)",
                        hovertemplate=(
                            f"{compare_with}<br>%{{x}}<br>%{{y}} plays<extra></extra>"
                        ),
                    )
                )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None, tickangle=45, dtick=6),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            legend=dict(font=dict(size=11)),
            height=350,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_monthly_area_chart_song(
        self,
        song_monthly: pd.DataFrame,
        artist_name: str,
        track_name: str,
        compare_with: Optional[str],
    ) -> dcc.Graph:
        """Build a monthly area chart for a song (Item 20).

        :param song_monthly: Pre-filtered song monthly data
        :param artist_name: Artist name
        :param track_name: Track name
        :param compare_with: Optional comparison target
        :return: Plotly Graph component
        """
        fig = go.Figure()

        fig.add_trace(
            go.Scatter(
                x=song_monthly["month_str"],
                y=song_monthly["plays"],
                name=track_name[:30],
                fill="tozeroy",
                line=dict(color=ACCENT, width=2),
                fillcolor="rgba(34, 211, 238, 0.2)",
                hovertemplate=(
                    f"{track_name}<br>%{{x}}<br>%{{y}} plays<extra></extra>"
                ),
            )
        )

        if compare_with:
            comp_parts = compare_with.split("|||")
            if len(comp_parts) == 2:
                comp_artist, comp_track = comp_parts
                comp_monthly = self._precomputed["song_monthly"]
                comp_data = comp_monthly[
                    (comp_monthly["artistName"] == comp_artist)
                    & (comp_monthly["trackName"] == comp_track)
                ].sort_values("month_str")
                if not comp_data.empty:
                    fig.add_trace(
                        go.Scatter(
                            x=comp_data["month_str"],
                            y=comp_data["plays"],
                            name=comp_track[:30],
                            fill="tozeroy",
                            line=dict(color=CHART_COLOURS[1], width=2),
                            fillcolor="rgba(176, 38, 255, 0.15)",
                            hovertemplate=(
                                f"{comp_track}<br>%{{x}}<br>%{{y}} plays<extra></extra>"
                            ),
                        )
                    )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None, tickangle=45, dtick=6),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            legend=dict(font=dict(size=11)),
            height=350,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_hour_day_heatmap_precomputed(
        self, hour_day_data: pd.DataFrame
    ) -> dcc.Graph:
        """Build a 7x24 heatmap from pre-computed hour/day data.

        :param hour_day_data: Pre-filtered hour×day DataFrame
        :return: Plotly Graph component
        """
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

        # Build full grid
        full_grid = pd.DataFrame(
            list(itertools.product(range(7), hours)),
            columns=["day_num", "hour"],
        )

        if hour_day_data.empty:
            merged = full_grid.copy()
            merged["plays"] = 0
        else:
            agg = (
                hour_day_data.groupby(["day_num", "hour"])["plays"].sum().reset_index()
            )
            merged = full_grid.merge(agg, on=["day_num", "hour"], how="left")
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
                    [0.5, "rgba(34, 211, 238, 0.5)"],
                    [1, ACCENT],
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

    def _build_yearly_bar(
        self,
        artist_yearly: pd.DataFrame,
        artist_name: str,
        compare_with: Optional[str],
    ) -> dcc.Graph:
        """Build a bar chart of yearly play counts with optional comparison.

        :param artist_yearly: Pre-filtered artist yearly data
        :param artist_name: Primary artist name
        :param compare_with: Optional comparison target
        :return: Plotly Graph component
        """
        fig = go.Figure()

        fig.add_trace(
            go.Bar(
                x=artist_yearly["year"],
                y=artist_yearly["plays"],
                name=artist_name,
                marker_color=ACCENT,
                hovertemplate=(
                    f"{artist_name}<br>%{{x}}<br>%{{y:,}} plays<extra></extra>"
                ),
            )
        )

        if compare_with:
            comp_yearly = self._precomputed["artist_yearly"]
            comp_data = comp_yearly[comp_yearly["artistName"] == compare_with]
            if not comp_data.empty:
                fig.add_trace(
                    go.Bar(
                        x=comp_data["year"],
                        y=comp_data["plays"],
                        name=compare_with,
                        marker_color=CHART_COLOURS[1],
                        hovertemplate=(
                            f"{compare_with}<br>%{{x}}<br>%{{y:,}} plays<extra></extra>"
                        ),
                    )
                )
                fig.update_layout(barmode="group")

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None, dtick=1),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            legend=dict(font=dict(size=11)),
            height=300,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_yearly_bar_song(
        self,
        song_yearly: pd.DataFrame,
        artist_name: str,
        track_name: str,
        compare_with: Optional[str],
    ) -> dcc.Graph:
        """Build a bar chart of yearly play counts for a song with optional comparison.

        :param song_yearly: Pre-filtered song yearly data
        :param artist_name: Artist name
        :param track_name: Track name
        :param compare_with: Optional comparison target
        :return: Plotly Graph component
        """
        fig = go.Figure()

        fig.add_trace(
            go.Bar(
                x=song_yearly["year"],
                y=song_yearly["plays"],
                name=track_name[:30],
                marker_color=ACCENT,
                hovertemplate=(
                    f"{track_name}<br>%{{x}}<br>%{{y:,}} plays<extra></extra>"
                ),
            )
        )

        if compare_with:
            comp_parts = compare_with.split("|||")
            if len(comp_parts) == 2:
                comp_artist, comp_track = comp_parts
                comp_yearly = self._precomputed["song_yearly"]
                comp_data = comp_yearly[
                    (comp_yearly["artistName"] == comp_artist)
                    & (comp_yearly["trackName"] == comp_track)
                ]
                if not comp_data.empty:
                    fig.add_trace(
                        go.Bar(
                            x=comp_data["year"],
                            y=comp_data["plays"],
                            name=comp_track[:30],
                            marker_color=CHART_COLOURS[1],
                            hovertemplate=(
                                f"{comp_track}<br>"
                                "%{x}<br>"
                                "%{y:,} plays<extra></extra>"
                            ),
                        )
                    )
                    fig.update_layout(barmode="group")

        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title=None, dtick=1),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            legend=dict(font=dict(size=11)),
            height=300,
            margin=DEFAULT_MARGIN,
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_top_songs_for_artist(self, artist_name: str) -> dcc.Graph:
        """Build horizontal bar of top 20 songs for a specific artist (Item 19).

        :param artist_name: Artist name
        :return: Plotly Graph component
        """
        song_year = self._precomputed["artist_song_year"]
        artist_songs = song_year[song_year["artistName"] == artist_name]

        if artist_songs.empty:
            return dcc.Graph(
                figure=go.Figure().update_layout(**PLOTLY_LAYOUT, height=200),
                config={"displayModeBar": False},
            )

        # Get top 20 songs by total plays
        song_totals = (
            artist_songs.groupby("trackName")["plays"]
            .sum()
            .reset_index()
            .nlargest(_TOP_N, "plays")
        )
        top_song_names = song_totals["trackName"].tolist()

        colours = generate_bar_colours(len(top_song_names))
        top_df = song_totals.iloc[::-1]

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=top_df["plays"],
                y=top_df["trackName"],
                orientation="h",
                marker_color=list(reversed(colours[: len(top_df)])),
                hovertemplate="%{y}<br>%{x:,} plays<extra></extra>",
            )
        )
        fig.update_layout(
            **PLOTLY_LAYOUT,
            xaxis=dict(**AXIS_STYLE, title="Plays"),
            yaxis=dict(showgrid=False, title=None),
            showlegend=False,
            height=max(30 * _TOP_N, 400),
            margin=dict(l=200, r=20, t=10, b=40),
        )
        return dcc.Graph(figure=fig, config={"displayModeBar": False})

    def _build_artist_songs_by_year(self, artist_name: str) -> dcc.Graph:
        """Build stacked bar: top songs as segments by year (Item 21).

        X-axis is year, each segment is a song, stacked to show total.
        Top 8 songs shown individually, rest grouped as "Other".

        :param artist_name: Artist name
        :return: Plotly Graph component
        """
        song_year = self._precomputed["artist_song_year"]
        artist_data = song_year[song_year["artistName"] == artist_name]

        if artist_data.empty:
            return dcc.Graph(
                figure=go.Figure().update_layout(**PLOTLY_LAYOUT, height=200),
                config={"displayModeBar": False},
            )

        # Top 8 songs by total plays
        song_totals = artist_data.groupby("trackName")["plays"].sum().reset_index()
        top_songs = song_totals.nlargest(8, "plays")["trackName"].tolist()
        years = sorted(artist_data["year"].unique())

        fig = go.Figure()

        for i, song in enumerate(top_songs):
            song_data = artist_data[artist_data["trackName"] == song]
            year_map = dict(zip(song_data["year"], song_data["plays"]))
            values = [int(year_map.get(y, 0)) for y in years]

            fig.add_trace(
                go.Bar(
                    x=years,
                    y=values,
                    name=song[:30],
                    marker_color=CHART_COLOURS[i % len(CHART_COLOURS)],
                    hovertemplate=(
                        f"{song[:30]}<br>%{{x}}<br>%{{y:,}} plays<extra></extra>"
                    ),
                )
            )

        # "Other" category
        other_data = artist_data[~artist_data["trackName"].isin(top_songs)]
        if not other_data.empty:
            other_by_year = other_data.groupby("year")["plays"].sum()
            other_values = [int(other_by_year.get(y, 0)) for y in years]
            fig.add_trace(
                go.Bar(
                    x=years,
                    y=other_values,
                    name="Other",
                    marker_color=CARD_BORDER,
                    hovertemplate="Other<br>%{x}<br>%{y:,} plays<extra></extra>",
                )
            )

        fig.update_layout(
            **PLOTLY_LAYOUT,
            barmode="stack",
            xaxis=dict(**AXIS_STYLE, title=None, dtick=1),
            yaxis=dict(**AXIS_STYLE, title="Plays"),
            legend=dict(font=dict(size=10)),
            height=400,
            margin=DEFAULT_MARGIN,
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
            if isinstance(row["artistName"], str)
            and isinstance(row["trackName"], str)
            and f"{row['artistName']}|||{row['trackName']}".split("|||")
            == [row["artistName"], row["trackName"]]
            and row["artistName"].strip()
            and row["trackName"].strip()
        ]
