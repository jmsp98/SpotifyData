"""Rediscover tab — songs played often in the past but not heard recently.

A song qualifies when it has at least ``min_plays`` qualifying plays (a play
of 30 seconds or more) and its last heard time (any play, including short
ones) is on or before the cutoff. The cutoff is the reference date minus a
number of calendar years. The reference date is the latest dated record in
the included listening data, not today's date, so the tab stays meaningful
when the export is old.

Song detail shows listening history per calendar year, the total number of
qualifying plays, and the last observed play. A Spotify link is shown only
when the song has exactly one valid ``spotify:track:<id>`` URI. The link is
built from that validated ID using the fixed open.spotify.com/track/ prefix.
"""

import json
import re
from uuid import uuid4

import pandas as pd
from dash import ALL, Input, Output, State, dcc, html, ctx
from dash.exceptions import PreventUpdate

from src.dashboard.theme import ACCENT, CARD_BG, CARD_BORDER, TEXT_SECONDARY, WHITE
from src.dashboard.tabs.lookup import LookupTab
from src.pipeline.constants import MIN_PLAY_MS

DEFAULT_MIN_PLAYS = 25
DEFAULT_YEARS = 2
MAX_YEARS = 50

# Validates a Spotify track URI and captures its 22-character base62 ID.
# \A and \Z anchor the whole string, so trailing newlines cannot slip through.
_SPOTIFY_URI_PATTERN = r"\Aspotify:track:([A-Za-z0-9]{22})\Z"
_SPOTIFY_TRACK_PREFIX = "https://open.spotify.com/track/"

_CARD_STYLE = {
    "backgroundColor": CARD_BG,
    "border": f"1px solid {CARD_BORDER}",
    "borderRadius": "8px",
    "padding": "16px 20px",
}
_LABEL_STYLE = {"color": TEXT_SECONDARY, "fontSize": "12px"}
_INPUT_STYLE = {
    "backgroundColor": CARD_BG,
    "color": WHITE,
    "border": f"1px solid {CARD_BORDER}",
    "borderRadius": "4px",
    "padding": "6px 8px",
    "width": "120px",
}


# ── Pure data helpers ────────────────────────────────────────────────────────


def _clean_text(series: pd.Series) -> pd.Series:
    """Keep exact strings, treating non-strings and blanks as missing.

    :param series: Raw text column
    :return: String-typed series with ``pd.NA`` for missing or blank entries
    """
    valid = series.map(lambda value: isinstance(value, str) and bool(value.strip()))
    return series.where(valid, pd.NA).astype("string")


def _visible_identity(artist: str, track: str) -> str:
    """Show whitespace explicitly in names that otherwise look identical.

    :param artist: Exact artist name
    :param track: Exact track name
    :return: Escaped names with spaces represented by Unicode code points
    """

    def visible(value: str) -> str:
        return json.dumps(value, ensure_ascii=True).replace(" ", "\\u0020")

    return f"Exact names (spaces shown as \\u0020): artist={visible(artist)}; song={visible(track)}"


def _prepare_records(records: pd.DataFrame) -> pd.DataFrame:
    """Derive the columns the tab needs, all vectorised.

    :param records: ``data['records']`` from the pipeline
    :return: Frame with artist, track, timestamp (UTC), qualifying and spotify_id
    """
    if "spotifyTrackURI" in records.columns:
        uri = records["spotifyTrackURI"].astype("string").str.strip()
    else:
        uri = pd.Series(pd.NA, index=records.index, dtype="string")
    milliseconds = pd.to_numeric(records["msPlayed"], errors="coerce")
    return pd.DataFrame(
        {
            "artist": _clean_text(records["artistName"]),
            "track": _clean_text(records["trackName"]),
            "timestamp": pd.to_datetime(
                records["timestamp"], utc=True, errors="coerce"
            ),
            "qualifying": milliseconds >= MIN_PLAY_MS,
            "spotify_id": uri.str.extract(_SPOTIFY_URI_PATTERN, expand=False),
        },
        index=records.index,
    )


