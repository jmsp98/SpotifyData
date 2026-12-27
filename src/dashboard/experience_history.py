"""History experience slice: monthly totals, peak month, one month's weekday and day
breakdown, and that month's top songs and artists.

Totals use unexpanded pipeline records. A qualifying play is a record whose reported
duration is from MIN_PLAY_MS to MAX_PLAY_MS inclusive. Dates use the UTC record end
timestamp, so weekdays and calendar days are UTC too.

An optional label scope (``labelType``, ``label`` and ``genre``) narrows totals to
qualifying plays whose unexpanded record carries the label, using the same label rules
as the Taste view. Standard year choices stay unfiltered; a Taste hand-off can
also open a year with only short listens for the label.
"""

import calendar
import re
from collections.abc import Mapping

import numpy as np
import pandas as pd

from src.dashboard.experience_taste import LABEL_TYPES, selection_mask
from src.dashboard.genre_clock import ALL_CLASSIFIED, label_options
from src.pipeline.constants import MAX_PLAY_MS, MIN_PLAY_MS

TOP_LIMIT = 10
ALL_TIME = "all"
DEFAULT_LABEL_TYPE = "genres"
MS_PER_MINUTE = 60_000
MS_PER_SECOND = 1_000
_YEAR_PATTERN = re.compile(r"\d{4}")
_MONTH_PATTERN = re.compile(r"\d{1,2}")
_DATED_COLUMNS = {
    "ms": "int64",
    "artistName": "object",
    "trackName": "object",
    "year": "int64",
    "month": "int64",
    "day": "int64",
    "weekday": "int64",
    "qualifies": "bool",
    "inScope": "bool",
}


def history(data: dict, params: Mapping[str, str]) -> dict:
    """Build the History response for all time, one year, or one month within a year.

    ``year=all`` returns the all-time view: an annual series covering every year from the
    first to the last observed year (empty years included as zero) and the busiest year.
    Month, songs, artists, weekdays and days are not part of that view. Blank or absent
    ``year`` keeps the original behaviour and selects the latest observed year. Absent
    ``month`` selects that year's peak positive month, or none when the year has no
    listening. Songs, artists, weekdays and days are scoped to the selected month only.
    Weekdays and days are empty when no month is selected.

    An optional label scope applies when ``label`` or ``genre`` is given. ``labelType``
    is ``genres`` (default) or ``styles``, ``label`` defaults to all classified listening,
    and ``genre`` (a parent genre) is only accepted with ``styles``. The scope narrows
    every total, but ``years`` still lists the unfiltered observed years. A year with no
    scoped qualifying plays returns an empty view when it is observed or has scoped dated
    records.

    :param data: Pipeline outputs; ``records`` is the unexpanded records frame
    :param params: Optional ``year`` (four digits, or ``all``), ``month`` (1 to 12),
        ``labelType``, ``label`` and ``genre`` as text
    :return: Dictionary with years, year, month, selectedMonth (``YYYY-MM`` or None),
        allTime, peakMonth, months, annual, busiestYear, rules, weekdays, days, songs,
        artists and scope (the label scope, or None when unfiltered)
    :raises ValueError: If a parameter is malformed, out of range, names an unobserved year,
        or names a label or genre absent from the included records
    """
    year_text = _clean_text(params.get("year"))
    month_text = _clean_text(params.get("month"))
    records = data.get("records")
    scope_mask, scope = _label_scope(records, params)
    if year_text is not None and year_text.lower() == ALL_TIME:
        return _all_time(records, scope_mask, scope)
    requested_year = _parse_int(year_text, _YEAR_PATTERN, "year")
    requested_month = _parse_int(month_text, _MONTH_PATTERN, "month")
    if requested_month is not None and not 1 <= requested_month <= 12:
        raise ValueError("month must be between 1 and 12")

    dated = _dated_records(records, scope_mask)
    plays = dated.loc[dated["qualifies"]]
    years = _sorted_years(plays)
    if requested_year is None:
        if not years:
            return _empty_response(scope)
        requested_year = years[-1]
    elif requested_year not in _selectable_years(years, dated, scope):
        raise ValueError(f"no listening recorded for year {requested_year}")

    scoped = plays.loc[plays["inScope"]]
    year_plays = scoped.loc[scoped["year"] == requested_year]
    months = _month_totals(year_plays)
    peak = _peak_month(months)
    month = requested_month if requested_month is not None else peak
    scope_plays = (
        year_plays.loc[year_plays["month"] == month] if month else year_plays.iloc[0:0]
    )
    return {
        "years": years,
        "year": requested_year,
        "month": month,
        "selectedMonth": _year_month(requested_year, month),
        "allTime": False,
        "peakMonth": peak,
        "months": months,
        "annual": [],
        "busiestYear": None,
        "rules": _rules(),
        "weekdays": _weekday_totals(scope_plays) if month else [],
        "days": _day_totals(scope_plays, requested_year, month) if month else [],
        "songs": _top_songs(scope_plays),
        "artists": _top_artists(scope_plays),
        "scope": scope,
    }


