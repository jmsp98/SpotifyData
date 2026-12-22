"""Search and page through observed library identities for a UTC period."""

from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock
from typing import Any

import pandas as pd
from dash import Input, Output, State, ctx, dcc, html
from dash.exceptions import PreventUpdate

from src.dashboard.theme import TEXT_SECONDARY, WHITE
from src.pipeline.constants import MIN_PLAY_MS
from src.pipeline.period import get_period_bounds, select_period_records

PAGE_SIZE = 20
_KEYS = {
    "artists": ["artistName"],
    "songs": ["artistName", "trackName"],
    "albums": ["artistName", "albumName"],
}


@dataclass(frozen=True)
class LibraryPage:
    """One bounded page of observed identities and its total match count."""

    rows: list[dict[str, Any]]
    total: int
    page: int


def _aggregate(records: pd.DataFrame, kind: str) -> pd.DataFrame:
    """Aggregate included records without dropping short-only identities.

    :param records: Expanded artist records or original song/album records
    :param kind: Entity type, one of artists, songs or albums
    :return: Identity columns with qualifying play counts and summed milliseconds
    """
    keys = _KEYS[kind]
    frame = records[keys + ["msPlayed"]].copy()
    for key in keys:
        frame[key] = frame[key].fillna("").astype(str)
    frame["plays"] = (frame["msPlayed"] >= MIN_PLAY_MS).astype(int)
    return frame.groupby(keys, sort=False, dropna=False, as_index=False).agg(
        plays=("plays", "sum"), msPlayed=("msPlayed", "sum")
    )


