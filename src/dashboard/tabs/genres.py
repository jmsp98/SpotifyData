"""Rank Discogs classifications against all included listening."""

import pandas as pd
from dash import Input, Output, dcc, html

from src.dashboard.components import create_ranked_table
from src.dashboard.theme import TEXT_SECONDARY, WHITE
from src.pipeline.constants import MIN_PLAY_MS
from src.pipeline.period import get_period_bounds, select_period_records


def _format_measure(value: float, measure: str) -> str:
    """Format plays or milliseconds without rounding away short skips.

    :param value: Number of plays or listening time in milliseconds
    :param measure: Either time or plays
    :return: Human-readable measure
    """
    if measure == "plays":
        return f"{int(value):,}"
    minutes, milliseconds = divmod(round(value), 60000)
    return f"{minutes:,} min {milliseconds / 1000:.3f}".rstrip("0").rstrip(".") + " sec"


def _ranking(records: pd.DataFrame, labels: str, measure: str) -> html.Div:
    """Build a ranking from unexpanded records for the selected period.

    :param records: Included records, optionally filtered to a period
    :param labels: Discogs field, either styles or genres
    :param measure: Either time or plays
    :return: Coverage and ranking components
    """
    totals: dict[str, float] = {}
    ambiguous: set[str] = set()
    total = classified = unclassified = 0.0
    unclassified_ambiguous = False
    for row in records.to_dict("records"):
        duration = row.get("msPlayed")
        if pd.isna(duration):
            continue
        amount = float(duration) if measure == "time" else int(duration >= MIN_PLAY_MS)
        total += amount
        values = row.get(labels)
        values = (
            set(v for v in values if isinstance(v, str) and v.strip())
            if isinstance(values, (list, tuple, set))
            else set()
        )
        match = row.get("ambiguous")
        is_ambiguous = bool(match) if pd.notna(match) else False
        if not values:
            unclassified += amount
            unclassified_ambiguous |= bool(amount and is_ambiguous)
            continue
        classified += amount
        for value in values:
            totals[value] = totals.get(value, 0) + amount
            if amount and is_ambiguous:
                ambiguous.add(value)

    unit = "listening time" if measure == "time" else "plays"
    coverage = (
        f"Coverage: {classified / total:.1%} of included {unit}"
        if total
        else f"Coverage: Not available (no included {unit})"
    )
    rows = [
        [
            str(rank),
            name,
            _format_measure(value, measure),
            "Yes" if name in ambiguous else "No",
        ]
        for rank, (name, value) in enumerate(
            sorted(
                ((name, value) for name, value in totals.items() if value),
                key=lambda item: (-item[1], item[0]),
            ),
            1,
        )
    ]
    rows.append(
        [
            "-",
            "Unclassified",
            _format_measure(unclassified, measure),
            "Yes" if unclassified_ambiguous else "No",
        ]
    )
    return html.Div(
        [
            html.P(
                coverage,
                style={"color": WHITE},
            ),
            html.P(
                "Coverage excludes records longer than one hour.",
                style={"color": TEXT_SECONDARY},
            ),
            create_ranked_table(
                [
                    "#",
                    "Style" if labels == "styles" else "Genre",
                    "Listening time" if measure == "time" else "Plays",
                    "Ambiguous match",
                ],
                rows,
            ),
        ]
    )


