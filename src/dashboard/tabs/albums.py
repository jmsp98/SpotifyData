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
from src.dashboard.year_controls import (
    _ACTIVE_BUTTON_STYLE,
    _BUTTON_STYLE,
    create_year_buttons,
)
from src.pipeline.period import select_period
from src.pipeline.constants import MIN_PLAY_MS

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

    def get_layout(self) -> html.Div:
        """Build the stable Albums tab container.

        :return: Div containing the album results
        """
        return html.Div(
            [
                html.Label("Search observed albums", htmlFor="album-search"),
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
                    searchable=True,
                    style={"backgroundColor": CARD_BG},
                ),
                dcc.Store(id="album-profile-focus-request"),
                dcc.Store(id="album-profile-focus-complete"),
                html.Div(id="album-profile"),
                html.Div(self._build_results(), id="albums-results"),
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
            return value, {"value": value, "event": uuid4().hex}

        app.clientside_callback(
            """
            function(request, children, completed) {
                if (!request || request.event === completed) return window.dash_clientside.no_update;
                const heading = document.getElementById('album-profile-heading');
                if (!heading || heading.dataset.albumKey !== request.value || heading.offsetParent === null)
                    return window.dash_clientside.no_update;
                const active = document.activeElement;
                if (active === document.body || (active && active.classList.contains('ranking-lookup-button'))) {
                    heading.focus();
                    heading.scrollIntoView({block: 'nearest'});
                }
                return request.event;
            }
            """,
            Output("album-profile-focus-complete", "data"),
            Input("album-profile-focus-request", "data"),
            Input("album-profile", "children"),
            State("album-profile-focus-complete", "data"),
            prevent_initial_call=True,
        )

        @app.callback(
            Output("album-profile", "children"),
            Input("album-search", "value"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
        )
        def update_profile(value, period, year, start_date, end_date):
            if not isinstance(value, str) or value not in self._album_options:
                return html.P("Select an observed album to view its profile.")
            try:
                selector = self._period_provider or (
                    lambda p, **kw: select_period(self._data, p, **kw)
                )
                data = selector(
                    period, year=year, start_date=start_date, end_date=end_date
                )
            except ValueError:
                return html.P("Choose a valid date range.")
            except KeyError:
                return html.P("Dates are unavailable for this listening history.")
            album, artist = json.loads(value)
            records = data["records"]
            records = records[
                (records["albumName"] == album) & (records["artistName"] == artist)
            ]
            heading = html.H3(
                f"{album} - {artist}",
                id="album-profile-heading",
                tabIndex=-1,
                **{"data-album-key": value},
            )
            note = html.P(
                "Only tracks observed in included imported records are shown; this is not a complete tracklist. "
                "A play is an included record of at least 30 seconds; listening time includes skips. "
                "Records with unknown duration, invalid timestamps or over one hour are excluded. "
                "Dates are UTC record-end dates; imported history may be incomplete.",
                style={"color": TEXT_SECONDARY},
            )
            if records.empty:
                return html.Div(
                    [
                        heading,
                        note,
                        html.P(
                            "No included records for this album in the selected period."
                        ),
                    ]
                )
            plays = records[records["msPlayed"] >= MIN_PLAY_MS]
            totals = html.P(
                f"{len(plays):,} plays | {records['msPlayed'].sum() / 1000:g} seconds listening time"
            )
            tracks = records.assign(
                trackName=records["trackName"].fillna("Unnamed track")
            )
            grouped = (
                tracks.groupby("trackName", dropna=False)
                .agg(
                    seconds=("msPlayed", lambda values: values.sum() / 1000),
                    plays=(
                        "msPlayed",
                        lambda values: int((values >= MIN_PLAY_MS).sum()),
                    ),
                )
                .sort_values(["plays", "seconds"], ascending=False)
            )
            track_rows = [
                [str(i), str(name), str(int(row.plays)), f"{row.seconds:g}"]
                for i, (name, row) in enumerate(grouped.iterrows(), 1)
            ]
            dated = records.assign(
                month=pd.to_datetime(
                    records["timestamp"], utc=True, errors="coerce"
                ).dt.strftime("%Y-%m")
            )
            history = dated.groupby("month").agg(
                seconds=("msPlayed", lambda values: values.sum() / 1000),
                plays=("msPlayed", lambda values: int((values >= MIN_PLAY_MS).sum())),
            )
            history_rows = [
                [
                    str(i),
                    pd.Timestamp(f"{month}-01").strftime("%B %Y"),
                    str(int(row.plays)),
                    f"{row.seconds:g}",
                ]
                for i, (month, row) in enumerate(history.iterrows(), 1)
            ]
            return html.Div(
                [
                    heading,
                    note,
                    totals,
                    create_section_header("Observed tracks in selected period"),
                    create_ranked_table(
                        ["#", "Observed track", "Plays", "Listening time (seconds)"],
                        track_rows,
                    ),
                    create_section_header("Listening history by UTC month"),
                    (
                        create_ranked_table(
                            ["#", "UTC month", "Plays", "Listening time (seconds)"],
                            history_rows,
                        )
                        if history_rows
                        else html.P("No dated history available.")
                    ),
                ]
            )

        @app.callback(
            Output("albums-results", "children"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
        )
        def update_albums(
            period: str, year: int | None, start_date: str | None, end_date: str | None
        ) -> list | html.Div:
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
                return html.Div(
                    "Choose a valid date range.", style={"color": TEXT_SECONDARY}
                )
            except KeyError:
                return html.Div(
                    "Dates are unavailable for this listening history.",
                    style={"color": TEXT_SECONDARY},
                )
            tab = self if period == "all" else AlbumsTab(data)
            return tab._build_results(period)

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
                            "aria-label": f"View album profile for {key[0]} by {key[1]}"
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
