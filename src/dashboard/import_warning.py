"""Privacy-limited imported history overlap diagnostics."""

import pandas as pd
from dash import html


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _file_numbers(value: object, minimum: int) -> bool:
    return (
        isinstance(value, list)
        and len(value) >= minimum
        and all(_count(number) and number > 0 for number in value)
        and len(set(value)) == len(value)
    )


def _utc(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        timestamp = pd.Timestamp(value)
        if pd.isna(timestamp) or timestamp.tzinfo is None:
            return None
        timestamp = timestamp.tz_convert("UTC")
        fraction = f"{timestamp.microsecond:06d}{timestamp.nanosecond:03d}".rstrip("0")
        seconds = timestamp.strftime("%B %Y %H:%M:%S")
        return f"{timestamp.day} {seconds}{'.' + fraction if fraction else ''} UTC"
    except (ValueError, TypeError, OverflowError):
        return None


def has_identical_files(summary: object) -> bool:
    """Return whether the summary contains a valid identical-file group.

    :param summary: Privacy-limited import overlap summary, if available
    :return: Whether an identical-file notice can be shown
    """
    return (
        isinstance(summary, dict)
        and all(
            isinstance(summary.get(key), list)
            for key in ("files", "identical_groups", "overlapping_pairs")
        )
        and any(_file_numbers(group, 2) for group in summary["identical_groups"])
    )


def import_warning(summary: object) -> html.Section | None:
    """Render aggregate overlap findings, without exposing raw source details.

    :param summary: Privacy-limited import overlap summary, if available
    :return: Warning component, or None when no findings are available
    """
    if not isinstance(summary, dict) or not all(
        isinstance(summary.get(key), list)
        for key in ("files", "identical_groups", "overlapping_pairs")
    ):
        return None

    identical = []
    for group in summary["identical_groups"]:
        if _file_numbers(group, 2):
            identical.append(html.Li(", ".join(f"File {number}" for number in group)))

    overlaps = []
    for pair in summary["overlapping_pairs"]:
        if not isinstance(pair, dict) or not _file_numbers(pair.get("files"), 2):
            continue
        numbers = pair["files"]
        if len(numbers) != 2 or not _count(pair.get("candidate_rows")):
            continue
        start, end = _utc(pair.get("start_utc")), _utc(pair.get("end_utc"))
        if start is None or end is None:
            continue
        count = pair["candidate_rows"]
        intersection = start if start == end else f"{start} to {end} (inclusive)"
        overlaps.append(
            html.Li(
                f"File {numbers[0]} and File {numbers[1]}: {intersection}; "
                f"{count:,} {'record' if count == 1 else 'records'} with matching details."
                + (" Zero matches do not rule out overlap." if count == 0 else "")
            )
        )

    unassessed = []
    for item in summary["files"]:
        if not isinstance(item, dict):
            continue
        number = item.get("file")
        rows = item.get("unassessed_rows")
        dates = item.get("unparseable_timestamps")
        if not all(_count(value) for value in (number, rows, dates)) or number == 0:
            continue
        if rows or dates:
            unassessed.append(
                html.Li(
                    f"File {number}: {rows:,} records could not be compared, "
                    f"including {dates:,} missing or unparseable "
                    f"{'timestamp' if dates == 1 else 'timestamps'}."
                )
            )

    if not (identical or overlaps or unassessed):
        return None

    details = []
    if identical:
        details.extend([html.H3("Identical files"), html.Ul(identical)])
    if overlaps:
        details.extend([html.H3("Overlapping date ranges"), html.Ul(overlaps)])
    if unassessed:
        details.extend(
            [html.H3("Records that could not be compared"), html.Ul(unassessed)]
        )

    return html.Section(
        [
            html.H2(
                "Check your imported history",
                id="import-overlap-heading",
                className="h4",
            ),
            html.P(
                "With two or more imported files, the dashboard checks for overlap "
                "and counts records it cannot compare, including missing or unparseable timestamps. "
                "Known podcast and audiobook records without a song are excluded from these counts; "
                "dated records of all kinds contribute to file date ranges. "
                "It does not perform these checks for a single file. "
                "Some files may overlap, or some records could not be compared. "
                "All imported rows are retained; the usual listening-statistics filters still apply. "
                "Overlapping exports can count the same listening more than once."
            ),
            *details,
            html.P(
                "Records with matching details have the same time, artist, song and duration. "
                "They are not proof of duplicates: genuine repeated listening can match too. "
                "Each count compares only the two files named beside it, not distinct listening "
                "events; do not add counts together. Records without a usable time, artist, "
                "song or duration cannot be compared. Missing or unparseable timestamps "
                "also limit date-range comparisons."
            ),
            html.P(
                "This summary describes the processed import and may come from the cache; "
                "it is not a live check of your files. Relaunch after making changes. "
                "File numbers refer to the imported files named like "
                "Streaming_History_Audio_*.json, ordered by their names at import, "
                "starting with File 1. This computer ordering can differ from Finder's "
                "order, including for numbers and capital letters, and "
                "files may have changed since that import; the numbers alone cannot safely "
                "identify a file. Check your exports and their contents locally before "
                "deciding what to keep."
            ),
            html.P(
                "Stop the dashboard before changing files. Make a private backup, then move "
                "unneeded files out of the history folder and relaunch. Check that you keep "
                "all the history you need: a newer export may not include older history."
            ),
        ],
        id="import-overlap-warning",
        style={"overflowWrap": "anywhere"},
        **{"aria-labelledby": "import-overlap-heading"},
    )
