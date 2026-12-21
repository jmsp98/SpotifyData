"""Album rankings for the shared period and its constituent years."""

import json
from typing import Callable
from uuid import uuid4

import pandas as pd
from dash import ALL, Input, Output, State, ctx, dcc, html
from dash.exceptions import PreventUpdate

from src.dashboard.components import (
    create_ranked_table,
    create_section_header,
    format_number,
    rank_top_albums,
)
from src.dashboard.theme import CARD_BG, TEXT_SECONDARY, WHITE
from src.dashboard.tabs.album_profile import render_album_profile
from src.dashboard.year_controls import (
    _ACTIVE_BUTTON_STYLE,
    _BUTTON_STYLE,
    create_year_buttons,
)
from src.pipeline.period import select_period

_TOP_N = 10
_MIN_ALBUM_TRACKS = 5
_ALBUM_KEY = ["albumName", "artistName"]


class AlbumsTab:
    """Observed album profiles and rankings with at least five distinct tracks.

    :param data: Pipeline output dictionary
    :param period_provider: Optional shared period data provider
    """

    def __init__(
        self, data: dict, *, period_provider: Callable[..., dict] | None = None
    ) -> None:
        self._data = data
        self._period_provider = period_provider
        self._albums_df = data.get("plays_per_album", pd.DataFrame())
        self._albums_year = data.get("plays_per_album_year", pd.DataFrame())
        self._valid_plays = data["valid_plays"]
        self._records = data["records"]
        keys = self._records.reindex(columns=_ALBUM_KEY).drop_duplicates()
        self._album_options = {
            json.dumps([album, artist]): {
                "label": f"{album} - {artist}",
                "value": json.dumps([album, artist]),
            }
            for album, artist in keys.itertuples(index=False, name=None)
            if isinstance(album, str)
            and album.strip()
            and isinstance(artist, str)
            and artist.strip()
        }
        self._years = (
            [int(year) for year in sorted(self._albums_year["year"].dropna().unique())]
            if not self._albums_year.empty
            else []
        )

    def album_option(self, album: object, artist: object) -> dict | None:
        """Resolve an exact observed album identity for browser navigation.

        :param album: Exact album title
        :param artist: Exact album artist
        :return: Search option or None if the pair is not observed
        """
        if not isinstance(album, str) or not isinstance(artist, str):
            return None
        return self._album_options.get(json.dumps([album, artist]))

    def get_layout(
        self, option: dict | None = None, focus: dict | None = None
    ) -> html.Div:
        """Build the stable Albums tab container.

        :param option: Optional validated album search option
        :param focus: Optional browser-local focus request
        :return: Div containing the album results
        """
        return html.Div(
            [
                html.Label(
                    "Search observed albums",
                    htmlFor="album-search",
                    id="album-search-label",
                ),
                html.P(
                    "Search included records with an album title and artist. "
                    "Album rankings below require five observed tracks with qualifying plays. "
                    "Opening a yearly ranking shows the profile for the shared period above.",
                    style={"color": TEXT_SECONDARY},
                ),
                dcc.Dropdown(
                    id="album-search",
                    options=sorted(
                        self._album_options.values(),
                        key=lambda option: option["label"].casefold(),
                    ),
                    placeholder="Search by album or artist...",
                    labels={"search": "Search observed albums"},
                    searchable=True,
                    value=option["value"] if option else None,
                    style={"backgroundColor": CARD_BG},
                ),
                dcc.Store(id="album-profile-focus-request", data=focus),
                dcc.Store(id="album-profile-focus-complete"),
                dcc.Store(id="album-search-label-ready"),
                html.Div(id="album-profile-context", role="status"),
                dcc.Store(id="albums-render-request", data=uuid4().hex),
                dcc.Store(id="album-profile-data"),
                html.Div("Loading album profile...", id="album-profile"),
                dcc.Store(id="albums-results-data"),
                html.Div("Loading album rankings...", id="albums-results"),
            ]
        )

    def _build_results(self, period: str = "all") -> list | html.Div:
        """Build tables and initially hidden year controls for this period.

        :param period: Selection type, used to label the overall ranking
        :return: Album tables or an empty-state message
        """
        if (
            self._albums_df.empty
            or not (self._albums_df["unique_tracks"] >= _MIN_ALBUM_TRACKS).any()
        ):
            return html.Div(
                (
                    "No album data available."
                    if period == "all"
                    else "No qualifying albums in this period."
                ),
                style={"color": TEXT_SECONDARY},
            )

        panels = [
            html.Div(
                self._build_table(year),
                id={"type": "albums-year-panel", "index": year},
                style={"display": "none"},
            )
            for year in self._years
        ]
        return [
            html.H2(
                "Albums",
                style={"color": WHITE, "marginBottom": "20px", "fontWeight": "700"},
            ),
            create_section_header(
                "All-Time Top 10 Albums"
                if period == "all"
                else "Top 10 Albums in Selected Period"
            ),
            self._build_table(),
            create_section_header("Top 10 Albums by Year"),
            create_year_buttons(self._years, "albums"),
            html.Div(panels, id="albums-year-container"),
        ]

    def register_callbacks(self, app) -> None:
        """Register period refresh and exclusive dynamic year controls.

        :param app: Dash app instance
        """

        # Dash does not expose aria-labelledby, and its filtered search can leave
        # focus on the input when arrow keys are pressed; scope both fixes here.
        app.clientside_callback(
            """
            function(value) {
                return new Promise(resolve => requestAnimationFrame(() => {
                    if (!window.albumSearchKeyboardInstalled) {
                        window.albumSearchKeyboardInstalled = true;
                        document.addEventListener('keydown', event => {
                            if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.isComposing) return;
                            const control = document.getElementById('album-search');
                            const popup = control && document.getElementById(control.getAttribute('aria-controls'));
                            if (!popup || control.getAttribute('aria-expanded') !== 'true' || !popup.contains(event.target)) return;
                            const radios = Array.from(popup.querySelectorAll('[role="option"] input[type="radio"]:not(:disabled)'));
                            const index = radios.indexOf(event.target);
                            if ((event.key === 'ArrowDown' || event.key === 'ArrowUp') && (index !== -1 || event.target.matches('input[type="search"]'))) {
                                if (!radios.length) return;
                                const next = index === -1 ? (event.key === 'ArrowDown' ? 0 : radios.length - 1) :
                                    (index + (event.key === 'ArrowDown' ? 1 : -1) + radios.length) % radios.length;
                                event.preventDefault();
                                event.stopPropagation();
                                radios[next].focus();
                            } else if (index !== -1 && (event.key === 'Enter' || event.key === ' ')) {
                                event.preventDefault();
                                event.stopPropagation();
                                radios[index].click();
                            }
                        }, true);
                    }
                    const control = document.getElementById('album-search');
                    if (control) {
                        const ids = (control.getAttribute('aria-labelledby') || '').split(/\\s+/).filter(Boolean);
                        if (!ids.includes('album-search-label')) ids.unshift('album-search-label');
                        control.setAttribute('aria-labelledby', ids.join(' '));
                    }
                    resolve(window.dash_clientside.no_update);
                }));
            }
            """,
            Output("album-search-label-ready", "data"),
            Input("album-search", "value"),
        )

        @app.callback(
            Output("album-search", "value"),
            Output("album-profile-focus-request", "data"),
            Input(
                {
                    "type": "album-profile-open",
                    "album": ALL,
                    "artist": ALL,
                    "year": ALL,
                },
                "n_clicks",
            ),
            State(
                {
                    "type": "album-profile-open",
                    "album": ALL,
                    "artist": ALL,
                    "year": ALL,
                },
                "id",
            ),
            prevent_initial_call=True,
        )
        def open_album(clicks: list[int], ids: list[dict]) -> tuple[str, dict]:
            identity = ctx.triggered_id
            if not isinstance(identity, dict) or not any(
                item == identity and count
                for item, count in zip(ids or [], clicks or [])
            ):
                raise PreventUpdate
            value = json.dumps([identity["album"], identity["artist"]])
            if value not in self._album_options:
                raise PreventUpdate
            return value, {
                "value": value,
                "event": uuid4().hex,
                "year": identity["year"],
            }

        @app.callback(
            Output("album-profile-context", "children"),
            Input("album-profile-focus-request", "data"),
            Input("album-search", "value"),
        )
        def explain_ranking_scope(request, value):
            if not isinstance(request, dict) or request.get("value") != value:
                return ""
            year = request.get("year")
            if isinstance(year, int) and not isinstance(year, bool):
                return (
                    f"Opened from the {year} ranking. The profile uses the current "
                    "shared period, so its totals may differ from that year row."
                )
            return ""

        app.clientside_callback(
            """
            function(request, children, style, completed) {
                if (!request || request.event === completed) return window.dash_clientside.no_update;
                const heading = document.getElementById('album-profile-heading');
                if (!style || style.display !== 'block' || !heading || heading.dataset.albumKey !== request.value || heading.offsetParent === null)
                    return window.dash_clientside.no_update;
                const active = document.activeElement;
                if (active === document.body || (active && (active.classList.contains('ranking-lookup-button') || active.classList.contains('album-profile-handoff-button')))) {
                    heading.focus();
                    heading.scrollIntoView({block: 'nearest'});
                }
                return request.event;
            }
            """,
            Output("album-profile-focus-complete", "data"),
            Input("album-profile-focus-request", "data"),
            Input("album-profile", "children"),
            Input("tab-panel-albums", "style"),
            State("album-profile-focus-complete", "data"),
            prevent_initial_call=True,
        )

        @app.callback(
            Output("album-profile-data", "data"),
            Input("album-search", "value"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
            Input("albums-render-request", "data"),
        )
        def update_profile(value, period, year, start_date, end_date, request):
            if not isinstance(value, str) or value not in self._album_options:
                result = html.P("Select an observed album to view its profile.")
            else:
                try:
                    selector = self._period_provider or (
                        lambda p, **kw: select_period(self._data, p, **kw)
                    )
                    data = selector(
                        period, year=year, start_date=start_date, end_date=end_date
                    )
                except ValueError:
                    result = html.P("Choose a valid date range.")
                except KeyError:
                    result = html.P("Dates are unavailable for this listening history.")
                else:
                    result = render_album_profile(data, value)
            return {
                "selection": [value, period, year, start_date, end_date, request],
                "children": result,
            }

        app.clientside_callback(
            """
            function(result, value, period, year, start, end, request) {
                const current = [value, period, year, start, end, request];
                if (!result || JSON.stringify(result.selection) !== JSON.stringify(current)) {
                    const triggered = window.dash_clientside.callback_context.triggered || [];
                    if (result && triggered.length && triggered.every(item => item.prop_id === 'album-profile-data.data'))
                        return window.dash_clientside.no_update;
                    return 'Loading album profile...';
                }
                return result.children;
            }
            """,
            Output("album-profile", "children"),
            Input("album-profile-data", "data"),
            Input("album-search", "value"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
            Input("albums-render-request", "data"),
        )

        @app.callback(
            Output("albums-results-data", "data"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
            Input("albums-render-request", "data"),
        )
        def update_albums(
            period: str,
            year: int | None,
            start_date: str | None,
            end_date: str | None,
            request: str,
        ) -> dict:
            try:
                if self._period_provider is None:
                    data = select_period(
                        self._data,
                        period,
                        year=year,
                        start_date=start_date,
                        end_date=end_date,
                    )
                else:
                    data = self._period_provider(
                        period, year=year, start_date=start_date, end_date=end_date
                    )
            except ValueError:
                result = html.Div(
                    "Choose a valid date range.", style={"color": TEXT_SECONDARY}
                )
            except KeyError:
                result = html.Div(
                    "Dates are unavailable for this listening history.",
                    style={"color": TEXT_SECONDARY},
                )
            else:
                tab = self if period == "all" else AlbumsTab(data)
                result = tab._build_results(period)
            return {
                "selection": [period, year, start_date, end_date, request],
                "children": result,
            }

        app.clientside_callback(
            """
            function(result, period, year, start, end, request) {
                const current = [period, year, start, end, request];
                if (!result || JSON.stringify(result.selection) !== JSON.stringify(current)) {
                    const triggered = window.dash_clientside.callback_context.triggered || [];
                    if (result && triggered.length && triggered.every(item => item.prop_id === 'albums-results-data.data'))
                        return window.dash_clientside.no_update;
                    return 'Loading album rankings...';
                }
                return result.children;
            }
            """,
            Output("albums-results", "children"),
            Input("albums-results-data", "data"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
            Input("albums-render-request", "data"),
        )

        @app.callback(
            Output({"type": "albums-year-panel", "index": ALL}, "style"),
            Output({"type": "albums-year-btn", "index": ALL}, "style"),
            Input({"type": "albums-year-btn", "index": ALL}, "n_clicks"),
            State({"type": "albums-year-panel", "index": ALL}, "id"),
            State({"type": "albums-year-btn", "index": ALL}, "id"),
            prevent_initial_call=True,
        )
        def select_year(
            clicks: list[int], panels: list[dict], buttons: list[dict]
        ) -> tuple[list[dict], list[dict]]:
            selected = ctx.triggered_id
            if not isinstance(selected, dict) or not any(clicks or []):
                raise PreventUpdate
            year = selected["index"]
            return (
                [
                    {"display": "block" if panel["index"] == year else "none"}
                    for panel in panels
                ],
                [
                    _ACTIVE_BUTTON_STYLE if button["index"] == year else _BUTTON_STYLE
                    for button in buttons
                ],
            )

    def _build_table(self, year: int | None = None) -> html.Div:
        """Build a period or year table using matching album and artist pairs.

        :param year: Year within the selected period, or None for the full period
        :return: Styled table or empty-state message
        """
        top = rank_top_albums(
            self._albums_year,
            self._albums_df,
            self._valid_plays,
            n=_TOP_N,
            year=year,
            min_tracks=_MIN_ALBUM_TRACKS,
        )
        if top.empty:
            return html.Div(
                "No qualifying albums this year.", style={"color": TEXT_SECONDARY}
            )

        plays = self._valid_plays
        records = self._records
        if year is not None:
            plays = plays[plays["year"] == year]
            records = records[records["year"] == year]

        tracks = plays.groupby(_ALBUM_KEY)["trackName"].nunique()
        times = records.groupby(_ALBUM_KEY)["msPlayed"].sum()
        songs = (
            plays.groupby(_ALBUM_KEY + ["trackName"])
            .size()
            .reset_index(name="plays")
            .sort_values("plays", ascending=False)
            .drop_duplicates(_ALBUM_KEY)
            .set_index(_ALBUM_KEY)["trackName"]
        )
        if year is None:
            best = (
                self._albums_year.sort_values("plays", ascending=False)
                .drop_duplicates(_ALBUM_KEY)
                .set_index(_ALBUM_KEY)["year"]
                if not self._albums_year.empty
                else pd.Series(dtype="float64")
            )
        else:
            days = plays.assign(date=pd.to_datetime(plays["date"]))
            best = (
                days.groupby(_ALBUM_KEY + ["date"])
                .size()
                .reset_index(name="plays")
                .sort_values("plays", ascending=False)
                .drop_duplicates(_ALBUM_KEY)
                .set_index(_ALBUM_KEY)["date"]
            )

        rows = []
        for rank, (_, row) in enumerate(top.iterrows(), 1):
            key = (row["albumName"], row["artistName"])
            available = json.dumps(list(key)) in self._album_options
            best_value = best.get(key)
            if pd.isna(best_value):
                best_label = "—"
            elif year is None:
                best_label = str(int(best_value))
            else:
                best_label = best_value.strftime("%B %d")
            rows.append(
                [
                    str(rank),
                    html.Button(
                        key[0],
                        id={
                            "type": "album-profile-open",
                            "album": key[0],
                            "artist": key[1],
                            "year": year if year is not None else "period",
                        },
                        n_clicks=0,
                        type="button",
                        className="ranking-lookup-button",
                        disabled=not available,
                        **{
                            "aria-label": (
                                f"View album profile for {key[0]} by {key[1]}, from {year} ranking, using the current shared period"
                                if year is not None
                                else f"View album profile for {key[0]} by {key[1]}"
                            )
                        },
                    ),
                    key[1],
                    format_number(int(row["play_count" if year is None else "plays"])),
                    f"{times.get(key, 0) / 3_600_000:.1f}h",
                    str(int(tracks.get(key, 0))),
                    str(songs.get(key, "—")),
                    best_label,
                ]
            )

        return create_ranked_table(
            headers=[
                "#",
                "Album",
                "Artist",
                "Plays",
                "Hours",
                "Tracks",
                "Most Played Song",
                "Most Played Year" if year is None else "Most Played Day",
            ],
            rows_data=rows,
        )
