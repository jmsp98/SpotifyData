"""Estimated listening sessions for the shared UTC period."""

from dash import Input, Output, html

from src.dashboard.theme import CARD_BG, CARD_BORDER, TEXT_SECONDARY, WHITE
from src.pipeline.period import get_period_bounds, select_period_records
from src.pipeline.sessions import calculate_sessions


class SessionsTab:
    """Summarise sessions inferred from included records.

    :param data: Pipeline outputs
    """

    def __init__(self, data: dict) -> None:
        self._records = data["records"]

    def get_layout(self) -> html.Div:
        """Build the session results container.

        :return: Initial all-history view
        """
        return html.Div(
            [html.Div(self._build("all", None, None, None), id="sessions-results")],
            style={"color": WHITE},
        )

    def register_callbacks(self, app) -> None:
        """Connect session results to the shared period control.

        :param app: Dash application
        """

        @app.callback(
            Output("sessions-results", "children"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
        )
        def update(period, year, start, end):
            return self._build(period, year, start, end)

    def _build(
        self, period: str, year: int | None, start: str | None, end: str | None
    ) -> html.Div:
        """Build results for the selected UTC record-end dates.

        :param period: Shared period selection
        :param year: Selected calendar year
        :param start: Inclusive custom start date
        :param end: Inclusive custom end date
        :return: Summary or an explanation of unavailable results
        """
        try:
            get_period_bounds(period, year=year, start_date=start, end_date=end)
        except ValueError:
            return html.Div("Choose a valid date range.")
        if not {"timestamp", "msPlayed"}.issubset(self._records.columns):
            return html.Div("Session dates or durations are unavailable.")
        records = select_period_records(
            self._records, period, year=year, start_date=start, end_date=end
        )
        sessions = calculate_sessions(records)
        explanation = html.Div(
            [
                html.P(
                    "Estimated from included music records with a usable UTC end time and a valid duration from zero to one hour, including skips. "
                    "A zero-duration record is a point in time. Records with unknown or invalid duration, invalid dates, and overlong records are excluded."
                ),
                html.P(
                    "Each start is estimated as record end minus duration. A record joins the current session when it starts at most 30 minutes after the latest end so far; a longer gap starts a new session. "
                    "Elapsed span runs from the earliest estimated start to the latest end, including gaps. Listening time adds recorded durations, including overlaps, so it can exceed the elapsed span."
                ),
                html.P(
                    "The selected period includes records by their UTC end date, not by their start. Sessions are rebuilt from those records and may be truncated at the selection edges. "
                    "Missing history, excluded records, overlapping or duplicate records, and estimated starts can change these results; they do not prove continuous listening or complete coverage."
                ),
            ],
            style={"color": TEXT_SECONDARY},
        )
        if sessions.empty:
            return html.Div(
                [
                    html.P("No eligible records for sessions in this period."),
                    explanation,
                ]
            )
        count = len(sessions)
        span = sessions["elapsed_ms"] / 60000
        listening = sessions["listening_ms"] / 60000
        return html.Div(
            [
                html.Div(
                    [
                        html.H2(f"{count:,} {'session' if count == 1 else 'sessions'}"),
                        html.P(
                            f"Median elapsed session span: {span.median():,.1f} minutes"
                        ),
                        html.P(
                            f"Longest elapsed session span: {span.max():,.1f} minutes"
                        ),
                        html.P(
                            f"Median recorded listening time per session: {listening.median():,.1f} minutes"
                        ),
                    ],
                    style={
                        "backgroundColor": CARD_BG,
                        "border": f"1px solid {CARD_BORDER}",
                        "borderRadius": "8px",
                        "padding": "16px 20px",
                        "marginBottom": "16px",
                    },
                ),
                html.P("Durations are rounded to the nearest tenth of a minute."),
                explanation,
            ]
        )
