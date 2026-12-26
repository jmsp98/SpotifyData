"""Rank Discogs classifications against all included listening."""

import pandas as pd
from src.pipeline.genre_snapshot import ESTIMATE_SOURCES
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from dash import Input, Output, State, dcc, html

from src.dashboard.components import create_ranked_table, create_section_header
from src.dashboard.genre_clock import (
    ALL_CLASSIFIED,
    ALL_CLASSIFIED_LABEL,
    GenreClock,
    build_genre_clock,
    label_options,
)
from src.dashboard.theme import (
    ACCENT,
    AXIS_STYLE,
    CHART_COLOURS,
    PLOTLY_LAYOUT,
    TEXT_SECONDARY,
    WHITE,
)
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
    total = classified = estimated = unclassified = 0.0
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
        if labels == "genres" and row.get("genreSource") in ESTIMATE_SOURCES:
            estimated += amount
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
            (
                html.P(
                    f"Genre estimates account for {estimated / total:.1%} of included {unit}.",
                    style={"color": TEXT_SECONDARY},
                )
                if estimated and total
                else None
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


def _select_period(
    records: pd.DataFrame,
    period: str,
    year: int | None,
    start_date: str | None,
    end_date: str | None,
) -> pd.DataFrame:
    """Apply the shared Genres period selection; all imported history is unchanged.

    :param records: Included records
    :param period: One of all, rolling, year or custom
    :param year: Calendar year for the year selection
    :param start_date: Inclusive ISO date for a custom selection
    :param end_date: Inclusive ISO date for a custom selection
    :return: Selected records
    :raises ValueError: If the period or its dates are invalid
    :raises KeyError: If the records lack dates for a dated selection
    """
    if period == "all":
        return records
    return select_period_records(
        records, period, year=year, start_date=start_date, end_date=end_date
    )


def _clock_choices(records: pd.DataFrame, labels: str) -> list[dict]:
    """Build time-of-day dropdown options: all classified listening, then labels.

    :param records: Included records, unexpanded, across all imported history
    :param labels: Discogs field, either styles or genres
    :return: Dropdown options ordered by listening time
    """
    names = label_options(records, labels)
    return [{"label": ALL_CLASSIFIED_LABEL, "value": ALL_CLASSIFIED}] + [
        {"label": name, "value": name} for name in names
    ]


def _clock_default(options: list[dict]) -> str:
    """Select the most-listened label when one exists, otherwise all classified listening.

    :param options: Dropdown options from _clock_choices
    :return: Default selection value
    """
    return options[1]["value"] if len(options) > 1 else ALL_CLASSIFIED


def _coverage_text(label: str, clock: GenreClock) -> str:
    """Describe how much of one profile's listening carries a label.

    :param label: Series name, such as a year
    :param clock: Hourly profile
    :return: Coverage sentence
    """
    if clock.all_minutes == 0:
        return f"{label}: no dated included listening."
    return (
        f"{label}: {clock.classified_minutes / clock.all_minutes:.1%} of listening "
        "is classified (Discogs label coverage)."
    )


def _exclusion_text(label: str, clock: GenreClock) -> str:
    """Explain records left out of one profile.

    :param label: Series name, such as a year
    :param clock: Hourly profile
    :return: Exclusion sentence
    """
    exclusions = clock.exclusions
    return (
        f"{label} excluded: {exclusions.missing_timestamp:,} without a usable timestamp, "
        f"{exclusions.invalid_duration:,} with a missing or invalid duration, and "
        f"{exclusions.over_one_hour:,} longer than one hour."
    )


def _clock_figure(series: list[tuple[str, GenreClock]]) -> go.Figure:
    """Plot volume in minutes and share of all listening on aligned UTC hours.

    The top panel shows selected listening time per hour; the bottom panel shows
    its share of all listening, including unclassified, on a fixed 0 to 100 scale.

    :param series: Labelled profiles; the first is the main period
    :return: Two-panel plotly figure
    """
    figure = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.16,
        row_heights=[0.42, 0.58],
        subplot_titles=(
            "Listening time",
            "Share of listening",
        ),
    )
    for index, (label, clock) in enumerate(series):
        hours = clock.hours
        colour = CHART_COLOURS[index * 2 % len(CHART_COLOURS)] if index else ACCENT
        figure.add_trace(
            go.Bar(
                x=hours["time_of_day"],
                y=hours["selected_minutes"],
                name=label,
                marker_color=colour,
                legendgroup=label,
                customdata=hours["all_minutes"],
                hovertemplate=(
                    "%{x} UTC<br>%{y:,.1f} min for %{fullData.name}<br>"
                    "%{customdata:,.1f} min of all listening in this hour<extra></extra>"
                ),
            ),
            row=1,
            col=1,
        )
        figure.add_trace(
            go.Scatter(
                x=hours["time_of_day"],
                y=hours["share"] * 100,
                name=label,
                mode="lines+markers",
                line=dict(color=colour, dash="solid" if index == 0 else "dash"),
                marker=dict(color=colour),
                legendgroup=label,
                showlegend=False,
                customdata=hours["selected_minutes"],
                hovertemplate=(
                    "%{x} UTC<br>%{y:.1f}% of all listening<br>"
                    "%{customdata:,.1f} min for %{fullData.name}<extra></extra>"
                ),
            ),
            row=2,
            col=1,
        )
        if index == 0:
            figure.add_trace(
                go.Scatter(
                    x=hours["time_of_day"],
                    y=hours["unclassified_share"] * 100,
                    name="Unclassified share",
                    mode="lines",
                    line=dict(color=TEXT_SECONDARY, dash="dot"),
                    legendgroup="unclassified",
                    customdata=hours["unclassified_minutes"],
                    hovertemplate=(
                        "%{x} UTC<br>%{y:.1f}% of all listening unclassified<br>"
                        "%{customdata:,.1f} min unclassified<extra></extra>"
                    ),
                ),
                row=2,
                col=1,
            )
    figure.update_layout(
        **PLOTLY_LAYOUT,
        barmode="group",
        height=580,
        legend=dict(orientation="h", y=-0.14),
        margin=dict(l=50, r=20, t=50, b=70),
    )
    figure.update_xaxes(**AXIS_STYLE)
    figure.update_xaxes(
        title_text="Hour (UTC)",
        tickvals=[f"{hour:02d}:00" for hour in range(0, 24, 4)],
        row=2,
        col=1,
    )
    figure.update_yaxes(
        **AXIS_STYLE, title_text="Minutes", rangemode="tozero", row=1, col=1
    )
    figure.update_yaxes(
        **AXIS_STYLE,
        title_text="Share",
        ticksuffix="%",
        range=[0, 100],
        fixedrange=True,
        row=2,
        col=1,
    )
    return figure