def _all_time(
    records: pd.DataFrame | None,
    scope_mask: pd.Series | None,
    scope: dict | None,
) -> dict:
    """Build the all-time response: annual series over the observed span and busiest year.

    :param records: Unexpanded pipeline records, or None when absent
    :param scope_mask: Label mask aligned with records, or None when unfiltered
    :param scope: Label scope to echo in the response, or None when unfiltered
    :return: Response with ``allTime`` true, ``annual`` entries for every year from the
        first to the last observed year, and ``busiestYear``
    """
    dated = _dated_records(records, scope_mask)
    plays = dated.loc[dated["qualifies"]]
    observed = _sorted_years(plays)
    if not observed:
        return _empty_response(scope)
    scoped = plays.loc[plays["inScope"]]
    annual = _annual_totals(scoped, range(observed[0], observed[-1] + 1))
    busiest = _busiest_year(annual)
    for entry in annual:
        entry["busiest"] = entry["year"] == busiest
    return {
        "years": observed,
        "year": None,
        "month": None,
        "selectedMonth": None,
        "allTime": True,
        "peakMonth": None,
        "months": [],
        "annual": annual,
        "busiestYear": busiest,
        "rules": _rules(),
        "weekdays": [],
        "days": [],
        "songs": [],
        "artists": [],
        "scope": scope,
    }


def _annual_totals(plays: pd.DataFrame, span: range) -> list[dict]:
    """Summarise qualifying plays into one entry per year, zero-filled across the span.

    :param plays: Qualifying plays
    :param span: Every year to report, in output order
    :return: One dictionary per year with ``year``, ``minutes``, ``plays`` and ``busiest``
        (False until the caller marks the busiest year)
    """
    totals = _sum_by(plays, "year", span)
    return [
        {
            "year": year,
            "minutes": _minutes(ms),
            "plays": count,
            "busiest": False,
        }
        for year, (ms, count) in totals.items()
    ]


def _busiest_year(annual: list[dict]) -> int | None:
    """Pick the year with the most listening minutes, earliest year on ties.

    :param annual: Entries from ``_annual_totals``
    :return: Year, or None when no year has listening
    """
    positive = [entry for entry in annual if entry["plays"] > 0]
    if not positive:
        return None
    best = max(positive, key=lambda entry: (entry["minutes"], -entry["year"]))
    return int(best["year"])


def _year_month(year: int, month: int | None) -> str | None:
    """Format a year and optional month as ``YYYY-MM``.

    :param year: Four-digit year
    :param month: Month number, or None when no month is selected
    :return: ``YYYY-MM`` text, or None when no month is selected
    """
    if month is None:
        return None
    return f"{year:04d}-{month:02d}"


def _clean_text(value: str | None) -> str | None:
    """Strip a query value, treating blank text as absent.

    :param value: Raw parameter text, or None when the parameter is omitted
    :return: Stripped text, or None when absent or blank
    """
    if value is None:
        return None
    stripped = str(value).strip()
    return stripped or None


