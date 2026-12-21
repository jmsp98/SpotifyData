"""Observed song returns between included records in imported history."""

from uuid import uuid4

import pandas as pd
from dash import Input, Output, State, html
import dash_bootstrap_components as dbc
from dash.exceptions import PreventUpdate

from src.dashboard.tabs.lookup import LookupTab
from src.dashboard.tabs.rediscover import _clean_text, _format_utc, _visible_identity
from src.dashboard.theme import CARD_BG, CARD_BORDER, TEXT_SECONDARY, WHITE
from src.pipeline.constants import MAX_PLAY_MS, MIN_PLAY_MS

GAP_DAYS = 365


def observed_returns(records: pd.DataFrame) -> pd.DataFrame:
    """Find gaps of at least 365 exact days between included dated records.

    Each gap must have a qualifying play on each side, but its boundary records
    may be short. Records at the same timestamp belong to the same side. Counts
    include all dated qualifying plays on each side. Missing or invalid durations
    and overlong records are not included; undated records cannot be placed.

    :param records: Included pipeline records with song identity and duration
    :return: Returns sorted by longest gap, then dates and exact identity
    """
    frame = records[["artistName", "trackName", "timestamp", "msPlayed"]].copy()
    for column in ("artistName", "trackName"):
        frame[column] = _clean_text(frame[column])
    frame["timestamp"] = pd.to_datetime(
        frame["timestamp"], utc=True, errors="coerce", format="mixed"
    )
    duration = pd.to_numeric(frame["msPlayed"], errors="coerce")
    frame["qualifying"] = duration.between(MIN_PLAY_MS, MAX_PLAY_MS).astype(int)
    frame = frame[duration.between(0, MAX_PLAY_MS)].dropna(
        subset=["artistName", "trackName", "timestamp"]
    )
    keys = ["artistName", "trackName"]
    dated = frame.groupby(keys + ["timestamp"], as_index=False).agg(
        return_plays=("qualifying", "sum")
    )
    dated = dated.sort_values(keys + ["timestamp"], kind="mergesort")
    groups = dated.groupby(keys, sort=False)
    dated["before"] = groups["timestamp"].shift()
    dated["before_plays"] = groups["return_plays"].cumsum() - dated["return_plays"]
    dated["after_plays"] = (
        groups["return_plays"].transform("sum") - dated["before_plays"]
    )
    dated["gap"] = dated["timestamp"] - dated["before"]
    result = dated.loc[
        (dated["gap"] >= pd.Timedelta(days=GAP_DAYS))
        & (dated["before_plays"] > 0)
        & (dated["after_plays"] > 0)
    ].rename(columns={"timestamp": "after"})
    return result.sort_values(
        ["gap", "after", *keys], ascending=[False, True, True, True], kind="mergesort"
    ).reset_index(drop=True)


