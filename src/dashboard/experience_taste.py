"""Taste view: UTC time-of-day listening by Discogs label, with exact hour contributors."""

import re
from collections.abc import Mapping

import numpy as np
import pandas as pd
from src.pipeline.genre_snapshot import ESTIMATE_SOURCES

from src.dashboard.genre_clock import (
    ALL_CLASSIFIED,
    ALL_CLASSIFIED_LABEL,
    _label_sets,
    _usable_mask,
    label_options,
)
from src.pipeline.hourly import allocate_hourly_utc

LABEL_TYPES = ("genres", "styles")
DAY_FILTERS = ("all", "weekday", "weekend")
MODES = ("years", "days")
_YEAR = re.compile(r"^\d{4}$")
_HOUR = re.compile(r"^\d{1,2}$")
_MONTH = re.compile(r"^(\d{4})-(\d{2})$")


def _text(params: Mapping[str, str], key: str) -> str | None:
    """Return a stripped parameter, or None when absent or blank.

    :param params: Request parameters
    :param key: Parameter name
    :return: Stripped text or None
    """
    value = params.get(key)
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def _int_param(
    params: Mapping[str, str], key: str, pattern: re.Pattern[str]
) -> int | None:
    """Parse an optional integer parameter that matches a strict digit pattern.

    :param params: Request parameters
    :param key: Parameter name
    :param pattern: Pattern the raw text must match
    :return: Parsed integer or None
    :raises ValueError: If the text is present but malformed
    """
    text = _text(params, key)
    if text is None:
        return None
    if not pattern.match(text):
        raise ValueError(f"{key} must be a whole number")
    return int(text)


def _choice(
    params: Mapping[str, str], key: str, allowed: tuple[str, ...], default: str
) -> str:
    """Return a parameter restricted to a fixed set of values.

    :param params: Request parameters
    :param key: Parameter name
    :param allowed: Accepted values
    :param default: Value used when the parameter is absent or blank
    :return: The chosen value
    :raises ValueError: If the value is not allowed
    """
    text = _text(params, key)
    if text is None:
        return default
    if text not in allowed:
        raise ValueError(f"{key} must be one of: {', '.join(allowed)}")
    return text


def _day_mask(dates: pd.Series, days: str) -> pd.Series:
    """Mark UTC allocation dates that fall inside a weekday or weekend filter.

    :param dates: Date objects from allocate_hourly_utc
    :param days: all, weekday or weekend
    :return: Boolean mask aligned with dates
    """
    if days == "all" or dates.empty:
        return pd.Series(True, index=dates.index, dtype=bool)
    weekday = pd.to_datetime(dates).dt.day_of_week
    return weekday.lt(5) if days == "weekday" else weekday.ge(5)


def _hour_minutes(bins: pd.DataFrame, days: str) -> pd.Series:
    """Sum allocated bins into 24 UTC hour totals in minutes.

    :param bins: Output of allocate_hourly_utc
    :param days: all, weekday or weekend
    :return: Series indexed 0 to 23
    """
    if bins.empty:
        return pd.Series(0.0, index=range(24))
    kept = bins.loc[_day_mask(bins["date"], days)]
    return (
        kept.groupby("hour")["listening_ms"].sum().reindex(range(24), fill_value=0.0)
        / 60000
    )


def _share(label_minutes: float, all_minutes: float) -> float | None:
    """Return a label's share of all listening, or None when nothing was played.

    :param label_minutes: Minutes attributed to the label
    :param all_minutes: All listening minutes in the same bucket
    :return: Share between 0 and 1, or None
    """
    if all_minutes <= 0:
        return None
    return float(label_minutes / all_minutes)


def _profile(
    scoped: pd.DataFrame, selected: pd.Series, days: str
) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    """Allocate scoped records and return hour totals for the selection and for all listening.

    :param scoped: Usable records already restricted to the scope, unexpanded
    :param selected: Boolean mask of records in the selection, aligned with scoped
    :param days: all, weekday or weekend
    :return: Raw all-listening bins, hourly label minutes and hourly all minutes
    """
    all_bins = allocate_hourly_utc(scoped)
    selected_bins = allocate_hourly_utc(scoped.loc[selected])
    return (
        all_bins,
        _hour_minutes(selected_bins, days),
        _hour_minutes(all_bins, days),
    )