def _clock_table(series: list[tuple[str, GenreClock]]) -> html.Details:
    """Exact hourly values for every series, including total listening per hour.

    :param series: Labelled profiles sharing the same UTC hours
    :return: Collapsible table
    """
    headers = ["UTC hour"]
    for label, _ in series:
        headers += [
            f"{label}: selected listening time",
            f"{label}: all listening in hour",
            f"{label}: share of all listening",
            f"{label}: unclassified share",
        ]
    rows = []
    for position in range(24):
        row = [series[0][1].hours.iloc[position]["time_of_day"]]
        for _, clock in series:
            hour = clock.hours.iloc[position]
            empty = hour["all_minutes"] == 0
            row += [
                _format_measure(hour["selected_minutes"] * 60000, "time"),
                (
                    _format_measure(hour["all_minutes"] * 60000, "time")
                    if not empty
                    else "No listening"
                ),
                "No listening" if empty else f"{hour['share']:.1%}",
                "No listening" if empty else f"{hour['unclassified_share']:.1%}",
            ]
        rows.append(row)
    return html.Details(
        [
            html.Summary("Exact hourly values (UTC)", style={"color": TEXT_SECONDARY}),
            html.Div(create_ranked_table(headers, rows), style={"overflowX": "auto"}),
        ],
        style={"marginTop": "12px", "minWidth": 0},
    )