class ReturnsTab:
    """Display and inspect historical gaps between song records.

    :param data: Pipeline outputs with included records
    :param lookup: Lookup tab used to validate profile identities
    """

    def __init__(self, data: dict, lookup: LookupTab) -> None:
        self._returns = observed_returns(data["records"])
        self._lookup = lookup

    def get_layout(self) -> html.Div:
        """Build the explanation, selector and detail panel.

        :return: Returns tab content
        """
        options = [
            {
                "label": f"{row.trackName} by {row.artistName} | "
                f"{_format_utc(row.before, False)} to {_format_utc(row.after, False)} | "
                f"{row.gap.days:,} days | {_visible_identity(row.artistName, row.trackName)}",
                "value": str(index),
            }
            for index, row in self._returns.iterrows()
        ]
        return html.Div(
            [
                html.H2("Observed returns"),
                html.P(
                    "A return is a song's next included dated record at least 365 exact "
                    "days after its previous included dated record. Short records interrupt "
                    "the gap and can be the return. At least one dated qualifying play "
                    "(30 seconds or more) is required on each side. Songs use their exact "
                    "processed artist and song names. Times are UTC. "
                    "Imported history can be incomplete: a gap does not prove you did not "
                    "listen. Undated records cannot be placed in time; records with unknown "
                    "duration and records longer than one hour are excluded. Overlapping "
                    "imports can duplicate play counts."
                ),
                html.P(
                    "Every matching gap is shown, longest first. Counts include all dated "
                    "qualifying plays for that song up to the before record and from the "
                    "return record onwards, respectively. The counts are not limited to "
                    "a fixed window and may include plays separated by other gaps."
                ),
                html.Div(
                    "No observed returns found. A gap of at least 365 days between "
                    "included dated records, with a qualifying play on each side, is needed.",
                    style=(
                        {"color": TEXT_SECONDARY}
                        if not options
                        else {"display": "none"}
                    ),
                ),
                html.Label("Choose an observed return", htmlFor="returns-selected"),
                dbc.Select(
                    id="returns-selected",
                    options=[{"label": "Select an observed return", "value": ""}]
                    + options,
                    value="",
                    disabled=not options,
                    style={"width": "100%", "maxWidth": "100%"},
                ),
                html.Div(id="returns-status", role="status", **{"aria-live": "polite"}),
                html.Div(
                    self._detail(None),
                    id="returns-detail",
                    style={
                        "backgroundColor": CARD_BG,
                        "border": f"1px solid {CARD_BORDER}",
                        "borderRadius": "8px",
                        "padding": "16px",
                        "marginTop": "16px",
                        "overflowWrap": "anywhere",
                    },
                ),
            ],
            style={"color": WHITE},
        )

    def _selected(self, position: object) -> pd.Series | None:
        """Resolve only a canonical selection produced by this tab.

        :param position: Untrusted browser selection
        :return: Matching return, or None
        """
        if (
            not isinstance(position, str)
            or not position.isascii()
            or not position.isdecimal()
            or len(position) > len(str(len(self._returns)))
        ):
            return None
        index = int(position)
        if str(index) != position or index not in self._returns.index:
            return None
        return self._returns.loc[index]

    def _detail(self, position: object) -> html.Div:
        """Describe the selected gap and whether its song profile is available.

        :param position: Untrusted browser selection
        :return: Detail panel
        """
        row = self._selected(position)
        if row is None:
            return html.Div("Select a return to inspect its observed plays.")
        available = (
            self._lookup.song_option(row["artistName"], row["trackName"]) is not None
        )
        before_count, after_count = int(row["before_plays"]), int(row["after_plays"])
        return html.Div(
            [
                html.H4(row["trackName"]),
                html.Div(f"by {row['artistName']}"),
                html.Div(_visible_identity(row["artistName"], row["trackName"])),
                html.P(f"Before record: {row['before']:%d %B %Y at %H:%M:%S UTC}"),
                html.P(f"Return record: {row['after']:%d %B %Y at %H:%M:%S UTC}"),
                html.P(
                    "The return timestamp includes a qualifying play."
                    if row["return_plays"]
                    else "The return record was short (under 30 seconds); later qualifying plays provide the after evidence."
                ),
                html.P(
                    f"Gap: {row['gap'].days:,} complete days between record timestamps"
                ),
                html.P(
                    f"Up to before record: {before_count:,} qualifying "
                    f"{'play' if before_count == 1 else 'plays'}"
                ),
                html.P(
                    f"From return record onwards: {after_count:,} qualifying "
                    f"{'play' if after_count == 1 else 'plays'}"
                ),
                html.Button(
                    "View song profile",
                    id="returns-open-lookup",
                    n_clicks=0,
                    disabled=not available,
                ),
                (
                    None
                    if available
                    else html.P("Song profile unavailable for this identity.")
                ),
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register selection and validated browser-local profile handoff.

        :param app: Dash application
        """

        @app.callback(
            Output("returns-detail", "children"), Input("returns-selected", "value")
        )
        def show_detail(position):
            return self._detail(position)

        @app.callback(
            Output("returns-status", "children"), Input("returns-selected", "value")
        )
        def announce_selection(position):
            row = self._selected(position)
            if row is None:
                return ""
            return f"Return selected: {row['trackName']} by {row['artistName']}. Details below."

        @app.callback(
            Output("returns-lookup", "data"),
            Input("returns-open-lookup", "n_clicks"),
            State("returns-selected", "value"),
            prevent_initial_call=True,
        )
        def open_profile(clicks, position):
            row = self._selected(position)
            if not clicks or row is None:
                raise PreventUpdate
            artist, track = row["artistName"], row["trackName"]
            if self._lookup.song_option(artist, track) is None:
                raise PreventUpdate
            return {"artist": artist, "track": track, "event": uuid4().hex}
