"""Render one observed album's selected-period profile."""

import json
from decimal import Decimal, localcontext

import pandas as pd
from dash import html

from src.dashboard.components import create_ranked_table, create_section_header
from src.dashboard.theme import TEXT_SECONDARY
from src.pipeline.album_runs import calculate_album_runs
from src.pipeline.constants import MIN_PLAY_MS


def _sum_milliseconds(values: pd.Series) -> Decimal:
    """Sum validated durations without discarding fractional milliseconds.

    :param values: Validated record durations in milliseconds
    :return: Exact sum of their decimal representations
    """
    durations = [Decimal(str(value)) for value in values]
    fractional_digits = max(
        (max(0, -value.as_tuple().exponent) for value in durations), default=0
    )
    with localcontext() as context:
        context.prec = max(
            28, len(str(3_600_000 * len(durations))) + fractional_digits + 2
        )
        return sum(durations, Decimal(0))


def _listening_time(total: Decimal) -> str:
    """Format included milliseconds without rounding or scientific notation.

    :param total: Sum of record durations in milliseconds
    :return: Hours, minutes and seconds, retaining fractional seconds
    """
    with localcontext() as context:
        context.prec = max(
            28, len(total.as_tuple().digits) + abs(total.as_tuple().exponent) + 4
        )
        hours, remainder = divmod(total, Decimal(3_600_000))
        minutes, remainder = divmod(remainder, Decimal(60_000))
        seconds = format(remainder / 1000, "f")
    if "." in seconds:
        seconds = seconds.rstrip("0").rstrip(".")
    parts = []
    if hours:
        parts.append(f"{int(hours):,} {'hour' if hours == 1 else 'hours'}")
    if minutes or hours:
        parts.append(f"{int(minutes)} {'minute' if minutes == 1 else 'minutes'}")
    parts.append(f"{seconds} {'second' if seconds == '1' else 'seconds'}")
    return " ".join(parts)


def render_album_profile(data: dict, value: str) -> html.Div:
    """Render the validated album identity against selected-period data.

    :param data: Pipeline output for the shared period
    :param value: Validated JSON-encoded album and artist pair
    :return: Profile with observed tracks and monthly listening history
    """
    album, artist = json.loads(value)
    all_records = data["records"]
    records = all_records[
        (all_records["albumName"] == album) & (all_records["artistName"] == artist)
    ]
    heading = html.H3(
        f"{album} - {artist}",
        id="album-profile-heading",
        tabIndex=-1,
        **{"data-album-key": value},
    )
    note = html.P(
        "Only tracks observed in included imported records are shown; this is not a complete tracklist. "
        "A play is an included record of at least 30 seconds; listening time includes skips. "
        "Records with unknown duration, invalid timestamps or over one hour are excluded. "
        "Dates are UTC record-end dates; imported history may be incomplete.",
        style={"color": TEXT_SECONDARY},
    )
    if records.empty:
        return html.Div(
            [
                heading,
                note,
                html.P("No included records for this album in the selected period."),
            ]
        )
    plays = records[records["msPlayed"] >= MIN_PLAY_MS]
    totals = html.P(
        f"{len(plays):,} plays | {_listening_time(_sum_milliseconds(records['msPlayed']))} listening time"
    )
    tracks = records.assign(trackName=records["trackName"].fillna("Unnamed track"))
    grouped = (
        tracks.groupby("trackName", dropna=False)
        .agg(
            duration=("msPlayed", _sum_milliseconds),
            plays=("msPlayed", lambda values: int((values >= MIN_PLAY_MS).sum())),
        )
        .sort_values(["plays", "duration"], ascending=False)
    )
    track_rows = [
        [str(i), str(name), str(int(row.plays)), _listening_time(row.duration)]
        for i, (name, row) in enumerate(grouped.iterrows(), 1)
    ]
    dated = records.assign(
        month=pd.to_datetime(
            records["timestamp"], utc=True, errors="coerce"
        ).dt.strftime("%Y-%m")
    )
    history = dated.groupby("month").agg(
        duration=("msPlayed", _sum_milliseconds),
        plays=("msPlayed", lambda values: int((values >= MIN_PLAY_MS).sum())),
    )
    history_rows = [
        [
            str(i),
            pd.Timestamp(f"{month}-01").strftime("%B %Y"),
            str(int(row.plays)),
            _listening_time(row.duration),
        ]
        for i, (month, row) in enumerate(history.iterrows(), 1)
    ]
    runs = calculate_album_runs(all_records)
    runs = runs[(runs["albumName"] == album) & (runs["artistName"] == artist)]
    run_rows = [
        [
            str(i),
            row.first_end.strftime("%d %B %Y %H:%M:%S UTC"),
            row.last_end.strftime("%d %B %Y %H:%M:%S UTC"),
            str(len(row.tracks)),
            ", ".join(row.tracks),
        ]
        for i, row in enumerate(runs.iloc[::-1].head(20).itertuples(), 1)
    ]
    returns = max(len(runs) - 1, 0)
    return html.Div(
        [
            heading,
            note,
            totals,
            create_section_header("Observed tracks in selected period"),
            create_ranked_table(
                ["#", "Observed track", "Plays", "Listening time"], track_rows
            ),
            create_section_header("Observed album runs in selected period"),
            html.P(
                f"{len(runs):,} observed {'run' if len(runs) == 1 else 'runs'} "
                f"({returns:,} {'return' if returns == 1 else 'returns'} after the first in this period)."
            ),
            html.P(
                "A run has at least three different observed track names from the same album and artist. "
                "Only plays of at least 30 seconds determine which plays are adjacent; shorter records "
                "are ignored and do not interrupt a run. An adjacent qualifying play from a different album "
                "or artist breaks the run. The gap is the next play's estimated start (end minus duration) "
                "minus the previous play's end, and must be no more than 30 minutes. "
                "Qualifying plays with missing album or artist break a run; unnamed tracks do not count towards the three. "
                "Equal end times follow included-record order. Unlike sessions, runs compare adjacent "
                "qualifying plays. These are not necessarily complete or in-order album listens.",
                style={"color": TEXT_SECONDARY},
            ),
            html.P(
                "Runs use only included records ending in the selected UTC period and can be truncated at its edges. "
                "Records with invalid timestamps or durations and overlong records are excluded before "
                "runs are calculated and cannot establish play order. Missing or excluded history, "
                "overlapping records and estimated starts can affect the results. "
                "At most the 20 most recent runs are shown; the count includes all runs in the period.",
                style={"color": TEXT_SECONDARY},
            ),
            (
                create_ranked_table(
                    [
                        "#",
                        "First play end",
                        "Last play end",
                        "Distinct tracks",
                        "Observed tracks",
                    ],
                    run_rows,
                )
                if run_rows
                else html.P(
                    "No observed album runs in this period. Short records and fewer than three distinct qualifying tracks cannot form a run."
                )
            ),
            create_section_header("Listening history by UTC month"),
            (
                create_ranked_table(
                    ["#", "UTC month", "Plays", "Listening time"], history_rows
                )
                if history_rows
                else html.P("No dated history available.")
            ),
        ]
    )