def _profile_payload(
    year: int | None,
    labels: str,
    selection: str,
    days: str,
    scoped: pd.DataFrame,
    genre: str | None = None,
) -> dict:
    """Build one 24-hour profile for a year scope.

    :param year: Year of the scope, or None for all years
    :param labels: Discogs field, either genres or styles
    :param selection: A label name or ALL_CLASSIFIED
    :param days: all, weekday or weekend
    :param scoped: Usable records in the scope
    :param genre: Optional genre the selection must also carry, for styles
    :return: Profile dictionary with hourly rows
    """
    selected = _selection_mask(scoped, labels, selection, genre)
    _, label_minutes, all_minutes = _profile(scoped, selected, days)
    unlabelled = _hour_minutes(
        allocate_hourly_utc(scoped.loc[~_label_mask(scoped, labels, ALL_CLASSIFIED)]),
        days,
    )
    hours = []
    for hour in range(24):
        hours.append(
            {
                "hour": hour,
                "timeOfDay": f"{hour:02d}:00",
                "labelMinutes": float(label_minutes[hour]),
                "allMinutes": float(all_minutes[hour]),
                "unlabelledMinutes": float(unlabelled[hour]),
                "share": _share(float(label_minutes[hour]), float(all_minutes[hour])),
            }
        )
    return {
        "year": year,
        "labelMinutes": float(label_minutes.sum()),
        "allMinutes": float(all_minutes.sum()),
        "unlabelledMinutes": float(unlabelled.sum()),
        "hours": hours,
    }


def _evolution(
    valid: pd.DataFrame, label_type: str, label: str, genre: str | None = None
) -> list[dict]:
    """Summarise the selected label by observed UTC end year, across full years.

    Each record belongs to the year of its UTC end timestamp only, so an
    interval that crosses New Year is counted once. Hour, days and month
    filters do not apply. The denominator is all usable listening in the year,
    including unlabelled listening.

    :param valid: Usable records with an _end column of UTC timestamps
    :param label_type: Discogs field, either genres or styles
    :param label: A label name or ALL_CLASSIFIED
    :param genre: Optional genre the selection must also carry, for styles
    :return: One row per observed year, oldest first
    """
    if valid.empty:
        return []
    rows = []
    for year in sorted({int(value) for value in valid["_end"].dt.year.dropna()}):
        records = valid.loc[valid["_end"].dt.year.eq(year)]
        classified = _label_mask(records, label_type, ALL_CLASSIFIED)
        selected = _selection_mask(records, label_type, label, genre)

        durations = _minutes_series(records)
        all_minutes = float(durations.sum())
        label_minutes = float(durations.loc[selected].sum())
        rows.append(
            {
                "year": year,
                "labelMinutes": label_minutes,
                "allMinutes": all_minutes,
                "unlabelledMinutes": float(durations.loc[~classified].sum()),
                "share": _share(label_minutes, all_minutes),
            }
        )
    return rows


def _hour_contributors(selected: pd.DataFrame, hour: int, days: str) -> list[dict]:
    """List songs whose allocated UTC listening falls in one hour, with exact minutes.

    Each record is allocated with allocate_hourly_utc on its own, so the minutes
    match the hourly total for the same label, days filter and scope. Only
    records that can reach the hour are allocated.

    :param selected: Usable records for the selected label within the scope
    :param hour: UTC hour from 0 to 23
    :param days: all, weekday or weekend
    :return: Song dictionaries sorted by minutes, descending
    """
    if selected.empty:
        return []
    next_hour = (hour + 1) % 24
    ends = pd.to_datetime(selected["_end"], utc=True)
    durations = pd.to_numeric(selected["msPlayed"], errors="coerce").astype("float64")
    hour_start = ends.dt.floor("h")
    previous_start = hour_start - pd.Timedelta(hours=1)
    # Same split as allocate_hourly_utc: the part after the record end's
    # hour floor goes to that hour, the remainder to the preceding hour.
    offset_ms = (ends - hour_start).dt.total_seconds() * 1000
    current_ms = np.minimum(durations, offset_ms)
    previous_ms = durations - current_ms
    in_current = ends.dt.hour.eq(hour)
    in_previous = ends.dt.hour.eq(next_hour)
    milliseconds = current_ms.where(in_current, 0.0) + previous_ms.where(
        in_previous, 0.0
    )
    weekday = pd.Series(
        np.where(
            in_current.to_numpy(),
            hour_start.dt.day_of_week.to_numpy(),
            previous_start.dt.day_of_week.to_numpy(),
        ),
        index=selected.index,
    )
    if days == "weekday":
        day_ok = weekday.lt(5)
    elif days == "weekend":
        day_ok = weekday.ge(5)
    else:
        day_ok = pd.Series(True, index=selected.index)
    kept = milliseconds.gt(0) & day_ok
    if not kept.any():
        return []
    return _song_totals(
        _song_frame(selected.loc[kept], (milliseconds.loc[kept] / 60000).to_numpy())
    )