def _parse_int(text: str | None, pattern: re.Pattern[str], name: str) -> int | None:
    """Parse a digits-only parameter.

    :param text: Stripped parameter text, or None when omitted
    :param pattern: Full-match pattern the text must satisfy
    :param name: Parameter name used in error messages
    :return: Parsed integer, or None when omitted
    :raises ValueError: If the text is not a whole number of the expected form
    """
    if text is None:
        return None
    if not pattern.fullmatch(text):
        raise ValueError(f"{name} must be a whole number, got {text!r}")
    return int(text)


def _label_scope(
    records: pd.DataFrame | None, params: Mapping[str, str]
) -> tuple[pd.Series | None, dict | None]:
    """Build the optional label scope using the Taste label rules.

    The scope is inactive unless ``label`` or ``genre`` is given. A ``genre`` parent is
    only accepted with ``labelType`` styles, and it narrows the same unexpanded records.

    :param records: Unexpanded pipeline records, or None when absent
    :param params: Query parameters
    :return: Mask aligned with records and the echoed scope, or (None, None) when unfiltered
    :raises ValueError: If labelType is unknown, genre is misused, or a label or genre is
        absent from the included records
    """
    label_type = _clean_text(params.get("labelType")) or DEFAULT_LABEL_TYPE
    if label_type not in LABEL_TYPES:
        raise ValueError(f"labelType must be one of: {', '.join(LABEL_TYPES)}")
    label = _clean_text(params.get("label"))
    genre = _clean_text(params.get("genre"))
    if label is None and genre is None:
        return None, None
    if genre is not None and label_type != "styles":
        raise ValueError("genre can only be used with labelType styles")
    frame = records if records is not None else pd.DataFrame()
    selected_label = label or ALL_CLASSIFIED
    if selected_label != ALL_CLASSIFIED and selected_label not in label_options(
        frame, label_type
    ):
        raise ValueError("label is not present in the included records")
    if genre is not None and genre not in label_options(frame, "genres"):
        raise ValueError("genre is not present in the included records")
    mask = selection_mask(frame, label_type, selected_label, genre)
    scope = {"labelType": label_type, "label": label, "genre": genre}
    return mask, scope


def _dated_records(
    records: pd.DataFrame | None, scope_mask: pd.Series | None
) -> pd.DataFrame:
    """Keep records with a valid UTC end timestamp and flag qualifying and in-scope plays.

    Scoped short listens are kept to recognise years offered by Taste. Qualifying
    means a duration from MIN_PLAY_MS to MAX_PLAY_MS inclusive.

    :param records: Unexpanded pipeline records, or None when absent
    :param scope_mask: Label mask aligned with records, or None when unfiltered
    :return: Frame with ``ms``, ``artistName``, ``trackName``, ``year``, ``month``, ``day``,
        ``weekday`` (0 for Monday), ``qualifies`` and ``inScope`` columns
    """
    if records is None or records.empty:
        return _empty_dated()
    timestamps = pd.to_datetime(
        (
            records["timestamp"]
            if "timestamp" in records.columns
            else pd.Series(None, index=records.index, dtype="object")
        ),
        utc=True,
        format="mixed",
        errors="coerce",
    )
    durations = pd.to_numeric(records["msPlayed"], errors="coerce")
    finite = pd.Series(
        np.isfinite(durations.to_numpy(dtype=float)), index=records.index
    )
    dated = timestamps.notna()
    qualifies = dated & durations.ge(MIN_PLAY_MS) & durations.le(MAX_PLAY_MS) & finite
    in_scope = (
        pd.Series(True, index=records.index) if scope_mask is None else scope_mask
    )
    keep = qualifies
    if scope_mask is not None:
        keep = keep | (
            dated & finite & in_scope & durations.gt(0) & durations.lt(MIN_PLAY_MS)
        )
    kept = records.loc[keep]
    ends = timestamps.loc[keep]
    ms = durations.loc[keep]
    return pd.DataFrame(
        {
            "ms": ms.astype("int64").to_numpy(),
            "artistName": _text_column(kept, "artistName"),
            "trackName": _text_column(kept, "trackName"),
            "year": ends.dt.year.astype("int64").to_numpy(),
            "month": ends.dt.month.astype("int64").to_numpy(),
            "day": ends.dt.day.astype("int64").to_numpy(),
            "weekday": ends.dt.day_of_week.astype("int64").to_numpy(),
            "qualifies": qualifies.loc[keep].to_numpy(dtype=bool),
            "inScope": in_scope.loc[keep].to_numpy(dtype=bool),
        }
    )


