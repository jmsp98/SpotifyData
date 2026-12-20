"""Explore included records by their UTC record-end date."""

from datetime import date
from decimal import Decimal

import pandas as pd
import dash_bootstrap_components as dbc
from dash import Input, Output, ctx, dcc, html, no_update

from src.dashboard.theme import CARD_BG, CARD_BORDER, TEXT_SECONDARY, WHITE
from src.pipeline.constants import MIN_PLAY_MS


def _seconds(milliseconds: float | Decimal) -> str:
    """Display listening time without discarding fractional milliseconds.

    :param milliseconds: Validated duration
    :return: Duration in seconds
    """
    hours, remainder = divmod(Decimal(str(milliseconds)), 3600000)
    minutes, remainder = divmod(remainder, 60000)
    value = format(remainder / 1000, "f")
    if "." in value:
        value = value.rstrip("0").rstrip(".")
    parts = []
    if hours:
        parts.append(f"{hours:,.0f} {'hour' if hours == 1 else 'hours'}")
    if minutes:
        parts.append(f"{minutes:.0f} {'minute' if minutes == 1 else 'minutes'}")
    parts.append(f"{value} {'second' if value == '1' else 'seconds'}")
    return " ".join(parts)


class DayTab:
    """A chronological view of included records and known exclusions.

    :param data: Pipeline outputs
    """

    def __init__(self, data: dict) -> None:
        self._records = data["records"].copy()
        self._records["timestamp"] = pd.to_datetime(
            self._records["timestamp"], format="mixed", utc=True, errors="coerce"
        )
        self._records = self._records.sort_values("timestamp", kind="stable")
        self._unknown = pd.to_datetime(
            data["unknown_duration_timestamps"]["timestamp"],
            format="mixed",
            utc=True,
            errors="coerce",
        )
        self._overlong = pd.to_datetime(
            data["overlong_records"]["timestamp"],
            format="mixed",
            utc=True,
            errors="coerce",
        )
        latest = self._records["timestamp"].max()
        self._default = latest.date().isoformat() if pd.notna(latest) else None
        self._observed = sorted(
            self._records["timestamp"].dropna().dt.date.unique(), reverse=True
        )

    def get_layout(self) -> html.Div:
        """Build the date control and its initial results.

        :return: Day view layout
        """
        return html.Div(
            [
                html.H1("Day timeline"),
                html.P(
                    "Choose a UTC record-end date. The latest observed date is selected initially."
                ),
                html.Label("Choose an observed date", htmlFor="day-observed"),
                html.Div(
                    dbc.Select(
                        id="day-observed",
                        options=[
                            {
                                "label": f"{day.day} {day.strftime('%B %Y')}",
                                "value": day.isoformat(),
                            }
                            for day in self._observed
                        ],
                        value=self._default,
                        disabled=not self._observed,
                        style={"width": "100%"},
                    ),
                    style={"maxWidth": "320px", "marginBottom": "12px"},
                ),
                html.Label("Record-end date (UTC)", htmlFor="day-date"),
                html.Div(dcc.Input(id="day-date", type="date", value=self._default)),
                html.P(
                    "No dated included records are available."
                    if self._default is None
                    else ""
                ),
                html.Div(
                    self._day_status(self._default),
                    id="day-timeline-status",
                    role="status",
                    **{"aria-live": "polite"},
                ),
                html.Div(
                    self._build_day(self._default),
                    id="day-timeline-content",
                ),
            ],
            style={"color": WHITE, "overflowWrap": "anywhere"},
        )

    def register_callbacks(self, app) -> None:
        """Register updates for the selected date.

        :param app: Dash application
        """

        @app.callback(
            Output("day-date", "value"),
            Output("day-observed", "value"),
            Input("day-observed", "value"),
            Input("day-date", "value"),
            prevent_initial_call=True,
        )
        def choose_observed(observed, selected):
            if ctx.triggered_id == "day-observed" and observed:
                return observed, no_update
            if ctx.triggered_id == "day-date":
                observed_values = {day.isoformat() for day in self._observed}
                return no_update, selected if selected in observed_values else None
            return no_update, no_update

        @app.callback(
            Output("day-timeline-content", "children"), Input("day-date", "value")
        )
        def update_day(value):
            return self._build_day(value)

        @app.callback(
            Output("day-timeline-status", "children"), Input("day-date", "value")
        )
        def update_status(value):
            return self._day_status(value)

    def _day_status(self, value: str | None) -> str:
        """Summarise the selected day without announcing every record.

        :param value: ISO calendar date from the control
        :return: Short status for assistive technology
        """
        try:
            selected = date.fromisoformat(value) if isinstance(value, str) else None
        except ValueError:
            selected = None
        if selected is None:
            return "Select a date to explore the timeline."
        count = int((self._records["timestamp"].dt.date == selected).sum())
        return (
            f"{selected.day} {selected.strftime('%B %Y')}: "
            f"{count:,} included {'record' if count == 1 else 'records'}."
        )

    def _build_day(self, value: str | None) -> html.Div:
        """Render a day and describe limitations in the imported history.

        :param value: ISO calendar date from the control
        :return: Summary and chronological records
        """
        try:
            selected = date.fromisoformat(value) if isinstance(value, str) else None
        except ValueError:
            selected = None
        caveat = html.P(
            "An observed date does not prove complete coverage. Your imported history may be incomplete or contain overlapping records. "
            "Podcast and audiobook records without a nonblank song, video, and records with a null song or artist are excluded; their counts are unavailable. "
            "Included records with missing or blank song or artist names are shown as Unknown. "
            "Artist counts exclude missing or blank artists; song counts exclude pairs with a missing or blank song or artist.",
            style={"color": TEXT_SECONDARY},
        )
        undated_included = int(self._records["timestamp"].isna().sum())
        undated_unknown = int(self._unknown.isna().sum())
        undated_overlong = int(self._overlong.isna().sum())
        limitations = html.P(
            f"Across the import: {undated_included:,} undated included {'record' if undated_included == 1 else 'records'}; "
            f"{undated_unknown:,} undated {'record' if undated_unknown == 1 else 'records'} with unknown or invalid duration; "
            f"{undated_overlong:,} undated overlong {'record' if undated_overlong == 1 else 'records'}. "
            "These counts come from separate record categories and cannot be assigned to a day; "
            "they are not additional date-specific exclusions.",
            style={"color": TEXT_SECONDARY},
        )
        if selected is None:
            return html.Div(
                [html.P("Select a date to explore the timeline."), caveat, limitations]
            )

        records = self._records[self._records["timestamp"].dt.date == selected].copy()
        unknown = int((self._unknown.dt.date == selected).sum())
        overlong = int((self._overlong.dt.date == selected).sum())
        title = f"{selected.day} {selected.strftime('%B %Y')} (UTC record-end date)"
        exclusions = html.P(
            f"Excluded on this date: {unknown:,} {'record' if unknown == 1 else 'records'} with unknown or invalid duration; "
            f"{overlong:,} overlong {'record' if overlong == 1 else 'records'} (more than one hour).",
            style={"color": TEXT_SECONDARY},
        )
        if records.empty:
            return html.Div(
                [
                    html.H2(title),
                    html.P("No included records on this date."),
                    exclusions,
                    caveat,
                    limitations,
                ]
            )

        for column in ("artistName", "trackName"):
            records[column] = (
                records[column].astype("string").replace(r"^\s*$", pd.NA, regex=True)
            )
        artists = records["artistName"]
        tracks = records["trackName"]
        identified = pd.DataFrame({"artist": artists, "track": tracks}).dropna()
        plays = int((records["msPlayed"] >= MIN_PLAY_MS).sum())
        artist_count = artists.nunique()
        song_count = len(identified.drop_duplicates())
        total = sum((Decimal(str(ms)) for ms in records["msPlayed"]), Decimal(0))
        entries = []
        for row in records.itertuples(index=False):
            time = row.timestamp.strftime("%H:%M:%S")
            if row.timestamp.microsecond or row.timestamp.nanosecond:
                time += f".{row.timestamp.microsecond:06d}{row.timestamp.nanosecond:03d}".rstrip(
                    "0"
                )
            entries.append(
                html.Li(
                    [
                        html.Strong(f"{time} UTC"),
                        html.Div(
                            f"{row.trackName if pd.notna(row.trackName) else 'Unknown song'} "
                            f"by {row.artistName if pd.notna(row.artistName) else 'Unknown artist'}"
                        ),
                        html.Div(
                            f"{_seconds(row.msPlayed)} · {'Qualifying play' if row.msPlayed >= MIN_PLAY_MS else 'Skip'}"
                        ),
                    ],
                    style={
                        "borderBottom": f"1px solid {CARD_BORDER}",
                        "padding": "12px 0",
                    },
                )
            )
        return html.Div(
            [
                html.H2(title),
                html.P(
                    f"Listening time: {_seconds(total)}, including skips. "
                    f"{plays:,} qualifying {'play' if plays == 1 else 'plays'} (at least 30 seconds); "
                    f"{artist_count:,} {'artist' if artist_count == 1 else 'artists'}; "
                    f"{song_count:,} {'song' if song_count == 1 else 'songs'} "
                    "(artist and song pairs)."
                ),
                exclusions,
                caveat,
                limitations,
                html.H3("Included records, earliest first"),
                html.P(
                    "Times are record ends in UTC; records with the same end time retain import order."
                ),
                html.Ol(
                    entries,
                    style={
                        "backgroundColor": CARD_BG,
                        "padding": "12px 12px 12px 40px",
                        "borderRadius": "8px",
                    },
                ),
            ]
        )