def _clock_view(
    records: pd.DataFrame,
    labels: str,
    selection: str,
    main_label: str,
    compare: tuple[str, pd.DataFrame] | None = None,
) -> html.Div:
    """Build the time-of-day profile for the selected period, optionally paired with a year.

    :param records: Included records already filtered to the selected period
    :param labels: Discogs field, either styles or genres
    :param selection: A label name, or ALL_CLASSIFIED
    :param main_label: Name of the selected period, such as 2024
    :param compare: Optional comparison year label and its records, both on the same UTC hours
    :return: Summary, two-panel plot, coverage, exclusion notes and exact hourly values
    """
    muted = {"color": TEXT_SECONDARY}
    if records.empty:
        return html.Div("No included listening in this period.", style=muted)
    clock = build_genre_clock(records, labels, selection)
    name = ALL_CLASSIFIED_LABEL if selection == ALL_CLASSIFIED else selection
    notes = [
        html.P(_exclusion_text(main_label, clock), style=muted),
        html.P(
            "Times are UTC, not your local time; no sleep or waking hours are inferred. "
            "The period selects records by their end dates; an interval can start before the period. "
            "Records with several labels count in full towards each of them, so label profiles overlap; "
            "the all-classified option counts each record once.",
            style=muted,
        ),
    ]
    if clock.all_minutes == 0:
        return html.Div(
            [
                html.P(
                    "No dated included listening in this period, so there is no time-of-day profile.",
                    style=muted,
                ),
                *notes,
            ]
        )
    if clock.classified_minutes == 0:
        return html.Div(
            [
                html.P(
                    "No classified listening in this period, so there is no label to profile.",
                    style=muted,
                ),
                *notes,
            ]
        )
    selected_minutes = float(clock.hours["selected_minutes"].sum())
    if selected_minutes == 0:
        return html.Div(
            [
                html.P(
                    f"No included listening for {name} in this period.", style=muted
                ),
                *notes,
            ]
        )

    series = [(main_label, clock)]
    messages: list[html.P] = []
    if compare is not None:
        compare_label, compare_records = compare
        compare_clock = (
            build_genre_clock(compare_records, labels, selection)
            if not compare_records.empty
            else None
        )
        if compare_clock is None or compare_clock.all_minutes == 0:
            messages.append(
                html.P(
                    f"No dated included listening in {compare_label}, so it is not compared.",
                    style=muted,
                )
            )
        else:
            series.append((compare_label, compare_clock))
            notes.append(
                html.P(_exclusion_text(compare_label, compare_clock), style=muted)
            )

    overall = selected_minutes / clock.all_minutes
    return html.Div(
        [
            html.P(
                f"{name} is {overall:.1%} of all included listening in {main_label}. "
                "Top panel: listening time. Bottom panel: its share of all listening in the same UTC hour, "
                "with unclassified listening in the denominator. Hours with no listening have no point or bar.",
                style={"color": WHITE},
            ),
            *[
                html.P(_coverage_text(label, item), style=muted)
                for label, item in series
            ],
            *messages,
            dcc.Graph(
                figure=_clock_figure(series),
                config={"displayModeBar": False},
                responsive=True,
                style={"width": "100%", "minWidth": 0, "height": "580px"},
            ),
            _clock_table(series),
            *notes,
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
                    [
                        html.Label("Compare with year", htmlFor="genres-compare-year"),
                        dcc.Dropdown(
                            id="genres-compare-year",
                            options=[
                                {"label": str(year), "value": year} for year in years
                            ],
                            value=None,
                            clearable=True,
                            placeholder="No comparison",
                            style={"color": "#111", "maxWidth": "320px"},
                        ),
                    ],
                    id="genres-compare-control",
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
        """Build the initial classification view.

        :return: Genres tab layout
        """
        labels = "genres" if "genreSource" in self._records else "styles"
        clock_options = _clock_choices(self._records, labels)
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
                    value=labels,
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
                html.Div(_ranking(self._records, labels, "time"), id="genres-results"),
                create_section_header("Time of day (UTC)"),
                html.Label("Label to profile", htmlFor="genres-clock-label"),
                dcc.Dropdown(
                    id="genres-clock-label",
                    options=clock_options,
                    value=_clock_default(clock_options),
                    clearable=False,
                    style={"color": "#111", "maxWidth": "420px"},
                ),
                html.Div(
                    _clock_view(
                        self._records,
                        labels,
                        _clock_default(clock_options),
                        "selected period",
                    ),
                    id="genres-clock",
                    style={"marginTop": "16px"},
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
            try:
                records = _select_period(records, period, year, start_date, end_date)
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
            Output("genres-clock-label", "options"),
            Output("genres-clock-label", "value"),
            Input("genres-labels", "value"),
            State("genres-clock-label", "value"),
        )
        def update_clock_options(labels: str, current: str | None) -> tuple:
            options = _clock_choices(self._records, labels)
            values = {option["value"] for option in options}
            keep = current if current in values else _clock_default(options)
            return options, keep

        @app.callback(
            Output("genres-clock", "children"),
            Input("genres-labels", "value"),
            Input("genres-clock-label", "value"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
            Input("genres-compare-year", "value"),
        )
        def update_clock(
            labels: str,
            selection: str | None,
            period: str,
            year: int | None,
            start_date: str | None,
            end_date: str | None,
            compare_year: int | None,
        ) -> html.Div:
            try:
                records = _select_period(
                    self._records, period, year, start_date, end_date
                )
                compare = None
                if (
                    period == "year"
                    and compare_year is not None
                    and compare_year != year
                ):
                    compare = (
                        str(compare_year),
                        _select_period(self._records, "year", compare_year, None, None),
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
            main_label = str(year) if period == "year" else "selected period"
            return _clock_view(
                records, labels, selection or ALL_CLASSIFIED, main_label, compare
            )

        @app.callback(
            Output("genres-year-control", "style"),
            Output("genres-date-control", "style"),
            Output("genres-compare-control", "style"),
            Input("genres-period", "value"),
        )
        def show_date_controls(period: str) -> tuple[dict, dict, dict]:
            return (
                {
                    "display": "block" if period == "year" else "none",
                    "marginTop": "12px",
                },
                {
                    "display": "block" if period == "custom" else "none",
                    "marginTop": "12px",
                },
                {
                    "display": "block" if period == "year" else "none",
                    "marginTop": "12px",
                },
            )