def _song_frame(rows: pd.DataFrame, minutes: np.ndarray) -> pd.DataFrame:
    """Build the artist, track and minutes columns used for song totals.

    :param rows: Records with artistName and trackName columns
    :param minutes: Minutes per record, aligned with rows
    :return: Frame with artist, track and minutes columns
    """
    return pd.DataFrame(
        {
            "artist": rows["artistName"]
            .map(lambda value: str(value) if pd.notna(value) else "Unknown artist")
            .to_numpy(),
            "track": rows["trackName"]
            .map(lambda value: str(value) if pd.notna(value) else "Unknown track")
            .to_numpy(),
            "minutes": minutes,
        }
    )


def _song_totals(frame: pd.DataFrame) -> list[dict]:
    """Sum minutes and count plays per artist and track, most listening first.

    :param frame: Frame with artist, track and minutes columns
    :return: Song dictionaries sorted by minutes, descending
    """
    if frame.empty:
        return []
    grouped = frame.groupby(["artist", "track"], sort=False).agg(
        minutes=("minutes", "sum"), plays=("minutes", "size")
    )
    songs = [
        {
            "kind": "song",
            "artist": artist,
            "track": track,
            "minutes": float(row["minutes"]),
            "plays": int(row["plays"]),
        }
        for (artist, track), row in grouped.iterrows()
    ]
    return sorted(
        songs, key=lambda song: (-song["minutes"], song["artist"], song["track"])
    )


def _hour_days(
    scoped: pd.DataFrame,
    labels: str,
    selection: str,
    hour: int,
    days: str,
    genre: str | None = None,
) -> list[dict]:
    """Break one UTC hour down by allocated date.

    :param scoped: Usable records in the scope
    :param labels: Discogs field, either genres or styles
    :param selection: A label name or ALL_CLASSIFIED
    :param hour: UTC hour from 0 to 23
    :param days: all, weekday or weekend
    :param genre: Optional genre the selection must also carry, for styles
    :return: Rows per date with listening in that hour, oldest first
    """
    all_bins = allocate_hourly_utc(scoped)
    selected = _selection_mask(scoped, labels, selection, genre)
    selected_bins = allocate_hourly_utc(scoped.loc[selected])

    def hour_by_date(bins: pd.DataFrame) -> pd.Series:
        if bins.empty:
            return pd.Series(dtype="float64")
        kept = bins.loc[bins["hour"].eq(hour) & _day_mask(bins["date"], days)]
        return kept.groupby("date")["listening_ms"].sum() / 60000

    all_by_date = hour_by_date(all_bins)
    label_by_date = hour_by_date(selected_bins)
    rows = []
    for day in sorted(all_by_date.index):
        all_minutes = float(all_by_date.loc[day])
        label_minutes = float(label_by_date.get(day, 0.0))
        if all_minutes <= 0:
            continue
        rows.append(
            {
                "date": day.isoformat(),
                "labelMinutes": label_minutes,
                "allMinutes": all_minutes,
                "share": _share(label_minutes, all_minutes),
            }
        )
    return rows


