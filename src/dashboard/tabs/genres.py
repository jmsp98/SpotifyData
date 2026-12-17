"""Rank Discogs classifications against all included listening."""

import pandas as pd
from dash import Input, Output, dcc, html

from src.dashboard.components import create_ranked_table
from src.dashboard.theme import TEXT_SECONDARY, WHITE
from src.pipeline.constants import MIN_PLAY_MS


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
        self._warning = data.get("discogs_warning")
        if self._warning is None and not {"genres", "styles"}.issubset(
            self._records.columns
        ):
            self._warning = "Discogs classification data is not available."

    def get_layout(self) -> html.Div:
        """Build the initial styles view.

        :return: Genres tab layout
        """
        return html.Div(
            [
                html.H2(
                    "Genres",
                    style={"color": WHITE, "marginBottom": "20px", "fontWeight": "700"},
                ),
                html.P("All included listening", style={"color": TEXT_SECONDARY}),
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
            Output("genres-results", "children"),
            Input("genres-labels", "value"),
            Input("genres-measure", "value"),
        )
        def update_ranking(labels: str, measure: str) -> html.Div:
            return _ranking(self._records, labels, measure)
