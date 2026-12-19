"""All-time history boundaries and limitations, using existing pipeline outputs."""

import pandas as pd
from dash import html

from src.dashboard.theme import CARD_BG, CARD_BORDER, TEXT_SECONDARY, WHITE


def history_coverage(data: dict) -> html.Section:
    """Describe the imported history without assuming its dates are complete.

    :param data: All-time pipeline outputs
    :return: Accessible history summary
    """
    records = data.get("records")
    plays = data.get("valid_plays")
    overlong = data.get("overlong_records")
    unknown = data.get("unknown_duration_timestamps")

    def count(frame: object, singular: str, plural: str) -> str:
        if not isinstance(frame, pd.DataFrame):
            return f"{plural.capitalize()}: not available"
        n = len(frame)
        return f"{n:,} {singular if n == 1 else plural}"

    if isinstance(records, pd.DataFrame) and "timestamp" in records:
        dates = pd.to_datetime(
            records["timestamp"], format="mixed", utc=True, errors="coerce"
        ).dropna()
        if dates.empty:
            span = "No usable observed dates in included records."
        else:

            def format_date(date: pd.Timestamp) -> str:
                return f"{date.day} {date.strftime('%B %Y')}"

            span = f"Observed end dates (UTC): {format_date(dates.min())} to {format_date(dates.max())}."
    else:
        span = "Observed end dates: not available."

    if isinstance(unknown, pd.DataFrame) and "timestamp" in unknown:
        undated = (
            pd.to_datetime(
                unknown["timestamp"], format="mixed", utc=True, errors="coerce"
            )
            .isna()
            .sum()
        )
        undated_text = (
            f"Among music records with a song and artist, {undated:,} undated "
            f"{'record is' if undated == 1 else 'records are'} excluded "
            "from listening statistics. This count is part of the unknown-duration count, "
            "not an additional exclusion."
        )
    else:
        undated_text = "Undated records: not available."

    return html.Section(
        [
            html.H2(
                "Imported history and limitations",
                style={"color": WHITE, "fontSize": "22px"},
            ),
            html.P(span),
            html.P(
                "When available, the earliest and latest usable end dates may differ from the dates of the full export. "
                "An observed span does not prove complete coverage, even for calendar years between its boundaries. "
                "A period extending beyond observed dates has only a partial observed span. "
                "Rankings and comparisons reflect only the imported history."
            ),
            html.Ul(
                [
                    html.Li(
                        f"{count(records, 'included record', 'included records')}; {count(plays, 'play', 'plays')}."
                    ),
                    html.Li(
                        f"{count(overlong, 'overlong record', 'overlong records')}. "
                        "Overlong records are excluded: their validated duration is strictly longer than one hour."
                    ),
                    html.Li(
                        f"{count(unknown, 'record with unknown duration', 'records with unknown duration')}. "
                        "These records are excluded when duration or timestamp is missing or invalid."
                    ),
                    html.Li(undated_text),
                ]
            ),
            html.P(
                "A record is one music stream. Included records have a usable timestamp and validated duration "
                "of at most one hour. A play is an included record of at least 30 seconds; "
                "a skip is shorter than 30 seconds, regardless of the export's skipped flag. "
                "Listening time includes skips."
            ),
            html.P(
                "Podcast and audiobook records without a song, and video, are excluded from this dashboard. "
                "Records missing a song or artist "
                "are not included. Counts for these discarded records are not available."
            ),
        ],
        id="history-coverage",
        style={
            "backgroundColor": CARD_BG,
            "border": f"1px solid {CARD_BORDER}",
            "borderRadius": "10px",
            "color": TEXT_SECONDARY,
            "padding": "20px",
            "marginBottom": "24px",
            "textAlign": "left",
            "overflowWrap": "anywhere",
        },
    )
