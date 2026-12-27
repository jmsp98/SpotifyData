"""History experience slice: monthly totals, peak month, one month's weekday and day
breakdown, and that month's top songs and artists.

Totals use unexpanded pipeline records. A qualifying play is a record whose reported
duration is from MIN_PLAY_MS to MAX_PLAY_MS inclusive. Dates use the UTC record end
timestamp, so weekdays and calendar days are UTC too.
"""

import calendar
import re
from collections.abc import Mapping

import numpy as np
import pandas as pd

from src.pipeline.constants import MAX_PLAY_MS, MIN_PLAY_MS

TOP_LIMIT = 10
ALL_TIME = "all"
MS_PER_MINUTE = 60_000
MS_PER_SECOND = 1_000
_YEAR_PATTERN = re.compile(r"\d{4}")
_MONTH_PATTERN = re.compile(r"\d{1,2}")
_PLAY_COLUMNS = [
    "ms",
    "artistName",
    "trackName",
    "year",
    "month",
    "day",
    "weekday",
]


def history(data: dict, params: Mapping[str, str]) -> dict:
    """Build the History response for all time, one year, or one month within a year.

    ``year=all`` returns the all-time view: an annual series covering every year from the
    first to the last observed year (empty years included as zero) and the busiest year.
    Month, songs, artists, weekdays and days are not part of that view. Blank or absent
    ``year`` keeps the original behaviour and selects the latest observed year. Absent
    ``month`` selects that year's peak positive month, or none when the year has no
    listening. Songs, artists, weekdays and days are scoped to the selected month only.
    Weekdays and days are empty when no month is selected.

    :param data: Pipeline outputs; ``records`` is the unexpanded records frame
    :param params: Optional ``year`` (four digits, or ``all``) and ``month`` (1 to 12) as text
    :return: Dictionary with years, year, month, selectedMonth (``YYYY-MM`` or None),
        allTime, peakMonth, months, annual, busiestYear, rules, weekdays, days, songs and artists
    :raises ValueError: If a parameter is malformed, out of range, or names an unobserved year
    """
    year_text = _clean_text(params.get("year"))
    month_text = _clean_text(params.get("month"))
    if year_text is not None and year_text.lower() == ALL_TIME:
        return _all_time(data.get("records"))
    requested_year = _parse_int(year_text, _YEAR_PATTERN, "year")
    requested_month = _parse_int(month_text, _MONTH_PATTERN, "month")
    if requested_month is not None and not 1 <= requested_month <= 12:
        raise ValueError("month must be between 1 and 12")

    plays = _qualifying_plays(data.get("records"))
    years = sorted({int(value) for value in plays["year"].unique()})
    if not years:
        if requested_year is not None:
            raise ValueError(f"no listening recorded for year {requested_year}")
        return _empty_response()
    if requested_year is None:
        requested_year = years[-1]
    elif requested_year not in years:
        raise ValueError(f"no listening recorded for year {requested_year}")

    year_plays = plays.loc[plays["year"] == requested_year]
    months = _month_totals(year_plays)
    peak = _peak_month(months)
    month = requested_month if requested_month is not None else peak
    scope = (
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
        "weekdays": _weekday_totals(scope) if month else [],
        "days": _day_totals(scope, requested_year, month) if month else [],
        "songs": _top_songs(scope),
        "artists": _top_artists(scope),
    }


def _all_time(records: pd.DataFrame | None) -> dict:
    """Build the all-time response: annual series over the observed span and busiest year.

    :param records: Unexpanded pipeline records, or None when absent
    :return: Response with ``allTime`` true, ``annual`` entries for every year from the
        first to the last observed year, and ``busiestYear``
    """
    plays = _qualifying_plays(records)
    observed = sorted({int(value) for value in plays["year"].unique()})
    if not observed:
        return _empty_response()
    annual = _annual_totals(plays, range(observed[0], observed[-1] + 1))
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


def _qualifying_plays(records: pd.DataFrame | None) -> pd.DataFrame:
    """Keep records with a valid UTC end timestamp and a duration from MIN_PLAY_MS to MAX_PLAY_MS.

    :param records: Unexpanded pipeline records, or None when absent
    :return: Frame with ``ms``, ``artistName``, ``trackName``, ``year``, ``month``, ``day``
        and ``weekday`` columns; weekday is 0 for Monday
    """
    if records is None or records.empty:
        return pd.DataFrame(columns=_PLAY_COLUMNS)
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
    mask = (
        timestamps.notna()
        & durations.ge(MIN_PLAY_MS)
        & durations.le(MAX_PLAY_MS)
        & finite
    )
    kept = records.loc[mask]
    ends = timestamps.loc[mask]
    return pd.DataFrame(
        {
            "ms": durations.loc[mask].astype("int64").to_numpy(),
            "artistName": _text_column(kept, "artistName"),
            "trackName": _text_column(kept, "trackName"),
            "year": ends.dt.year.astype("int64").to_numpy(),
            "month": ends.dt.month.astype("int64").to_numpy(),
            "day": ends.dt.day.astype("int64").to_numpy(),
            "weekday": ends.dt.day_of_week.astype("int64").to_numpy(),
        }
    )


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


def _empty_response() -> dict:
    """Return the response shape used when no qualifying listening exists.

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
    }
