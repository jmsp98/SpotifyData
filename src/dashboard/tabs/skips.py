"""Duration-based record statistics by UTC record-end hour."""

import pandas as pd
from dash import Dash, Input, Output, html

from src.dashboard.theme import TEXT_SECONDARY, WHITE
from src.pipeline.constants import MIN_PLAY_MS
from src.pipeline.period import select_period_records


class SkipsTab:
    """Explore short records without treating them as qualifying plays.

    :param data: Pipeline outputs with records and unknown-duration timestamps
    """

    def __init__(self, data: dict) -> None:
        self._data = data

    def get_layout(self) -> html.Div:
        """Build a placeholder until the selected period is known.

        :return: Tab content
        """
        return html.Div(html.Div("Loading listening data...", id="skips-results"))

    def register_callbacks(self, app: Dash) -> None:
        """Refresh the view for the shared UTC date selection.

        :param app: Dash application
        """

        @app.callback(
            Output("skips-results", "children"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
        )
        def update(
            period: str, year: int | None, start_date: str | None, end_date: str | None
        ) -> html.Div | html.P:
            try:
                records = self._data["records"]
                unknown = self._data["unknown_duration_timestamps"]
                overlong = self._data["overlong_records"]
                selection = dict(year=year, start_date=start_date, end_date=end_date)
                selected_records = select_period_records(records, period, **selection)
                selected_unknown = select_period_records(unknown, period, **selection)
                selected_overlong = select_period_records(overlong, period, **selection)
                undated = sum(
                    pd.to_datetime(
                        frame["timestamp"], utc=True, format="mixed", errors="coerce"
                    )
                    .isna()
                    .sum()
                    for frame in (records, unknown, overlong)
                )
                return self._build_results(
                    selected_records,
                    selected_unknown,
                    selected_overlong,
                    int(undated),
                    period,
                )
            except ValueError:
                return html.P("Choose a valid date range.")
            except KeyError:
                return html.P(
                    "Skip statistics are unavailable for this listening history."
                )

    def _build_results(
        self,
        records: pd.DataFrame,
        unknown: pd.DataFrame,
        overlong: pd.DataFrame,
        undated: int,
        period: str,
    ) -> html.Div:
        """Render a single-count breakdown using record end hours.

        :param records: Selected records with known included durations
        :param unknown: Selected unknown-duration timestamps
        :param overlong: Selected overlong records
        :param undated: All-history records without a usable date
        :param period: Shared period selection
        :return: Statistics and their limitations
        """
        count = len(records)
        skips = int((records["msPlayed"] < MIN_PLAY_MS).sum())
        rate = (
            f"{skips / count:.1%}"
            if count
            else "Unavailable (no known-duration records)"
        )
        record_hours = pd.to_datetime(
            records["timestamp"], utc=True, format="mixed", errors="coerce"
        ).dt.hour
        unknown_hours = pd.to_datetime(
            unknown["timestamp"], utc=True, format="mixed", errors="coerce"
        ).dt.hour
        rows = []
        for hour in range(24):
            selected = records.loc[record_hours == hour]
            hour_unknown = int((unknown_hours == hour).sum())
            if selected.empty and not hour_unknown:
                continue
            hour_skips = int((selected["msPlayed"] < MIN_PLAY_MS).sum())
            hour_rate = (
                f"{hour_skips / len(selected):.1%}" if len(selected) else "Unavailable"
            )
            rows.append(
                html.Tr(
                    [
                        html.Td(f"{hour:02d}:00–{hour:02d}:59"),
                        html.Td(f"{hour_skips:,}"),
                        html.Td(f"{len(selected):,}"),
                        html.Td(hour_rate),
                        html.Td(f"{hour_unknown:,}"),
                    ]
                )
            )
        return html.Div(
            [
                html.P(
                    "A skip here means a music record under 30 seconds, including zero; "
                    "it is not a judgement of dislike or the export's skip flag. "
                    "A record of 30 seconds or more is a qualifying play, not a skip."
                ),
                html.P(
                    f"{skips:,} of {count:,} known-duration records were under 30 seconds. "
                    f"Skip rate: {rate}."
                ),
                html.P(
                    f"{len(unknown):,} selected records have unknown or invalid duration and "
                    f"are excluded from the numerator and denominator; {len(overlong):,} "
                    "records longer than one hour are also excluded. "
                    f"{undated:,} undated records in all imported history "
                    + (
                        "are included above as unknown but cannot be placed in an hour."
                        if period == "all"
                        else "cannot be assigned to this period."
                    )
                ),
                html.P(
                    "Rates divide under-30-second records by all included records with known "
                    "durations. Hours use UTC record end times, not local time or listening "
                    "intervals. Each imported record is counted once; overlapping imports may "
                    "repeat records. Records missing song or artist and non-music content are "
                    "not included. Imported history may be incomplete.",
                    style={"color": TEXT_SECONDARY},
                ),
                html.H2("By UTC end hour"),
                (
                    html.Div(
                        html.Table(
                            [
                                html.Thead(
                                    html.Tr(
                                        [
                                            html.Th(label)
                                            for label in (
                                                "UTC hour",
                                                "Under 30 seconds",
                                                "Known-duration records",
                                                "Skip rate",
                                                "Unknown duration",
                                            )
                                        ]
                                    )
                                ),
                                html.Tbody(rows),
                            ],
                            className="table table-dark table-striped",
                        ),
                        style={"overflowX": "auto"},
                    )
                    if rows
                    else html.P("No records with a usable UTC end hour in this period.")
                ),
            ],
            style={"color": WHITE, "overflowWrap": "anywhere"},
        )
