"""Observed song returns between qualifying plays in imported history."""

from uuid import uuid4

import pandas as pd
from dash import Input, Output, State, dcc, html
from dash.exceptions import PreventUpdate

from src.dashboard.tabs.lookup import LookupTab
from src.dashboard.tabs.rediscover import _clean_text, _format_utc, _visible_identity
from src.dashboard.theme import CARD_BG, CARD_BORDER, TEXT_SECONDARY, WHITE
from src.pipeline.constants import MAX_PLAY_MS, MIN_PLAY_MS

GAP_DAYS = 365


def observed_returns(records: pd.DataFrame) -> pd.DataFrame:
    """Find every gap of at least 365 exact days between dated song plays.

    Plays at the same timestamp are counted together on the same side of a gap.
    Undated plays and short or overlong records are excluded. Both counts cover
    all dated qualifying plays for the exact song identity on their respective
    sides of the gap, not just plays in a fixed observation window.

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
    frame = frame[duration.between(MIN_PLAY_MS, MAX_PLAY_MS)].dropna(
        subset=["artistName", "trackName", "timestamp"]
    )
    keys = ["artistName", "trackName"]
    dated = frame.groupby(keys + ["timestamp"], as_index=False).size()
    dated = dated.sort_values(keys + ["timestamp"], kind="mergesort")
    groups = dated.groupby(keys, sort=False)
    dated["before"] = groups["timestamp"].shift()
    dated["before_plays"] = groups["size"].cumsum() - dated["size"]
    dated["after_plays"] = groups["size"].transform("sum") - dated["before_plays"]
    dated["gap"] = dated["timestamp"] - dated["before"]
    result = dated.loc[dated["gap"] >= pd.Timedelta(days=GAP_DAYS)].rename(
        columns={"timestamp": "after"}
    )
    return result.sort_values(
        ["gap", "after", *keys], ascending=[False, True, True, True], kind="mergesort"
    ).reset_index(drop=True)


class ReturnsTab:
    """Display and inspect historical gaps between song plays.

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
                "value": int(index),
            }
            for index, row in self._returns.iterrows()
        ]
        return html.Div(
            [
                html.H2("Observed returns"),
                html.P(
                    "A return is a song's next dated qualifying play at least 365 exact "
                    "days after its previous qualifying play. A qualifying play is an "
                    "included record of at least 30 seconds; short records do not interrupt "
                    "the gap. Songs use their exact artist and song names. Times are UTC. "
                    "Imported history can be incomplete: a gap does not prove you did not "
                    "listen, and undated records cannot be placed in time. Overlapping "
                    "imports can duplicate play counts."
                ),
                html.P(
                    "Every matching gap is shown, longest first. Counts include all dated "
                    "qualifying plays for that song up to the before play and from the "
                    "return play onwards, respectively."
                ),
                html.Div(
                    "No observed returns found. At least two dated qualifying "
                    "plays of the same song, 365 days apart, are needed.",
                    style=(
                        {"color": TEXT_SECONDARY}
                        if not options
                        else {"display": "none"}
                    ),
                ),
                dcc.Dropdown(
                    id="returns-selected",
                    options=options,
                    disabled=not options,
                    placeholder="Select an observed return",
                    style={"backgroundColor": CARD_BG},
                ),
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
        """Resolve only an integer selection produced by this tab.

        :param position: Untrusted browser selection
        :return: Matching return, or None
        """
        if type(position) is not int or position not in self._returns.index:
            return None
        return self._returns.loc[position]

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
        return html.Div(
            [
                html.H4(row["trackName"]),
                html.Div(f"by {row['artistName']}"),
                html.Div(_visible_identity(row["artistName"], row["trackName"])),
                html.P(f"Before play: {row['before']:%d %B %Y at %H:%M:%S UTC}"),
                html.P(f"Return play: {row['after']:%d %B %Y at %H:%M:%S UTC}"),
                html.P(
                    f"Gap: {row['gap'].days:,} complete days between play timestamps"
                ),
                html.P(f"Up to before play: {row['before_plays']:,} qualifying plays"),
                html.P(
                    f"From return play onwards: {row['after_plays']:,} qualifying plays"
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