def _empty_dated() -> pd.DataFrame:
    """Return an empty dated-records frame with the expected column types.

    :return: Zero-row frame with the columns from ``_DATED_COLUMNS``
    """
    return pd.DataFrame(
        {column: pd.Series(dtype=dtype) for column, dtype in _DATED_COLUMNS.items()}
    )


def _sorted_years(plays: pd.DataFrame) -> list[int]:
    """List the distinct years present in a frame, oldest first.

    :param plays: Frame with a ``year`` column
    :return: Sorted list of years
    """
    return sorted({int(value) for value in plays["year"].unique()})


def _selectable_years(
    years: list[int], dated: pd.DataFrame, scope: dict | None
) -> set[int]:
    """Years a request may name: observed years, plus scoped dated years under a filter.

    :param years: Unfiltered observed years
    :param dated: Dated records with ``year`` and ``inScope`` columns
    :param scope: Label scope, or None when unfiltered
    :return: Set of years accepted for an explicit ``year`` parameter
    """
    selectable = set(years)
    if scope is not None:
        selectable |= {int(value) for value in dated.loc[dated["inScope"], "year"]}
    return selectable


def _text_column(records: pd.DataFrame, column: str) -> list[str]:
    """Return a stripped text column, with blanks for missing or non-text values.

    :param records: Kept records
    :param column: Column name
    :return: One string per record, in row order
    """
    if column not in records.columns:
        return [""] * len(records)
    return [
        value.strip() if isinstance(value, str) else ""
        for value in records[column].tolist()
    ]


def _month_totals(year_plays: pd.DataFrame) -> list[dict]:
    """Summarise a year's qualifying plays into twelve month entries.

    :param year_plays: Qualifying plays within one year
    :return: Twelve dictionaries with ``month``, ``minutes`` and ``plays``
    """
    totals = {month: [0, 0] for month in range(1, 13)}
    for month, ms in zip(year_plays["month"].tolist(), year_plays["ms"].tolist()):
        totals[int(month)][0] += int(ms)
        totals[int(month)][1] += 1
    return [
        {"month": month, "minutes": _minutes(ms), "plays": count}
        for month, (ms, count) in totals.items()
    ]


def _rules() -> dict:
    """Describe the qualifying-play window used for every total in this response.

    :return: Dictionary with whole-number ``minPlaySeconds`` and ``maxPlayMinutes``
    """
    return {
        "minPlaySeconds": MIN_PLAY_MS // MS_PER_SECOND,
        "maxPlayMinutes": MAX_PLAY_MS // MS_PER_MINUTE,
    }


def _weekday_totals(scope: pd.DataFrame) -> list[dict]:
    """Summarise the selected month's plays by UTC weekday, Monday first.

    :param scope: Qualifying plays in the selected month
    :return: Seven dictionaries with ``weekday`` (0 for Monday), ``minutes`` and ``plays``
    """
    totals = _sum_by(scope, "weekday", range(7))
    return [
        {"weekday": weekday, "minutes": _minutes(ms), "plays": plays}
        for weekday, (ms, plays) in totals.items()
    ]


def _day_totals(scope: pd.DataFrame, year: int, month: int) -> list[dict]:
    """List every UTC calendar day of the selected month, including zero-play days.

    :param scope: Qualifying plays in the selected month
    :param year: Four-digit year of the selected month
    :param month: Month number from 1 to 12
    :return: One dictionary per day with ``day``, ``date`` (ISO text), ``minutes`` and ``plays``
    """
    days_in_month = calendar.monthrange(year, month)[1]
    totals = _sum_by(scope, "day", range(1, days_in_month + 1))
    return [
        {
            "day": day,
            "date": f"{year:04d}-{month:02d}-{day:02d}",
            "minutes": _minutes(ms),
            "plays": plays,
        }
        for day, (ms, plays) in totals.items()
    ]