def _page(
    frame: pd.DataFrame, kind: str, query: str, order: str, page: int
) -> LibraryPage:
    """Search and order an aggregate before selecting a bounded page.

    :param frame: Aggregated identities with plays and milliseconds
    :param kind: Entity type, one of artists, songs or albums
    :param query: Literal case-insensitive search across identity columns
    :param order: plays, time or name; ties use casefolded then exact names
    :param page: Zero-based page, clamped to available results
    :return: Matching page and total count
    """
    keys = _KEYS[kind]
    if query:
        term = query.casefold().strip()
        mask = pd.Series(False, index=frame.index)
        for key in keys:
            mask |= frame[key].str.casefold().str.contains(term, regex=False, na=False)
        frame = frame.loc[mask]
    # Casefolded names, followed by exact names, make ties stable across pages.
    frame = frame.copy()
    name_keys = (
        ["trackName", "artistName"]
        if kind == "songs"
        else ["albumName", "artistName"] if kind == "albums" else keys
    )
    folded = []
    for key in name_keys:
        column = "_sort_" + key
        frame[column] = frame[key].str.casefold()
        folded.append(column)
    sort_keys = folded + name_keys
    ascending = [True] * len(sort_keys)
    if order in ("plays", "time"):
        sort_keys = ["plays" if order == "plays" else "msPlayed"] + sort_keys
        ascending = [False] + ascending
    frame = frame.sort_values(sort_keys, ascending=ascending, kind="stable")
    total = len(frame)
    page = max(0, min(int(page or 0), max(0, (total - 1) // PAGE_SIZE)))
    rows = frame.iloc[page * PAGE_SIZE : (page + 1) * PAGE_SIZE]
    return LibraryPage(
        rows[keys + ["plays", "msPlayed"]].to_dict("records"), total, page
    )


def _render_row(row: dict[str, Any], kind: str) -> html.Li:
    """Render one identity and its available profile action.

    :param row: Aggregated identity, qualifying plays and milliseconds
    :param kind: Entity type, one of artists, songs or albums
    :return: List item with measures and profile action or explanation
    """
    artist = row["artistName"]
    name = row.get("trackName", row.get("albumName", artist))
    valid = bool(artist.strip()) and (kind == "artists" or bool(name.strip()))
    if kind != "albums":
        valid = valid and row["plays"] > 0
    if kind == "songs":
        # Lookup's shipped song key uses |||; reject identities that cannot round-trip.
        valid = valid and f"{artist}|||{name}".split("|||") == [artist, name]
    if kind == "albums" and valid:
        title = html.Button(
            name,
            id={"type": "library-album-open", "album": name, "artist": artist},
            n_clicks=0,
            type="button",
            className="ranking-lookup-button album-profile-handoff-button",
            **{"aria-label": f"View album profile for {name} by {artist}"},
        )
    elif kind != "albums" and valid:
        title = html.Button(
            name,
            id={
                "type": "library-lookup",
                "kind": "artist" if kind == "artists" else "song",
                "artist": artist,
                "track": name if kind == "songs" else "",
            },
            n_clicks=0,
            type="button",
            className="ranking-lookup-button",
            **{
                "aria-label": (
                    f"View {name} by {artist} in Lookup"
                    if kind == "songs"
                    else f"View {artist} in Lookup"
                )
            },
        )
    else:
        title = html.Strong(name if name.strip() else "Missing name")
    detail = [title]
    if kind != "artists":
        detail.append(
            html.Div(f"Artist: {artist if artist.strip() else 'Missing name'}")
        )
    detail.append(
        html.Div(
            f"{row['plays']:,} qualifying {'play' if row['plays'] == 1 else 'plays'}; {row['msPlayed'] / 60000:,.2f} minutes listening time"
        )
    )
    if not valid:
        detail.append(
            html.Div(
                "Album profile unavailable: an album title and artist are required."
                if kind == "albums"
                else "Lookup profile unavailable for this identity in this period."
            )
        )
    return html.Li(detail, style={"marginBottom": "16px"})


def browse_library(
    records: pd.DataFrame, kind: str, query: str, order: str, page: int
) -> LibraryPage:
    """Browse included records for a single entity type.

    :param records: Included expanded artist records or original song/album records
    :param kind: artists, songs or albums
    :param query: Literal case-insensitive search
    :param order: plays, time or name
    :param page: Zero-based page, clamped to available results
    :return: Bounded page and total count
    """
    return _page(_aggregate(records, kind), kind, query, order, page)


class LibraryTab:
    """Browse every observed identity without changing ranked album eligibility.

    :param data: Immutable pipeline outputs
    """

    def __init__(self, data: dict) -> None:
        self._data = data
        self._cache = OrderedDict()
        self._lock = Lock()

    def _index(
        self,
        kind: str,
        period: str,
        year: int | None,
        start: str | None,
        end: str | None,
    ) -> pd.DataFrame:
        """Return a shared, read-only aggregate for an inclusive UTC period.

        The cache retains at most six entity-type and period combinations.

        :param kind: Entity type, one of artists, songs or albums
        :param period: Shared all, rolling, year or custom selection
        :param year: Year for a year selection
        :param start: Inclusive custom start date
        :param end: Inclusive custom end date
        :return: Cached aggregate, which callers must not mutate
        """
        bounds = get_period_bounds(period, year=year, start_date=start, end_date=end)
        key = (kind, bounds)
        with self._lock:
            if key not in self._cache:
                source = self._data[
                    "expanded_records" if kind == "artists" else "records"
                ]
                records = select_period_records(
                    source,
                    period,
                    year=year,
                    start_date=start,
                    end_date=end,
                    today=bounds[1].date() if period == "rolling" else None,
                )
                self._cache[key] = _aggregate(records, kind)
                if len(self._cache) > 6:
                    self._cache.popitem(last=False)
            self._cache.move_to_end(key)
            return self._cache[key]

    def get_layout(self) -> html.Div:
        """Build accessible controls and an initially empty results region."""
        return html.Div(
            [
                html.P(
                    "Search all observed artists, songs and albums, including those with only short records. Album browsing has no five-track minimum. Album rankings require at least five different track names with qualifying plays in the ranking's period. Yearly rankings in Albums use the year within the shared period; Your Music in Full uses its own year selection. Observed tracks are not necessarily the complete tracklist.",
                    style={"color": TEXT_SECONDARY},
                ),
                html.P(
                    "Library treats missing values and empty strings as the same name when grouping records with the same remaining names, so a result may combine different identities. Whitespace-only names are shown as missing but grouped separately. Album rankings exclude null (missing) or exactly empty album titles and null artist values; a whitespace-only album title can still be ranked, as can an empty artist name. You cannot open profiles for such albums in Library, which requires a non-blank title and artist. The import drops records with missing artist or track values before browsing. Other profiles may also be unavailable.",
                    style={"color": TEXT_SECONDARY},
                ),
                html.P(
                    "Dates use UTC record ends. Plays are records of at least 30 seconds; listening time includes shorter records. Artist totals use the export's album artist and inferred featured or remix credits from titles. Credits may be missed or mistaken, and repeated credits can count the same record more than once. Artist totals therefore need not match song or album totals.",
                    style={"color": TEXT_SECONDARY},
                ),
                html.Fieldset(
                    [
                        html.Legend("Browse"),
                        dcc.RadioItems(
                            id="library-kind",
                            options=[
                                {"label": label, "value": value}
                                for label, value in [
                                    ("Artists", "artists"),
                                    ("Songs", "songs"),
                                    ("Albums", "albums"),
                                ]
                            ],
                            value="artists",
                            inline=True,
                            labelStyle={"marginRight": "16px"},
                        ),
                    ]
                ),
                html.Label("Search library", htmlFor="library-search"),
                dcc.Input(
                    id="library-search",
                    type="search",
                    debounce=True,
                    value="",
                    style={"width": "100%", "maxWidth": "30rem"},
                ),
                html.Fieldset(
                    [
                        html.Legend("Order results"),
                        dcc.RadioItems(
                            id="library-order",
                            options=[
                                {"label": "Most plays", "value": "plays"},
                                {"label": "Most listening time", "value": "time"},
                                {"label": "Name A to Z", "value": "name"},
                            ],
                            value="plays",
                            inline=True,
                            labelStyle={"marginRight": "16px"},
                        ),
                    ]
                ),
                dcc.Store(id="library-page", data=0),
                html.P(id="library-status", role="status"),
                html.Div(id="library-results"),
                html.Div(
                    [
                        html.Button("Previous page", id="library-previous", n_clicks=0),
                        html.Button("Next page", id="library-next", n_clicks=0),
                    ],
                    style={"display": "flex", "gap": "12px", "flexWrap": "wrap"},
                ),
            ],
            style={"color": WHITE, "overflowWrap": "anywhere", "minWidth": 0},
        )

    def register_callbacks(self, app) -> None:
        """Update only the current page; searches never become shared server state."""

        @app.callback(
            Output("library-results", "children"),
            Output("library-status", "children"),
            Output("library-page", "data"),
            Output("library-previous", "disabled"),
            Output("library-next", "disabled"),
            Input("library-kind", "value"),
            Input("library-search", "value"),
            Input("library-order", "value"),
            Input("library-previous", "n_clicks"),
            Input("library-next", "n_clicks"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
            Input("active-tab", "data"),
            State("library-page", "data"),
        )
        def update(
            kind, query, order, previous, next_, period, year, start, end, active, page
        ):
            if active != "library":
                raise PreventUpdate
            if kind not in _KEYS or order not in ("plays", "time", "name"):
                raise PreventUpdate
            triggered = ctx.triggered_id
            page = (
                (page or 0) + (1 if triggered == "library-next" else -1)
                if triggered in ("library-next", "library-previous")
                else 0
            )
            try:
                frame = self._index(kind, period, year, start, end)
            except ValueError:
                return [], "Choose a valid date range.", 0, True, True
            except KeyError:
                return (
                    [],
                    "Dates are unavailable for this listening history.",
                    0,
                    True,
                    True,
                )
            result = _page(frame, kind, query or "", order, page)
            bounds = get_period_bounds(
                period, year=year, start_date=start, end_date=end
            )
            period_label = (
                "All imported history (UTC)"
                if bounds is None
                else f"UTC {bounds[0].date()} to {bounds[1].date()}"
            )
            if not result.total:
                return [], f"{period_label}: No matching observed items.", 0, True, True
            rows = [_render_row(row, kind) for row in result.rows]
            first = result.page * PAGE_SIZE + 1
            last = first + len(rows) - 1
            status = f"{period_label}: Showing {first:,}-{last:,} of {result.total:,} observed {kind}."
            return (
                html.Ul(rows, style={"paddingLeft": "24px"}),
                status,
                result.page,
                result.page == 0,
                last >= result.total,
            )
