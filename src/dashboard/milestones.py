"""Presentation of cumulative imported-history milestones."""

import pandas as pd
from dash import html

from src.dashboard.components import create_section_header
from src.dashboard.theme import TEXT_SECONDARY
from src.pipeline.milestones import calculate_milestones


def milestone_section(
    all_records: pd.DataFrame, selected_records: pd.DataFrame | None
) -> html.Div:
    """Display full-history crossings occurring on selected UTC record-end dates.

    :param all_records: Full included, unexpanded records
    :param selected_records: Selected records, or None for all history
    :return: Milestone section
    """
    available = {"timestamp", "msPlayed"}.issubset(all_records.columns)
    milestones = calculate_milestones(all_records)
    if selected_records is not None and not milestones.empty:
        dates = pd.to_datetime(
            selected_records["timestamp"], utc=True, format="mixed", errors="coerce"
        ).dt.date
        milestones = milestones[milestones["timestamp"].dt.date.isin(dates)]
    items = []
    for row in milestones.itertuples(index=False):
        unit = (
            ("play" if row.threshold == 1 else "plays")
            if row.measure == "plays"
            else ("hour" if row.threshold == 1 else "hours") + " listening time"
        )
        items.append(
            html.Li(
                f"{row.threshold:,} {unit} - {row.timestamp.strftime('%d %B %Y')} UTC"
            )
        )
    if not available:
        result = html.P("Milestone dates or durations are unavailable.")
    elif items:
        result = html.Ul(items)
    else:
        result = html.P("No milestones crossed in this period.")
    return html.Div(
        [
            create_section_header("Imported History Milestones"),
            html.P(
                "Thresholds of 1, 10, 100 and so on are counted from dated, included imported history. Counters start with the first eligible imported record and do not reset for the selected period; only crossings on selected UTC record-end dates are shown. Dates are UTC, not necessarily your local dates.",
                style={"color": TEXT_SECONDARY},
            ),
            html.P(
                "Plays are records of at least 30 seconds; listening time includes skips. Records sharing an end timestamp are counted together. Unknown or invalid durations, undated records and overlong records are excluded. Missing history, duplicate records and excluded content can change these crossings; they are not lifetime milestones.",
                style={"color": TEXT_SECONDARY},
            ),
            result,
        ],
        id="overview-milestones",
    )