def _sum_by(
    scope: pd.DataFrame, column: str, keys: range
) -> dict[int, tuple[int, int]]:
    """Sum milliseconds and plays for each expected key, zero-filled.

    :param scope: Qualifying plays
    :param column: Integer column to group by
    :param keys: Every expected key, in output order
    :return: Mapping from key to (milliseconds, plays)
    """
    totals = {key: [0, 0] for key in keys}
    for key, ms in zip(scope[column].tolist(), scope["ms"].tolist()):
        totals[int(key)][0] += int(ms)
        totals[int(key)][1] += 1
    return {key: (ms, count) for key, (ms, count) in totals.items()}


def _peak_month(months: list[dict]) -> int | None:
    """Pick the month with the most listening, earliest month on ties.

    :param months: Month entries from ``_month_totals``
    :return: Month number, or None when no month has listening
    """
    positive = [entry for entry in months if entry["plays"] > 0]
    if not positive:
        return None
    best = max(positive, key=lambda entry: (entry["minutes"], -entry["month"]))
    return int(best["month"])


def _top_songs(scope: pd.DataFrame) -> list[dict]:
    """Rank songs (artist and title pairs) in the selected month.

    :param scope: Qualifying plays in the selected month
    :return: Up to TOP_LIMIT song entries with kind, artist, track, minutes and plays
    """
    rows = _aggregate(scope, ["artistName", "trackName"])
    return [
        {
            "kind": "song",
            "artist": artist,
            "track": track,
            "minutes": _minutes(ms),
            "plays": plays,
        }
        for artist, track, ms, plays in rows[:TOP_LIMIT]
    ]


def _top_artists(scope: pd.DataFrame) -> list[dict]:
    """Rank artists in the selected month.

    :param scope: Qualifying plays in the selected month
    :return: Up to TOP_LIMIT artist entries with kind, artist, minutes and plays
    """
    rows = _aggregate(scope, ["artistName"])
    return [
        {"kind": "artist", "artist": artist, "minutes": _minutes(ms), "plays": plays}
        for artist, ms, plays in rows[:TOP_LIMIT]
    ]


def _aggregate(scope: pd.DataFrame, keys: list[str]) -> list[tuple]:
    """Sum milliseconds and plays per key and sort deterministically.

    :param scope: Qualifying plays
    :param keys: Grouping columns, either artist or artist and track
    :return: Tuples of key values, total milliseconds and plays, most minutes first
    """
    totals: dict[tuple, list[int]] = {}
    for row in scope.itertuples(index=False):
        values = {"artistName": row.artistName, "trackName": row.trackName}
        key = tuple(values[name] for name in keys)
        entry = totals.setdefault(key, [0, 0])
        entry[0] += int(row.ms)
        entry[1] += 1
    ordered = sorted(
        totals.items(), key=lambda item: (-item[1][0], -item[1][1], item[0])
    )
    return [(*key, ms, plays) for key, (ms, plays) in ordered]


def _minutes(ms: int) -> float:
    """Convert milliseconds to minutes rounded to two decimal places.

    :param ms: Total milliseconds
    :return: Minutes as a float
    """
    return round(ms / MS_PER_MINUTE, 2)


def _empty_response(scope: dict | None = None) -> dict:
    """Return the response shape used when no qualifying listening exists.

    :param scope: Label scope to echo, or None when unfiltered
    :return: Response with no years, no selected month and empty lists
    """
    months = [{"month": month, "minutes": 0.0, "plays": 0} for month in range(1, 13)]
    return {
        "years": [],
        "year": None,
        "month": None,
        "selectedMonth": None,
        "allTime": False,
        "peakMonth": None,
        "months": months,
        "annual": [],
        "busiestYear": None,
        "rules": _rules(),
        "weekdays": [],
        "days": [],
        "songs": [],
        "artists": [],
        "scope": scope,
    }