def _reference_timestamp(prepared: pd.DataFrame) -> pd.Timestamp | None:
    """Latest dated record across all included records, in UTC.

    :param prepared: Output of ``_prepare_records``
    :return: Reference timestamp, or None when no record has a timestamp
    """
    dated = prepared["timestamp"].dropna()
    if dated.empty:
        return None
    return dated.max()


def _build_song_table(prepared: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """Aggregate per artist and track, keeping only fully identified records.

    :param prepared: Output of ``_prepare_records``
    :return: Tuple of (song table sorted by plays then last heard, yearly
        qualifying play counts indexed by (artist, track, year))
    """
    keys = ["artist", "track"]
    usable = prepared.dropna(subset=["artist", "track", "timestamp"])
    songs = (
        usable.groupby(keys)
        .agg(
            plays=("qualifying", "sum"),
            last_heard=("timestamp", "max"),
            spotify_track_count=("spotify_id", "nunique"),
            spotify_id=("spotify_id", "first"),
        )
        .reset_index()
    )
    songs["plays"] = songs["plays"].astype(int)
    songs = songs.sort_values(
        ["plays", "last_heard"], ascending=[False, True], kind="mergesort"
    ).reset_index(drop=True)

    qualifying = usable[usable["qualifying"].astype(bool)]
    yearly = (
        qualifying.assign(year=qualifying["timestamp"].dt.year)
        .groupby(["artist", "track", "year"])
        .size()
        .sort_index()
    )
    return songs, yearly


def _cutoff(reference: pd.Timestamp, years: int) -> pd.Timestamp:
    """Calendar-aware cutoff ``years`` before the reference.

    :param reference: Reference timestamp (UTC)
    :param years: Number of calendar years
    :return: Cutoff timestamp (UTC)
    """
    return reference - pd.DateOffset(years=years)


def _select_candidates(
    songs: pd.DataFrame, min_plays: int, cutoff: pd.Timestamp | None
) -> pd.DataFrame:
    """Filter the song table by the two rules.

    :param songs: Song table from ``_build_song_table``
    :param min_plays: Minimum qualifying plays
    :param cutoff: Last heard must be on or before this; None means no songs
    :return: Matching rows, keeping their original positions as the index
    """
    if cutoff is None:
        return songs.iloc[0:0]
    mask = (songs["plays"] >= min_plays) & (songs["last_heard"] <= cutoff)
    return songs[mask]


def _parse_int(value, default: int, maximum: int) -> int:
    """Parse a control value, falling back to the default when invalid.

    :param value: Raw control value
    :param default: Value used when input is missing or out of range
    :param maximum: Largest accepted value
    :return: Validated integer
    """
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if 1 <= parsed <= maximum:
        return parsed
    return default


def _format_utc(timestamp: pd.Timestamp, with_time: bool = True) -> str:
    """Format a UTC timestamp with full month names.

    :param timestamp: Timezone-aware timestamp
    :param with_time: Whether to include the time of day
    :return: Human-readable UTC date
    """
    pattern = "%d %B %Y at %H:%M UTC" if with_time else "%d %B %Y"
    return timestamp.strftime(pattern)


class RediscoverTab:
    """Songs with many past plays that have not been heard for a while.

    Song table and yearly counts are precomputed once; controls only filter
    the precomputed table, so callbacks stay fast.

    :param data: Dictionary of pipeline outputs, including ``records``
    :param lookup: Lookup tab used to validate profile identities
    """

    def __init__(self, data: dict, lookup: LookupTab) -> None:
        prepared = _prepare_records(data["records"])
        self._reference = _reference_timestamp(prepared)
        self._songs, self._yearly = _build_song_table(prepared)
        self._lookup = lookup
        display_pairs = {}
        for artist, track in self._songs[["artist", "track"]].itertuples(index=False):
            display = tuple(
                re.sub(r"\s+", " ", name).strip() for name in (artist, track)
            )
            display_pairs.setdefault(display, []).append((artist, track))
        self._ambiguous_display = {
            pair for pairs in display_pairs.values() if len(pairs) > 1 for pair in pairs
        }

    # ── Layout ───────────────────────────────────────────────────────────

    def get_layout(self) -> html.Div:
        """Build the Rediscover tab layout with default controls applied.

        :return: Div containing controls, explanation, song list and detail
        """
        rules, songs = self._build_list(DEFAULT_MIN_PLAYS, DEFAULT_YEARS)
        return html.Div(
            [
                html.Div(
                    [
                        html.Div(
                            [
                                html.Label(
                                    "Minimum qualifying plays",
                                    htmlFor="rediscover-min-plays",
                                    style=_LABEL_STYLE,
                                ),
                                dcc.Input(
                                    id="rediscover-min-plays",
                                    type="number",
                                    min=1,
                                    step=1,
                                    value=DEFAULT_MIN_PLAYS,
                                    style=_INPUT_STYLE,
                                ),
                            ],
                            style={"marginRight": "24px"},
                        ),
                        html.Div(
                            [
                                html.Label(
                                    "Years since last heard",
                                    htmlFor="rediscover-years",
                                    style=_LABEL_STYLE,
                                ),
                                dcc.Input(
                                    id="rediscover-years",
                                    type="number",
                                    min=1,
                                    max=MAX_YEARS,
                                    step=1,
                                    value=DEFAULT_YEARS,
                                    style=_INPUT_STYLE,
                                ),
                            ]
                        ),
                    ],
                    style={
                        "display": "flex",
                        "flexWrap": "wrap",
                        "marginBottom": "16px",
                    },
                ),
                html.Div(
                    id="rediscover-rules",
                    children=rules,
                    style={
                        "color": TEXT_SECONDARY,
                        "fontSize": "13px",
                        "marginBottom": "16px",
                    },
                ),
                html.Div(
                    [
                        html.Div(
                            id="rediscover-song-list",
                            children=songs,
                            style={**_CARD_STYLE, "flex": "1 1 320px", "minWidth": "0"},
                        ),
                        html.Div(
                            id="rediscover-detail",
                            children=self._build_detail(None),
                            style={**_CARD_STYLE, "flex": "1 1 360px", "minWidth": "0"},
                        ),
                    ],
                    style={"display": "flex", "flexWrap": "wrap", "gap": "16px"},
                ),
                dcc.Store(id="rediscover-selected", storage_type="memory"),
            ]
        )

    # ── Callbacks ────────────────────────────────────────────────────────

    def register_callbacks(self, app) -> None:
        """Register Rediscover tab callbacks.

        :param app: Dash app instance
        """

        @app.callback(
            Output("rediscover-rules", "children"),
            Output("rediscover-song-list", "children"),
            Input("rediscover-min-plays", "value"),
            Input("rediscover-years", "value"),
        )
        def update_list(min_plays, years):
            min_value = _parse_int(min_plays, DEFAULT_MIN_PLAYS, 10**9)
            year_value = _parse_int(years, DEFAULT_YEARS, MAX_YEARS)
            return self._build_list(min_value, year_value)

        @app.callback(
            Output("rediscover-selected", "data"),
            Input({"type": "rediscover-song", "index": ALL}, "n_clicks"),
            State("rediscover-selected", "data"),
            prevent_initial_call=True,
        )
        def select_song(n_clicks, selected):
            if not any(clicks for clicks in n_clicks if clicks):
                raise PreventUpdate
            triggered = ctx.triggered_id
            if not isinstance(triggered, dict):
                raise PreventUpdate
            # Rebuilding unchanged detail can reset an in-flight profile click.
            if type(selected) is int and triggered["index"] == selected:
                raise PreventUpdate
            return triggered["index"]

        @app.callback(
            Output("rediscover-detail", "children"),
            Input("rediscover-selected", "data"),
            Input("rediscover-min-plays", "value"),
            Input("rediscover-years", "value"),
        )
        def update_detail(position, min_plays, years):
            minimum = _parse_int(min_plays, DEFAULT_MIN_PLAYS, 10**9)
            years = _parse_int(years, DEFAULT_YEARS, MAX_YEARS)
            cutoff = (
                _cutoff(self._reference, years) if self._reference is not None else None
            )
            if (
                type(position) is not int
                or position
                not in _select_candidates(self._songs, minimum, cutoff).index
            ):
                position = None
            return self._build_detail(position)

        @app.callback(
            Output("rediscover-lookup", "data"),
            Input("rediscover-open-lookup", "n_clicks"),
            State("rediscover-selected", "data"),
            State("rediscover-min-plays", "value"),
            State("rediscover-years", "value"),
            prevent_initial_call=True,
        )
        def open_lookup(clicks, position, min_plays, years):
            if not clicks or type(position) is not int:
                raise PreventUpdate
            minimum = _parse_int(min_plays, DEFAULT_MIN_PLAYS, 10**9)
            years = _parse_int(years, DEFAULT_YEARS, MAX_YEARS)
            cutoff = (
                _cutoff(self._reference, years) if self._reference is not None else None
            )
            if position not in _select_candidates(self._songs, minimum, cutoff).index:
                raise PreventUpdate
            row = self._songs.loc[position]
            if self._lookup.song_option(row["artist"], row["track"]) is None:
                raise PreventUpdate
            # A handoff is an event, even when the song has not changed.
            return {
                "artist": row["artist"],
                "track": row["track"],
                "event": uuid4().hex,
            }

    # ── Builders ─────────────────────────────────────────────────────────

    def _build_list(self, min_plays: int, years: int) -> tuple[object, list]:
        """Build the explanation and the clickable song list for given controls.

        :param min_plays: Minimum qualifying plays
        :param years: Calendar years before the reference
        :return: Tuple of (explanation children, song list children)
        """
        if self._reference is None:
            rules = (
                "No dated listening records are available, so no reference date is set."
            )
            empty = html.Div("No songs to show.", style={"color": TEXT_SECONDARY})
            return rules, [empty]

        cutoff = _cutoff(self._reference, years)
        rules = html.Div(
            [
                html.Div(
                    f"Reference: {_format_utc(self._reference)}, the latest included "
                    "listening activity. This is not today's date."
                ),
                html.Div(
                    f"Songs appear when they have at least {min_plays} qualifying plays "
                    "(30 seconds or more) and were last heard on or before "
                    f"{_format_utc(cutoff)}, {years} calendar "
                    f"{'year' if years == 1 else 'years'} before the reference. "
                    "Last heard counts included records, including those under 30 seconds. "
                    "Your imported history may not include your latest listening."
                ),
            ]
        )

        candidates = _select_candidates(self._songs, min_plays, cutoff)
        if candidates.empty:
            return rules, [
                html.Div(
                    "No songs meet both rules with these settings.",
                    style={"color": TEXT_SECONDARY},
                )
            ]

        buttons = [
            html.Button(
                [
                    html.Span(
                        str(row.track), style={"color": WHITE, "fontWeight": "600"}
                    ),
                    html.Span(
                        f" by {row.artist} · {int(row.plays)} plays · "
                        f"last heard {_format_utc(row.last_heard, with_time=False)}",
                        style={"color": TEXT_SECONDARY, "fontSize": "12px"},
                    ),
                    (
                        html.Div(
                            _visible_identity(row.artist, row.track),
                            style={**_LABEL_STYLE, "overflowWrap": "anywhere"},
                        )
                        if (row.artist, row.track) in self._ambiguous_display
                        else None
                    ),
                ],
                id={"type": "rediscover-song", "index": int(position)},
                n_clicks=None,
                style={
                    "display": "block",
                    "width": "100%",
                    "textAlign": "left",
                    "backgroundColor": "transparent",
                    "border": "none",
                    "borderBottom": f"1px solid {CARD_BORDER}",
                    "padding": "8px 4px",
                    "cursor": "pointer",
                },
            )
            for position, row in candidates.iterrows()
        ]
        return rules, [
            html.Div(
                f"{len(candidates):,} songs",
                style={
                    "color": TEXT_SECONDARY,
                    "fontSize": "12px",
                    "marginBottom": "8px",
                },
            ),
            html.Div(buttons, style={"maxHeight": "480px", "overflowY": "auto"}),
        ]

    def _build_detail(self, position) -> html.Div:
        """Build the selected song's listening history.

        :param position: Row position in the song table, or None
        :return: Detail panel children
        """
        if position is None or position not in self._songs.index:
            return html.Div(
                "Select a song to see its listening history.",
                style={"color": TEXT_SECONDARY},
            )

        row = self._songs.loc[position]
        profile_available = (
            self._lookup.song_option(row["artist"], row["track"]) is not None
        )
        try:
            yearly = self._yearly.loc[(row["artist"], row["track"])]
        except KeyError:
            yearly = pd.Series(dtype="int64")

        peak = (
            f"Peak year: {int(yearly.idxmax())} ({int(yearly.max()):,} plays)"
            if not yearly.empty
            else "Peak year unavailable"
        )

        year_rows = [
            html.Tr(
                [html.Td(str(int(year))), html.Td(f"{int(count):,}")],
            )
            for year, count in yearly.items()
        ]
        table = html.Table(
            [
                html.Thead(html.Tr([html.Th("Year"), html.Th("Qualifying plays")])),
                html.Tbody(year_rows),
            ],
            style={"width": "100%", "fontSize": "13px", "color": WHITE},
        )

        return html.Div(
            [
                html.H5(
                    str(row["track"]), style={"color": WHITE, "marginBottom": "4px"}
                ),
                html.Div(f"by {row['artist']}", style={"color": TEXT_SECONDARY}),
                (
                    html.Div(
                        _visible_identity(row["artist"], row["track"]),
                        style={**_LABEL_STYLE, "overflowWrap": "anywhere"},
                    )
                    if (row["artist"], row["track"]) in self._ambiguous_display
                    else None
                ),
                html.Div(
                    f"Total qualifying plays: {int(row['plays']):,}",
                    style={"marginTop": "12px", "color": WHITE},
                ),
                html.Div(
                    f"Last observed: {_format_utc(row['last_heard'])}",
                    style={"color": WHITE},
                ),
                html.Div(peak, style={"color": WHITE}),
                html.Div(self._build_spotify_link(row), style={"marginTop": "8px"}),
                html.Button(
                    "View song profile",
                    id="rediscover-open-lookup",
                    n_clicks=0,
                    disabled=not profile_available,
                    style={"marginTop": "12px"},
                ),
                (
                    html.Div(
                        "Song profile unavailable for this identity.",
                        style={"color": TEXT_SECONDARY},
                    )
                    if not profile_available
                    else None
                ),
                html.Div(table, style={"marginTop": "12px"}),
            ]
        )

    @staticmethod
    def _build_spotify_link(row: pd.Series) -> html.A | html.Span:
        """Link to Spotify only when exactly one valid track URI exists.

        :param row: Song table row
        :return: Anchor element, or a plain note when unavailable
        """
        track_id = row["spotify_id"]
        if int(row["spotify_track_count"]) == 1 and isinstance(track_id, str):
            return html.A(
                "Open in Spotify",
                href=f"{_SPOTIFY_TRACK_PREFIX}{track_id}",
                target="_blank",
                rel="noopener noreferrer",
                style={"color": ACCENT},
            )
        return html.Span("Spotify link unavailable", style={"color": TEXT_SECONDARY})