def taste(data: dict, params: Mapping[str, str]) -> dict:
    """Describe one label's UTC time-of-day profile, with exact contributors for an hour.

    Records are selected by their UTC end timestamp, as in the period views.
    Allocation uses allocate_hourly_utc, so an interval that starts in one
    scope can still count there. The share denominator is all usable listening
    in the same hour and days filter, including unclassified listening; an hour
    with no listening has a null share.

    :param data: Pipeline output; uses the records frame
    :param params: Optional text parameters year, compare, label, labelType, genre, hour, days, mode and month
    :return: Options, selection, profiles, browse window, optional hour detail, exclusions and notices
    :raises ValueError: If a parameter is malformed or refers to unavailable data
    """
    year = _int_param(params, "year", _YEAR)
    compare = _int_param(params, "compare", _YEAR)
    hour = _int_param(params, "hour", _HOUR)
    if hour is not None and not 0 <= hour <= 23:
        raise ValueError("hour must be between 0 and 23")
    month_text = _text(params, "month")
    month = None
    if month_text is not None:
        match = _MONTH.match(month_text)
        if not match or not 1 <= int(match.group(2)) <= 12:
            raise ValueError("month must be YYYY-MM")
        month = month_text
        if year is not None and int(match.group(1)) != year:
            raise ValueError("month must fall in the selected year")
        if compare is not None:
            raise ValueError("compare cannot be combined with month")
    if compare is not None and year is None:
        raise ValueError("compare needs a year")
    if compare is not None and compare == year:
        raise ValueError("compare must differ from year")
    label_type = _choice(params, "labelType", LABEL_TYPES, "genres")
    days = _choice(params, "days", DAY_FILTERS, "all")
    mode = _choice(params, "mode", MODES, "years")
    if mode == "days" and hour is None:
        raise ValueError("mode days needs an hour")

    records = data.get("records", pd.DataFrame())
    usable, exclusions = _usable_mask(records)
    valid = records.loc[usable].copy()
    valid["_end"] = pd.to_datetime(
        valid.get("timestamp", pd.Series(dtype="object")),
        utc=True,
        format="mixed",
        errors="coerce",
    )
    names = label_options(valid, label_type)
    label = _text(params, "label") or ALL_CLASSIFIED
    if label != ALL_CLASSIFIED and label not in names:
        raise ValueError("label is not present in the included records")
    genre = None
    if label_type == "styles":
        genre = _text(params, "genre")
        if genre is not None and genre not in label_options(valid, "genres"):
            raise ValueError("genre is not present in the included records")

    years = sorted({int(value) for value in valid["_end"].dt.year.dropna()})
    months = sorted(set(valid["_end"].dropna().dt.strftime("%Y-%m")))

    def scope(target_year: int | None, target_month: str | None) -> pd.DataFrame:
        if valid.empty:
            return valid
        mask = pd.Series(True, index=valid.index)
        if target_year is not None:
            mask &= valid["_end"].dt.year.eq(target_year)
        if target_month is not None:
            mask &= valid["_end"].dt.strftime("%Y-%m").eq(target_month)
        return valid.loc[mask]

    scoped = scope(year, month)
    profile = _profile_payload(year, label_type, label, days, scoped, genre)
    profile["label"] = label
    compare_profile = None
    if compare is not None:
        compare_profile = _profile_payload(
            compare, label_type, label, days, scope(compare, None), genre
        )
        compare_profile["label"] = label

    hour_detail = None
    notice = None
    if hour is not None:
        hour_row = profile["hours"][hour]
        selected_records = scoped.loc[_selection_mask(scoped, label_type, label, genre)]
        tracks = _hour_contributors(selected_records, hour, days)
        track_total = sum(song["minutes"] for song in tracks)
        hour_detail = {
            "hour": hour,
            "timeOfDay": f"{hour:02d}:00",
            "labelMinutes": hour_row["labelMinutes"],
            "allMinutes": hour_row["allMinutes"],
            "unlabelledMinutes": hour_row["unlabelledMinutes"],
            "share": hour_row["share"],
            "songs": tracks,
            "songMinutes": track_total,
        }
        if mode == "days":
            hour_detail["days"] = _hour_days(
                scoped, label_type, label, hour, days, genre
            )

    if valid.empty:
        notice = "No usable listening in the included records."
    elif profile["labelMinutes"] <= 0 and label != ALL_CLASSIFIED:
        notice = f"No listening for {label} in this selection."

    browse_year = year if year is not None else (years[-1] if years else None)
    return {
        "options": {
            "years": years,
            "months": months,
            "labelTypes": list(LABEL_TYPES),
            "labels": [{"value": ALL_CLASSIFIED, "label": ALL_CLASSIFIED_LABEL}]
            + [{"value": name, "label": name} for name in names],
            "days": list(DAY_FILTERS),
            "modes": list(MODES),
            "hours": list(range(24)),
        },
        "selection": {
            "year": year,
            "compare": compare,
            "month": month,
            "label": label,
            "labelType": label_type,
            "genre": genre,
            "hour": hour,
            "days": days,
            "mode": mode,
        },
        "profile": profile,
        "compare": compare_profile,
        "evolution": _evolution(valid, label_type, label, genre),
        "browse": _browse(valid, browse_year, label_type, label, genre),
        "hour": hour_detail,
        "exclusions": {
            "missingTimestamp": exclusions.missing_timestamp,
            "invalidDuration": exclusions.invalid_duration,
            "overOneHour": exclusions.over_one_hour,
        },
        "included": int(usable.sum()),
        "notice": notice,
    }