class GenresTab:
    """Styles-first rankings with genre and measure controls."""

    def __init__(self, data: dict) -> None:
        """Retain included records and the lookup availability warning.

        :param data: Pipeline output dictionary
        """
        self._records = data.get("records", pd.DataFrame())
        timestamps = pd.to_datetime(
            self._records.get("timestamp", pd.Series(dtype="object")),
            utc=True,
            format="mixed",
            errors="coerce",
        ).dropna()
        self._observed_bounds = (
            (
                timestamps.min().tz_localize(None).normalize(),
                timestamps.max().tz_localize(None).normalize(),
            )
            if not timestamps.empty
            else None
        )
        self._warning = data.get("discogs_warning")
        if self._warning is None and not {"genres", "styles"}.issubset(
            self._records.columns
        ):
            self._warning = "Discogs classification data is not available."

    def get_period_layout(self) -> html.Div:
        """Build the persistent period controls shared by the selected views.

        :return: Persistent period controls
        """
        years = sorted(
            self._records.get("year", pd.Series(dtype=int))
            .dropna()
            .astype(int)
            .unique(),
            reverse=True,
        )
        return html.Div(
            [
                html.P(
                    "This period applies to Overview, Artists, Songs, Albums, Library, Genres, Lookup, Sessions, Skips and Platform and shuffle only. "
                    "Rediscover and Observed returns use all imported history; Day timeline uses its own date. "
                    "Your Music in Full keeps its own year comparison. "
                    "Opening a song profile from Rediscover or Observed returns resets this period to all imported history. "
                    "Dates use the record's end date in UTC, inclusive. Imported years may be incomplete.",
                    style={"color": TEXT_SECONDARY},
                ),
                html.Label("Listening period", htmlFor="genres-period"),
                dcc.Dropdown(
                    id="genres-period",
                    options=[
                        {"label": "All imported history", "value": "all"},
                        {"label": "Last 12 months", "value": "rolling"},
                        {"label": "Year", "value": "year"},
                        {"label": "Custom dates", "value": "custom"},
                    ],
                    value="all",
                    clearable=False,
                    style={"color": "#111", "maxWidth": "320px"},
                ),
                html.Div(
                    dcc.Dropdown(
                        id="genres-year",
                        options=[{"label": str(year), "value": year} for year in years],
                        value=years[0] if years else None,
                        clearable=False,
                        style={"color": "#111", "maxWidth": "320px"},
                    ),
                    id="genres-year-control",
                    style={"display": "none", "marginTop": "12px"},
                ),
                html.Div(
                    dcc.DatePickerRange(
                        id="genres-dates", display_format="D MMMM YYYY"
                    ),
                    id="genres-date-control",
                    style={"display": "none", "marginTop": "12px"},
                ),
                html.P(
                    "Last 12 months includes today and starts the day after the same UTC date 12 months ago.",
                    style={"color": TEXT_SECONDARY, "marginTop": "12px"},
                ),
                html.P(
                    id="genres-period-coverage",
                    role="status",
                    **{"aria-live": "polite"},
                    style={"color": TEXT_SECONDARY, "overflowWrap": "anywhere"},
                ),
            ]
        )

    def get_layout(self) -> html.Div:
        """Build the initial styles view.

        :return: Genres tab layout
        """
        return html.Div(
            [
                (
                    html.P(self._warning, style={"color": TEXT_SECONDARY})
                    if self._warning
                    else None
                ),
                html.Label("Classification", htmlFor="genres-labels"),
                dcc.RadioItems(
                    id="genres-labels",
                    options=[
                        {"label": "Styles", "value": "styles"},
                        {"label": "Genres", "value": "genres"},
                    ],
                    value="styles",
                    inline=True,
                    inputStyle={"marginRight": "6px"},
                    labelStyle={"marginRight": "20px"},
                ),
                html.Label(
                    "Rank by", htmlFor="genres-measure", style={"marginTop": "16px"}
                ),
                dcc.RadioItems(
                    id="genres-measure",
                    options=[
                        {"label": "Listening time", "value": "time"},
                        {"label": "Plays", "value": "plays"},
                    ],
                    value="time",
                    inline=True,
                    inputStyle={"marginRight": "6px"},
                    labelStyle={"marginRight": "20px"},
                ),
                html.P(
                    "Each record contributes in full to every label, so rankings can overlap. Listening time includes skips; plays exclude them.",
                    style={"color": TEXT_SECONDARY, "marginTop": "16px"},
                ),
                html.P(
                    "An ambiguous match means an album matched multiple Discogs masters; their labels are combined. Yes marks a row containing any such listening.",
                    style={"color": TEXT_SECONDARY},
                ),
                html.P(
                    [
                        "Classification data: ",
                        html.A(
                            "Discogs",
                            href="https://www.discogs.com/",
                            target="_blank",
                            rel="noopener noreferrer",
                        ),
                        ".",
                    ],
                    style={"color": TEXT_SECONDARY},
                ),
                html.Div(
                    _ranking(self._records, "styles", "time"), id="genres-results"
                ),
            ]
        )

    def register_callbacks(self, app) -> None:
        """Register the classification and measure controls.

        :param app: Dash application
        """

        @app.callback(
            Output("genres-period-coverage", "children"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
        )
        def update_period_coverage(
            period: str, year: int | None, start_date: str | None, end_date: str | None
        ) -> str:
            try:
                bounds = get_period_bounds(
                    period, year=year, start_date=start_date, end_date=end_date
                )
            except ValueError:
                return ""
            if bounds is None:
                return ""
            if self._observed_bounds is None:
                return "No usable observed dates in included records to compare with this period."
            earliest, latest = self._observed_bounds
            before, after = bounds[0] < earliest, bounds[1] > latest
            if not before and not after:
                return ""

            def format_date(value: pd.Timestamp) -> str:
                return f"{value.day} {value.strftime('%B %Y')}"

            edges = []
            if before:
                edges.append(f"before {format_date(earliest)}")
            if after:
                edges.append(f"after {format_date(latest)}")
            return (
                "Selected period extends beyond the observed dates of included records (UTC): "
                + " and ".join(edges)
                + "."
            )

        @app.callback(
            Output("genres-results", "children"),
            Input("genres-labels", "value"),
            Input("genres-measure", "value"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
        )
        def update_ranking(
            labels: str,
            measure: str,
            period: str,
            year: int | None,
            start_date: str | None,
            end_date: str | None,
        ) -> html.Div:
            records = self._records
            if period != "all":
                try:
                    records = select_period_records(
                        records,
                        period,
                        year=year,
                        start_date=start_date,
                        end_date=end_date,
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
            if records.empty:
                return html.Div(
                    "No included listening in this period.",
                    style={"color": TEXT_SECONDARY},
                )
            return _ranking(records, labels, measure)

        @app.callback(
            Output("genres-year-control", "style"),
            Output("genres-date-control", "style"),
            Input("genres-period", "value"),
        )
        def show_date_controls(period: str) -> tuple[dict, dict]:
            return (
                {
                    "display": "block" if period == "year" else "none",
                    "marginTop": "12px",
                },
                {
                    "display": "block" if period == "custom" else "none",
                    "marginTop": "12px",
                },
            )
