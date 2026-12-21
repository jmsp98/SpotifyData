"""Platform and shuffle breakdowns for included music records."""

from decimal import Decimal

import numpy as np
import pandas as pd
from dash import Input, Output, html

from src.dashboard.theme import TEXT_SECONDARY, WHITE
from src.pipeline.constants import MIN_PLAY_MS
from src.pipeline.period import select_period_records


class PlatformTab:
    """Show reported platform labels and known shuffle states.

    :param data: Pipeline outputs containing included records
    """

    def __init__(self, data: dict) -> None:
        self._records = data["records"]

    def get_layout(self) -> html.Div:
        """Build the initial all-history view.

        :return: Tab content
        """
        return html.Div(
            html.Div(self._build_results(self._records), id="platform-results")
        )

    def register_callbacks(self, app) -> None:
        """Refresh the view when the shared date selection changes.

        :param app: Dash application
        """

        @app.callback(
            Output("platform-results", "children"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
        )
        def update(period, year, start_date, end_date):
            try:
                records = select_period_records(
                    self._records,
                    period,
                    year=year,
                    start_date=start_date,
                    end_date=end_date,
                )
            except ValueError:
                return html.P("Choose a valid date range.")
            except KeyError:
                return html.P("Dates are unavailable for this listening history.")
            return self._build_results(records)

    def _build_results(self, records: pd.DataFrame) -> html.Div:
        """Render two independent breakdowns of the same selected records.

        :param records: Included records in the selected period
        :return: Explanatory text and breakdown tables
        """
        note = html.P(
            "Qualifying plays are records of at least 30 seconds. Listening time, "
            "including skips, is shown in seconds. Records with unknown or invalid duration and records "
            "longer than one hour are excluded. Dates use UTC record ends.",
            style={"color": TEXT_SECONDARY},
        )
        if records.empty:
            return html.Div([note, html.P("No included records in this period.")])

        platform = records.get("platform", pd.Series(None, index=records.index))
        shuffle = records.get("shuffle", pd.Series(None, index=records.index))
        platform_labels = platform.map(
            lambda value: (
                value.strip() if isinstance(value, str) and value.strip() else None
            )
        )
        shuffle_labels = shuffle.map(
            lambda value: (
                ("On" if value else "Off")
                if isinstance(value, (bool, np.bool_))
                else "Unknown"
            )
        )

        def table(
            labels: pd.Series, categories: list, platform_table: bool = False
        ) -> html.Div:
            rows = []
            for category in categories:
                selected = records.loc[
                    labels.isna() if category is None else labels == category
                ]
                plays = int((selected["msPlayed"] >= MIN_PLAY_MS).sum())
                seconds = (
                    sum(
                        (Decimal(str(value)) for value in selected["msPlayed"]),
                        Decimal(0),
                    )
                    / 1000
                )
                formatted = format(seconds, "f")
                if "." in formatted:
                    formatted = formatted.rstrip("0").rstrip(".")
                label = (
                    "Missing or unrecognised"
                    if category is None
                    else f"Reported: {category}" if platform_table else category
                )
                rows.append(
                    html.Tr([html.Td(label), html.Td(f"{plays:,}"), html.Td(formatted)])
                )
            return html.Div(
                html.Table(
                    [
                        html.Thead(
                            html.Tr(
                                [
                                    html.Th("Category"),
                                    html.Th("Qualifying plays"),
                                    html.Th("Listening time (seconds)"),
                                ]
                            )
                        ),
                        html.Tbody(rows),
                    ],
                    className="table table-dark table-striped",
                ),
                style={"overflowX": "auto"},
            )

        categories = sorted(platform_labels.dropna().unique(), key=str.casefold)
        if platform_labels.isna().any():
            categories.append(None)
        return html.Div(
            [
                note,
                html.H2("Platform"),
                html.P(
                    "Platform labels are reported by the export, not inferred device categories. Missing, blank or non-text values are shown separately."
                ),
                table(platform_labels, categories, platform_table=True),
                html.H2("Shuffle"),
                html.P(
                    "Only true and false values are recognised; missing and other values are Unknown."
                ),
                table(shuffle_labels, ["On", "Off", "Unknown"]),
            ],
            style={"color": WHITE, "overflowWrap": "anywhere"},
        )