def _label_mask(records: pd.DataFrame, label_type: str, label: str) -> pd.Series:
    """Mark records carrying the selected label, or any classified label.

    :param records: Usable records
    :param label_type: Discogs field, either genres or styles
    :param label: A label name or ALL_CLASSIFIED
    :return: Boolean mask aligned with records
    """
    sets = _label_sets(records, label_type)
    if label == ALL_CLASSIFIED:
        values = [bool(names) for names in sets]
    else:
        values = [label in names for names in sets]
    return pd.Series(values, index=records.index, dtype=bool)


def _selection_mask(
    records: pd.DataFrame, label_type: str, label: str, genre: str | None = None
) -> pd.Series:
    """Mark records in the selection, optionally intersected with a genre.

    The genre narrows only the numerator and evidence. Denominators are never
    computed from this mask, so a styles selection under a genre still shares
    against all listening.

    :param records: Usable records
    :param label_type: Discogs field, either genres or styles
    :param label: A label name or ALL_CLASSIFIED
    :param genre: Optional genre the record must also carry, used with styles
    :return: Boolean mask aligned with records
    """
    mask = _label_mask(records, label_type, label)
    if genre is not None:
        mask &= _label_mask(records, "genres", genre)
    return mask


def _minutes_series(records: pd.DataFrame) -> pd.Series:
    """Return each usable record's played minutes, aligned with its index.

    :param records: Usable records, unexpanded
    :return: Float minutes per record, zero when the duration column is absent
    """
    if "msPlayed" not in records.columns:
        return pd.Series(0.0, index=records.index, dtype="float64")
    return pd.to_numeric(records["msPlayed"], errors="coerce").astype("float64") / 60000


def _ranked_labels(
    records: pd.DataFrame, labels: str, all_minutes: float
) -> list[dict]:
    """Rank labels by minutes; a record carrying several labels counts in full for each.

    :param records: Usable records in the browse window
    :param labels: Discogs field, either genres or styles
    :param all_minutes: All listening minutes in the browse window, the denominator
    :return: Items with label, minutes and share, most minutes first, then by name
    """
    durations = _minutes_series(records).tolist()
    totals: dict[str, float] = {}
    for names, minutes in zip(_label_sets(records, labels), durations):
        for name in names:
            totals[name] = totals.get(name, 0.0) + minutes
    items = [
        {
            "label": name,
            "minutes": float(minutes),
            "share": _share(minutes, all_minutes),
        }
        for name, minutes in totals.items()
        if minutes > 0
    ]
    return sorted(items, key=lambda item: (-item["minutes"], item["label"]))


def _browse(
    valid: pd.DataFrame,
    year: int | None,
    label_type: str,
    label: str,
    genre: str | None,
) -> dict:
    """Describe the browse window: ranked genres and styles, and top same-window songs.

    The denominator is all usable listening in the year, including unlabelled
    listening. Styles are ranked among records carrying the browsed genre when
    one applies: the selected genre for labelType genres, or the genre request
    for labelType styles. Songs are the top contributors to the current
    selection within the same year.

    :param valid: Usable records with an _end column of UTC timestamps
    :param year: Browse year, or None when there is no usable listening
    :param label_type: Requested label type, used for classifiedMinutes and songs
    :param label: A label name or ALL_CLASSIFIED
    :param genre: Optional genre the selection must also carry, for styles
    :return: Browse dictionary with year, minutes, ranked genres and styles, and songs
    """
    if year is None or valid.empty:
        records = valid.iloc[0:0]
    else:
        records = valid.loc[valid["_end"].dt.year.eq(year)]
    durations = _minutes_series(records)
    all_minutes = float(durations.sum())
    classified = _label_mask(records, label_type, ALL_CLASSIFIED)
    if label_type == "styles":
        context = genre
    else:
        context = None if label == ALL_CLASSIFIED else label
    styles_scope = (
        records
        if context is None
        else records.loc[_label_mask(records, "genres", context)]
    )
    selected = records.loc[_selection_mask(records, label_type, label, genre)]
    songs: list[dict] = []
    if not selected.empty:
        songs = _song_totals(
            _song_frame(selected, _minutes_series(selected).to_numpy())
        )[:10]
    return {
        "year": year,
        "allMinutes": all_minutes,
        "classifiedMinutes": float(durations.loc[classified].sum()),
        "estimatedGenreMinutes": (
            float(durations.loc[records["genreSource"].isin(ESTIMATE_SOURCES)].sum())
            if "genreSource" in records
            else 0.0
        ),
        "genres": _ranked_labels(records, "genres", all_minutes),
        "styles": _ranked_labels(styles_scope, "styles", all_minutes),
        "songs": songs,
    }
