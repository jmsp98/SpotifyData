"""Library search and entity profiles built from expanded artist credits.

``expanded_records`` holds one row per credited artist on each play, but no play
identifier. Plays are rebuilt from a canonical key of the original record
(timestamp, duration and record fields). Within one key an artist's play count
is the largest row count of any single role, so a play credited as both main
and featured counts once, while genuine identical repeats keep their count.

Songs and albums are keyed on the real original artist and use main-role rows
only, so a featured or remix credit never creates a separate song or album.
"""

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from src.dashboard.artist_discovery import ArtistDiscovery
from src.pipeline.constants import MAX_PLAY_MS, MIN_PLAY_MS
from src.pipeline.hourly import allocate_hourly_utc

MAX_ROWS = 10
KINDS = ("artist", "song", "album")
DEFAULT_KIND = "artist"
MEASURES = ("time", "plays")
DEFAULT_MEASURE = "time"
ROLES = ("main", "featured", "remix")

_MS_PER_MINUTE = 60_000.0
_DATE_FORMAT = "%Y-%m-%d"
_MONTH_FORMAT = "%Y-%m"
_REQUIRED_COLUMNS = (
    "timestamp",
    "msPlayed",
    "artistName",
    "originalArtistName",
    "trackName",
    "artist_role",
)
_KEY_TEXT = (
    "originalArtistName",
    "trackName",
    "albumName",
    "featuredArtist",
    "remixArtist",
    "platform",
    "country",
    "reasonStart",
    "reasonEnd",
    "shuffle",
    "offline",
)
_LABEL_COLUMNS = ("styles", "genres")
_MAX_YEAR = 9999
_MAX_COUNT = 10**9
_MASTER_YEAR_COLUMN = "discogsMasterYear"
_MIN_MASTER_YEAR = 1000
_MAX_MASTER_YEAR = 9999


@dataclass(frozen=True)
class _SearchParams:
    """Validated search request."""

    kind: str
    query: str | None
    measure: str
    year: int | None
    first_year: int | None
    minimum_songs: int | None
    label: str | None


@dataclass(frozen=True)
class _ProfileParams:
    """Validated profile request for one artist, song or album."""

    kind: str
    artist: str
    track: str | None
    album: str | None
    year: int | None


def _canonical_value(value: object) -> str:
    """Return a stable text form of a key cell, with missing values as blank.

    :param value: Any scalar cell value
    :return: Text form; empty string for None, NA or NaN
    """
    if value is None or value is pd.NA:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    return str(value)


def _naive_utc(values: pd.Series) -> pd.Series:
    """Parse timestamps as UTC and return them without timezone.

    :param values: Strings or datetimes; unparseable values become NaT
    :return: Timezone-naive UTC datetimes
    """
    parsed = pd.to_datetime(values, utc=True, format="mixed", errors="coerce")
    return parsed.dt.tz_localize(None)


def _years_desc(values: pd.Series) -> list[int]:
    """Return the distinct calendar years in a datetime series, newest first.

    :param values: Datetime-like series
    :return: Sorted descending list of distinct years
    """
    years = pd.to_datetime(values).dt.year.dropna().unique()
    return sorted({int(year) for year in years}, reverse=True)


def _minutes(milliseconds: float) -> float:
    """Convert milliseconds to minutes rounded for display.

    :param milliseconds: Total milliseconds
    :return: Minutes rounded to two decimal places
    """
    return round(float(milliseconds) / _MS_PER_MINUTE, 2)


def _ensure_mapping(params: object) -> None:
    """Reject request parameters that are not a mapping.

    :param params: Request parameters
    :raises ValueError: If params is not a mapping
    """
    if not isinstance(params, Mapping):
        raise ValueError("params must be a mapping of text values")


def _optional_text(params: Mapping[str, Any], name: str) -> str | None:
    """Read one text parameter, treating omitted or blank values as absent.

    :param params: Request parameters
    :param name: Parameter name
    :return: The text as supplied, or None when omitted or blank
    :raises ValueError: If the value is present but not text
    """
    value = params.get(name)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{name} must be text")
    return value if value.strip() else None


def _required_text(params: Mapping[str, Any], name: str) -> str:
    """Read one required text parameter.

    :param params: Request parameters
    :param name: Parameter name
    :return: The text as supplied
    :raises ValueError: If the parameter is missing or blank
    """
    value = _optional_text(params, name)
    if value is None:
        raise ValueError(f"{name} is required")
    return value


def _choice(
    params: Mapping[str, Any], name: str, choices: tuple[str, ...], default: str
) -> str:
    """Read a parameter that must be one of a fixed set of choices.

    :param params: Request parameters
    :param name: Parameter name
    :param choices: Allowed values
    :param default: Value used when the parameter is omitted or blank
    :return: The chosen value
    :raises ValueError: If the value is not one of the choices
    """
    text = _optional_text(params, name)
    if text is None:
        return default
    value = text.strip()
    if value not in choices:
        raise ValueError(f"{name} must be one of: {', '.join(choices)}")
    return value


def _optional_number(
    params: Mapping[str, Any], name: str, *, low: int, high: int
) -> int | None:
    """Read an optional whole-number parameter within a range.

    :param params: Request parameters
    :param name: Parameter name
    :param low: Smallest allowed value
    :param high: Largest allowed value
    :return: The number, or None when omitted or blank
    :raises ValueError: If the text is not a whole number or is out of range
    """
    text = _optional_text(params, name)
    if text is None:
        return None
    stripped = text.strip()
    if not re.fullmatch(r"[0-9]+", stripped):
        raise ValueError(f"{name} must be a whole number")
    number = int(stripped)
    if not low <= number <= high:
        raise ValueError(f"{name} is out of range")
    return number


def _search_params(params: Mapping[str, Any]) -> _SearchParams:
    """Validate search parameters.

    :param params: Raw request parameters
    :return: Typed search request
    :raises ValueError: If any parameter is invalid
    """
    _ensure_mapping(params)
    query = _optional_text(params, "query")
    label = _optional_text(params, "label")
    return _SearchParams(
        kind=_choice(params, "kind", KINDS, DEFAULT_KIND),
        query=query.strip() if query is not None else None,
        measure=_choice(params, "measure", MEASURES, DEFAULT_MEASURE),
        year=_optional_number(params, "year", low=1, high=_MAX_YEAR),
        first_year=_optional_number(params, "first_year", low=1, high=_MAX_YEAR),
        minimum_songs=_optional_number(params, "minimum_songs", low=0, high=_MAX_COUNT),
        label=label.strip() if label is not None else None,
    )


def _profile_params(params: Mapping[str, Any]) -> _ProfileParams:
    """Validate profile parameters, requiring kind and the matching identity.

    :param params: Raw request parameters
    :return: Typed profile request
    :raises ValueError: If kind or any required identity field is invalid
    """
    _ensure_mapping(params)
    kind = _choice(params, "kind", KINDS, "")
    if not kind:
        raise ValueError("kind is required: artist, song or album")
    artist = _required_text(params, "artist")
    track = _required_text(params, "track") if kind == "song" else None
    album = _required_text(params, "album") if kind == "album" else None
    return _ProfileParams(
        kind=kind,
        artist=artist,
        track=track,
        album=album,
        year=_optional_number(params, "year", low=1, high=_MAX_YEAR),
    )


def _keys(kind: str) -> list[str]:
    """Return the identity columns for one entity kind.

    :param kind: artist, song or album
    :return: Column names that identify the entity exactly
    """
    if kind == "artist":
        return ["artistName"]
    if kind == "song":
        return ["originalArtistName", "trackName"]
    return ["originalArtistName", "albumName"]


def _prepare_expanded(expanded: pd.DataFrame) -> pd.DataFrame:
    """Return credit rows with usable durations, UTC timestamps and text keys.

    Rows without a duration or timestamp are dropped. Missing key text becomes
    an empty string so grouping is exact and never drops rows.

    :param expanded: Expanded artist-credit rows from the pipeline
    :return: Copy of the included rows with canonical key columns
    """
    frame = expanded.copy()
    frame["msPlayed"] = pd.to_numeric(frame["msPlayed"], errors="coerce").astype(
        "float64"
    )
    frame["timestamp"] = _naive_utc(frame["timestamp"])
    frame = frame.loc[frame["msPlayed"].notna() & frame["timestamp"].notna()].copy()
    for column in _KEY_TEXT:
        if column in frame.columns:
            frame[column] = frame[column].map(_canonical_value)
        else:
            frame[column] = ""
    frame["artistName"] = frame["artistName"].map(_canonical_value)
    frame["artist_role"] = frame["artist_role"].map(_canonical_value)
    return frame.reset_index(drop=True)


def _credit_groups(plays: pd.DataFrame) -> pd.DataFrame:
    """Group credit rows into one row per (play signature, credited artist).

    Each role count is capped at the number of main-role rows sharing the same
    original record key, which is the number of genuine plays with that key. The
    cap matters because the pipeline expands remix credits from rows already
    exploded for featured artists, so a remix artist can appear more than once
    per play. Genuine identical repeats keep their multiplicity, because the cap
    grows with the repeat count. ``events`` is the largest capped role count, so
    a play credited as main and featured counts once.

    :param plays: Prepared credit rows from _prepare_expanded
    :return: Rows with timestamp, msPlayed, key text, artistName, role counts and events
    """
    columns = ["timestamp", "msPlayed", *_KEY_TEXT, "artistName", *ROLES, "events"]
    if plays.empty:
        empty = pd.DataFrame(columns=columns)
        return empty.astype(
            {"timestamp": "datetime64[ns]", "msPlayed": "float64", "events": "int64"}
        ).astype({role: "int64" for role in ROLES})
    record_keys = ["timestamp", "msPlayed", *_KEY_TEXT]
    keys = [*record_keys, "artistName"]
    counts = (
        plays.groupby([*keys, "artist_role"], sort=False)
        .size()
        .unstack("artist_role", fill_value=0)
    )
    wide = counts.reindex(columns=list(ROLES), fill_value=0).reset_index()
    records = (
        plays.loc[plays["artist_role"] == "main"]
        .groupby(record_keys, sort=False)
        .size()
        .rename("record_plays")
        .reset_index()
    )
    wide = wide.merge(records, on=record_keys, how="left")
    cap = wide["record_plays"].fillna(wide[list(ROLES)].max(axis=1))
    for role in ROLES:
        wide[role] = np.minimum(wide[role], cap).astype("int64")
    wide["events"] = wide[list(ROLES)].max(axis=1).astype("int64")
    return (
        wide.loc[wide["events"] > 0]
        .drop(columns=["record_plays"])
        .reset_index(drop=True)
    )


def _summarise(frame: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    """Sum included plays and milliseconds per identity, with first observation.

    Only included plays (msPlayed of at least MIN_PLAY_MS) count toward plays and
    milliseconds. Every credit row, including skips, counts toward first observation.

    :param frame: Credit groups with events, msPlayed and timestamp
    :param keys: Identity columns to group by
    :return: Identity columns with plays, ms and first (earliest timestamp)
    """
    included = frame["msPlayed"] >= MIN_PLAY_MS
    work = frame[[*keys, "timestamp"]].copy()
    work["plays"] = frame["events"].where(included, 0)
    work["ms"] = (frame["events"] * frame["msPlayed"]).where(included, 0.0)
    return (
        work.groupby(keys, sort=False)
        .agg(plays=("plays", "sum"), ms=("ms", "sum"), first=("timestamp", "min"))
        .reset_index()
    )


def _distinct_songs(frame: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    """Count distinct original-artist tracks with included plays per identity.

    :param frame: Credit groups with msPlayed, originalArtistName and trackName
    :param keys: Identity columns to group by
    :return: Identity columns with a songs count
    """
    included = frame.loc[frame["msPlayed"] >= MIN_PLAY_MS]
    if included.empty:
        return pd.DataFrame(columns=[*keys, "songs"])
    columns = list(dict.fromkeys([*keys, "originalArtistName", "trackName"]))
    distinct = included[columns].drop_duplicates()
    return distinct.groupby(keys, sort=False).size().reset_index(name="songs")


def _label_names(value: object) -> set[str]:
    """Return the non-blank label names in one list-like cell.

    :param value: List, tuple or set of labels, or any other value
    :return: Set of label names; empty for non-collections
    """
    if not isinstance(value, (list, tuple, set)):
        return set()
    return {str(name) for name in value if isinstance(name, str) and name.strip()}


def _label_map(rows: pd.DataFrame, keys: list[str]) -> dict[tuple, frozenset[str]]:
    """Collect style and genre labels for each identity.

    :param rows: Included credit rows that may carry styles or genres lists
    :param keys: Identity columns
    :return: Mapping of identity tuple to its labels; empty when no label columns exist
    """
    present = [column for column in _LABEL_COLUMNS if column in rows.columns]
    if not present or rows.empty:
        return {}
    identities = list(zip(*(rows[key].tolist() for key in keys)))
    collected: dict[tuple, set[str]] = {}
    for column in present:
        for identity, value in zip(identities, rows[column].tolist()):
            names = _label_names(value)
            if names:
                collected.setdefault(identity, set()).update(names)
    return {identity: frozenset(names) for identity, names in collected.items()}


def _in_year(frame: pd.DataFrame, year: int | None) -> pd.DataFrame:
    """Keep rows whose UTC timestamp falls in the given calendar year.

    :param frame: Rows with a timezone-naive UTC timestamp column
    :param year: Calendar year, or None for all time
    :return: Selected rows, or the frame unchanged when year is None
    """
    if year is None:
        return frame
    return frame.loc[frame["timestamp"].dt.year == year]


def _format_dates(values: pd.Series, pattern: str) -> pd.Series:
    """Format datetimes with a strftime pattern, tolerating empty input.

    :param values: Datetime-like series
    :param pattern: strftime pattern
    :return: Formatted text series aligned to the input
    """
    return pd.to_datetime(values).dt.strftime(pattern)


def _longest_gap_days(timestamps: pd.Series) -> int | None:
    """Return the longest run of whole days between consecutive observed dates.

    Uses every observation, including skips, across the whole loaded history.
    Several observations on one UTC day count as one date.

    :param timestamps: Timezone-naive UTC datetimes
    :return: Days between the two furthest-apart consecutive dates, or None when
        fewer than two distinct dates are observed
    """
    days = pd.Series(timestamps.dt.normalize().unique()).sort_values()
    if len(days) < 2:
        return None
    return int(days.diff().dt.days.max())


def _included_plays(period: pd.DataFrame) -> pd.DataFrame:
    """Return included credit groups with plays, milliseconds and UTC day and month.

    :param period: Credit groups for one selection
    :return: Included rows with plays, ms, day and month columns
    """
    included = period.loc[period["msPlayed"] >= MIN_PLAY_MS].copy()
    included["plays"] = included["events"].astype("int64")
    included["ms"] = included["events"] * included["msPlayed"]
    included["day"] = _format_dates(included["timestamp"], _DATE_FORMAT)
    included["month"] = _format_dates(included["timestamp"], _MONTH_FORMAT)
    return included


def _peak_hour(included: pd.DataFrame) -> int | None:
    """Return the UTC hour of day with the most listening minutes allocated to it.

    Each play's duration is split across the UTC hours it spans, using
    allocate_hourly_utc. Ties go to the earliest hour.

    :param included: Included credit groups with plays, timestamp and msPlayed
    :return: Hour from 0 to 23, or None when there is no listening
    """
    if included.empty:
        return None
    repeats = np.repeat(np.arange(len(included)), included["plays"].to_numpy())
    expanded = included.iloc[repeats]
    allocated = allocate_hourly_utc(expanded[["timestamp", "msPlayed"]])
    if allocated.empty:
        return None
    totals = allocated.groupby("hour")["listening_ms"].sum()
    if totals.max() <= 0:
        return None
    return int(totals.idxmax())


def _peak_day(included: pd.DataFrame) -> tuple[str | None, int]:
    """Return the UTC day with the most included plays, earliest on ties.

    :param included: Included credit groups with day and plays columns
    :return: ISO date and its play count, or (None, 0) when there is no listening
    """
    if included.empty:
        return None, 0
    totals = included.groupby("day")["plays"].sum().sort_index()
    day = str(totals.idxmax())
    return day, int(totals.loc[day])


def _months(included: pd.DataFrame) -> list[dict[str, Any]]:
    """Summarise included listening by UTC calendar month.

    :param included: Included credit groups with month, ms and plays columns
    :return: Rows of month (YYYY-MM), minutes and plays, oldest first
    """
    if included.empty:
        return []
    grouped = (
        included.groupby("month")
        .agg(ms=("ms", "sum"), plays=("plays", "sum"))
        .sort_index()
    )
    return [
        {"month": str(month), "minutes": _minutes(row.ms), "plays": int(row.plays)}
        for month, row in grouped.iterrows()
    ]


def _listening_fields(period: pd.DataFrame) -> tuple[dict[str, Any], pd.DataFrame]:
    """Compute totals, peaks and months for a set of credit groups.

    :param period: Credit groups for the profile's selection
    :return: Output fields and the included rows used to compute them
    """
    included = _included_plays(period)
    total_ms = float(included["ms"].sum()) if not included.empty else 0.0
    peak_day, peak_plays = _peak_day(included)
    fields: dict[str, Any] = {
        "minutes": _minutes(total_ms),
        "plays": int(included["plays"].sum()),
        "peakHour": _peak_hour(included),
        "peakDay": peak_day,
        "peakDayPlays": peak_plays,
        "months": _months(included),
    }
    return fields, included


def _order_rows(rows: list[dict[str, Any]], title: str) -> list[dict[str, Any]]:
    """Order profile rows by minutes, plays, then casefolded and exact title and artist.

    :param rows: Row dictionaries with minutes, plays, artist and the title field
    :param title: Title field name, such as track or album
    :return: Sorted rows
    """
    return sorted(
        rows,
        key=lambda row: (
            -row["minutes"],
            -row["plays"],
            row[title].casefold(),
            row[title],
            row["artist"].casefold(),
            row["artist"],
        ),
    )


def _track_rows(frame: pd.DataFrame, limit: int = MAX_ROWS) -> list[dict[str, Any]]:
    """Build the strongest song rows, with the roles the artist held on each track.

    Rows are ordered deterministically before the first ``limit`` are kept, so
    the UI's top list is stable and the profile payload stays small.

    :param frame: Credit groups for one artist or album selection
    :param limit: Maximum number of rows to return
    :return: Song rows with kind, artist, track, minutes, plays and roles
    """
    if frame.empty:
        return []
    keys = ["originalArtistName", "trackName"]
    summary = _summarise(frame, keys)
    flags = frame.groupby(keys, sort=False)[list(ROLES)].max().reset_index()
    merged = summary.merge(flags, on=keys, how="left")
    rows = [
        {
            "kind": "song",
            "artist": record["originalArtistName"],
            "track": record["trackName"],
            "minutes": _minutes(record["ms"]),
            "plays": int(record["plays"]),
            "roles": [role for role in ROLES if record[role] > 0],
        }
        for record in merged.to_dict("records")
    ]
    return _order_rows(rows, "track")[:limit]


def _album_rows(frame: pd.DataFrame, limit: int = MAX_ROWS) -> list[dict[str, Any]]:
    """Build the strongest album rows for credit groups with a non-blank album name.

    :param frame: Credit groups for one artist selection
    :param limit: Maximum number of rows to return
    :return: Album rows with kind, artist, album, minutes, plays and songs
    """
    frame = frame.loc[frame["albumName"] != ""]
    if frame.empty:
        return []
    keys = ["originalArtistName", "albumName"]
    merged = _summarise(frame, keys).merge(
        _distinct_songs(frame, keys), on=keys, how="left"
    )
    merged["songs"] = merged["songs"].fillna(0)
    rows = [
        {
            "kind": "album",
            "artist": record["originalArtistName"],
            "album": record["albumName"],
            "minutes": _minutes(record["ms"]),
            "plays": int(record["plays"]),
            "songs": int(record["songs"]),
        }
        for record in merged.to_dict("records")
    ]
    return _order_rows(rows, "album")[:limit]


def _master_year(value: object) -> int | None:
    """Return a Discogs master year if the value is a plausible whole year.

    :param value: Raw cell from the discogsMasterYear column, possibly missing
    :return: A positive four-digit year, or None when unusable
    """
    if value is None or isinstance(value, bool):
        return None
    try:
        if pd.isna(value):
            return None
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not number.is_integer():
        return None
    year = int(number)
    if not _MIN_MASTER_YEAR <= year <= _MAX_MASTER_YEAR:
        return None
    return year


def _release_era(plays: pd.DataFrame, artist: str, album: str) -> dict[str, Any]:
    """Summarise the Discogs master year of one album, as metadata rather than listening.

    Every record for the exact original artist and album name is considered, across
    all loaded history. Missing or implausible values are ignored. One distinct
    valid year gives a known status; several distinct years are reported as
    conflicting and no year is chosen. Without the column, the status is missing.

    :param plays: Prepared rows from _prepare_expanded
    :param artist: Original artist name, exact match
    :param album: Album name, exact match
    :return: Dictionary with year, decade (for example 1990s) and status
    """
    years: set[int] = set()
    if _MASTER_YEAR_COLUMN in plays.columns:
        mask = (plays["originalArtistName"] == artist) & (plays["albumName"] == album)
        for value in plays.loc[mask, _MASTER_YEAR_COLUMN]:
            year = _master_year(value)
            if year is not None:
                years.add(year)
    if not years:
        return {"year": None, "decade": None, "status": "missing"}
    if len(years) > 1:
        return {"year": None, "decade": None, "status": "conflicting"}
    year = years.pop()
    return {"year": year, "decade": f"{year // 10 * 10}s", "status": "known"}


def _artist_summary(credits: pd.DataFrame) -> pd.DataFrame:
    """Build the per-artist summary ArtistDiscovery expects for one period.

    :param credits: Credit groups for the period, all roles
    :return: Frame with artistName, total_plays, total_ms and unique_songs
    """
    columns = ["artistName", "total_plays", "total_ms", "unique_songs"]
    if credits.empty:
        return pd.DataFrame(columns=columns)
    keys = ["artistName"]
    merged = _summarise(credits, keys).merge(
        _distinct_songs(credits, keys), on=keys, how="left"
    )
    merged["songs"] = merged["songs"].fillna(0)
    return pd.DataFrame(
        {
            "artistName": merged["artistName"],
            "total_plays": merged["plays"].astype("int64"),
            "total_ms": merged["ms"],
            "unique_songs": merged["songs"].astype("int64"),
        }
    )


def _flag(value: object) -> bool | None:
    """Return a Discogs match or ambiguity flag as a boolean, or None when unknown.

    :param value: Raw cell from the matched or ambiguous column
    :return: True or False for a real boolean, otherwise None
    """
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    return None


def _evidence_status(
    matched: bool | None, ambiguous: bool | None, labels: set[str]
) -> str:
    """Classify one album's Discogs evidence without claiming more than the lookup holds.

    Ambiguity wins over tags, because several masters matched the exact album and
    its labels are a union across them. Unknown flags are reported as unavailable.

    :param matched: Whether any master matched the exact album and artist, or None
    :param ambiguous: Whether more than one master matched, or None
    :param labels: Combined genre and style names for the album
    :return: One of tagged, ambiguous, no-tags, no-match or unavailable
    """
    if matched is None:
        return "unavailable"
    if not matched:
        return "no-match"
    if ambiguous is None:
        return "unavailable"
    if ambiguous:
        return "ambiguous"
    return "tagged" if labels else "no-tags"


def _evidence_entry(record: Mapping[str, Any], artist: str, album: str) -> dict:
    """Build one evidence row from the enrichment fields of an observed album.

    :param record: Prepared play row carrying the enrichment columns, possibly partial
    :param artist: Original artist name, the profile's artist
    :param album: Exact album name
    :return: Album, artist, status, genres, styles and masterYear for the output
    """
    matched = _flag(record.get("matched"))
    ambiguous = _flag(record.get("ambiguous"))
    genres = _label_names(record.get("genres"))
    styles = _label_names(record.get("styles"))
    return {
        "album": album,
        "artist": artist,
        "status": _evidence_status(matched, ambiguous, genres | styles),
        "genres": sorted(genres),
        "styles": sorted(styles),
        "masterYear": _master_year(record.get("discogsMasterYear")),
    }


def _evidence(
    plays: pd.DataFrame,
    year: int | None,
    artist: str,
    *,
    track: str | None = None,
    album: str | None = None,
) -> dict[str, Any]:
    """Summarise Discogs evidence for the exact albums a profile was heard on.

    Only included main-role listening of the exact original artist counts, so featured
    and remix credits never add albums. A song profile lists every album carrying
    that track in the active period, and an album profile lists its own album.
    Albums keep separate rows, even when titles match across artists. Rows are
    sorted by album then artist and capped at MAX_ROWS, with the overflow counted.

    :param plays: Prepared rows from _prepare_expanded, with enrichment columns
    :param year: Calendar year, or None for all time
    :param artist: Original artist name, exact match
    :param track: Track name for a song profile, exact match
    :param album: Album name for an album profile, exact match
    :return: Dictionary with albums (bounded rows) and omittedAlbums
    """
    mask = (
        (plays["artist_role"] == "main")
        & (plays["msPlayed"] > 0)
        & (plays["msPlayed"] <= MAX_PLAY_MS)
        & (plays["originalArtistName"] == artist)
        & (plays["albumName"] != "")
    )
    if track is not None:
        mask &= plays["trackName"] == track
    if album is not None:
        mask &= plays["albumName"] == album
    observed = _in_year(plays.loc[mask], year).drop_duplicates("albumName")
    columns = [
        "albumName",
        "matched",
        "ambiguous",
        "genres",
        "styles",
        "discogsMasterYear",
    ]
    ordered = sorted(
        observed.reindex(columns=columns).to_dict("records"),
        key=lambda record: (
            record["albumName"].casefold(),
            record["albumName"],
        ),
    )
    return {
        "albums": [
            _evidence_entry(record, artist, record["albumName"])
            for record in ordered[:MAX_ROWS]
        ],
        "omittedAlbums": max(len(ordered) - MAX_ROWS, 0),
    }


class _History:
    """Canonical play, credit and main-role tables built once per Library.

    Attributes are read-only after construction, apart from the per-kind table
    cache, which is filled lazily.
    """

    def __init__(self, expanded: pd.DataFrame) -> None:
        """Build the tables from expanded artist-credit rows.

        :param expanded: Expanded artist-credit rows from the pipeline
        """
        self.plays = _prepare_expanded(expanded)
        self.credits = _credit_groups(self.plays)
        self.mains = self.credits.loc[self.credits["main"] > 0].assign(
            events=lambda frame: frame["main"]
        )
        self.years = _years_desc(self.plays["timestamp"])
        self._tables: dict[str, pd.DataFrame] = {}

    def main_plays(self, kind: str) -> pd.DataFrame:
        """Return main-role credit groups for a song or album kind.

        :param kind: song or album
        :return: Groups where the original artist is the main credit
        """
        if kind == "album":
            return self.mains.loc[self.mains["albumName"] != ""]
        return self.mains

    def included_main_labels(self) -> pd.DataFrame:
        """Return included main-role play rows carrying label columns.

        :return: Prepared rows with msPlayed of at least MIN_PLAY_MS and main role
        """
        mask = (self.plays["artist_role"] == "main") & (
            self.plays["msPlayed"] >= MIN_PLAY_MS
        )
        return self.plays.loc[mask]

    def included_credit_labels(self) -> pd.DataFrame:
        """Return included credit rows of any role, for artist label lookups.

        :return: Prepared rows with msPlayed of at least MIN_PLAY_MS
        """
        return self.plays.loc[self.plays["msPlayed"] >= MIN_PLAY_MS]

    def all_time_table(self, kind: str) -> pd.DataFrame:
        """Return first observation and totals per identity across all history.

        Results are cached per kind, so repeated searches reuse the same table.

        :param kind: artist, song or album
        :return: Identity columns with plays, ms and first observation
        """
        if kind not in self._tables:
            frame = self.credits if kind == "artist" else self.main_plays(kind)
            self._tables[kind] = _summarise(frame, _keys(kind))
        return self._tables[kind]


class Library:
    """Search library identities and profile one artist, song or album.

    The Library indexes the expanded credits on first use. Search results are
    capped at ten rows. Invalid parameters raise ValueError; an entity with no
    listening in the loaded history raises LookupError.
    """

    def __init__(self, data: Mapping[str, Any]) -> None:
        """Store the expanded credit table; indexing happens on first request.

        :param data: Pipeline results containing an expanded_records DataFrame with
            timestamp, msPlayed, artistName, originalArtistName, trackName and artist_role
        :raises ValueError: If data or its expanded_records table is missing or incomplete
        """
        if not isinstance(data, Mapping):
            raise ValueError("data must be a mapping of pipeline results")
        expanded = data.get("expanded_records")
        if not isinstance(expanded, pd.DataFrame):
            raise ValueError("data must include expanded_records")
        missing = [name for name in _REQUIRED_COLUMNS if name not in expanded.columns]
        if missing:
            raise ValueError("expanded_records is missing: " + ", ".join(missing))
        self._expanded = expanded
        self._history: _History | None = None
        self._discoveries: dict[int | None, ArtistDiscovery] = {}

    def search(self, params: Mapping[str, str]) -> dict[str, Any]:
        """Return up to ten ranked library identities matching the filters.

        Artist search delegates to ArtistDiscovery. Song and album search match
        the query against the title or the original artist (case-insensitive
        substring). Filters apply to the whole selected period before ranking.

        :param params: kind (artist, song or album; default artist), query, measure
            (time or plays; default time), year, first_year, minimum_songs and label;
            all optional strings
        :return: Dictionary with years, firstYears, labels and rows, each row with kind,
            artist, track or album, minutes, plays and songs (artist and album only)
        :raises ValueError: If a parameter is invalid
        """
        request = _search_params(params)
        history = self._index()
        if request.kind == "artist":
            return self._search_artists(history, request)
        return self._search_identities(history, request)

    def profile(self, params: Mapping[str, str]) -> dict[str, Any]:
        """Return listening totals, peaks, months and related rows for one entity.

        Totals, peaks, months and related rows use the optional year. firstHeard
        uses the whole loaded history, including skips. lastHeard is the latest
        observed date over the same history, and longestGapDays is the longest run
        of days between observed dates; both describe observations only, not
        lifetime listening. Song profiles have no
        tracks or albums keys; album profiles have tracks; artist profiles have
        tracks and albums. Track roles list the credits the artist held on it.
        Album profiles also carry releaseEra, the Discogs master year summary,
        which ignores the optional year because it is release metadata. Song and
        album profiles also carry evidence, the Discogs classification of each exact
        album heard in the active period (see _evidence).

        :param params: kind (required: artist, song or album), artist, track (song),
            album (album) and year (optional)
        :return: Profile dictionary with identity fields, totals, peaks and rows
        :raises ValueError: If a parameter is invalid or required identity is missing
        :raises LookupError: If the entity has no listening in the loaded history
        """
        request = _profile_params(params)
        history = self._index()
        rows = self._entity_rows(history, request)
        if rows.empty:
            raise LookupError("No listening history matches that entity")
        period = _in_year(rows, request.year)
        fields, included = _listening_fields(period)
        result: dict[str, Any] = {
            "kind": request.kind,
            "artist": request.artist,
            "firstHeard": rows["timestamp"].min().strftime(_DATE_FORMAT),
            "lastHeard": rows["timestamp"].max().strftime(_DATE_FORMAT),
            "longestGapDays": _longest_gap_days(rows["timestamp"]),
            **fields,
        }
        if request.kind == "song":
            result["track"] = request.track
            result["evidence"] = _evidence(
                history.plays, request.year, request.artist, track=request.track
            )
            return result
        if request.kind == "album":
            result["album"] = request.album
            result["tracks"] = _track_rows(period)
            result["releaseEra"] = _release_era(
                history.plays, request.artist, request.album or ""
            )
            result["evidence"] = _evidence(
                history.plays, request.year, request.artist, album=request.album
            )
        else:
            result["tracks"] = _track_rows(period)
            result["albums"] = _album_rows(
                period.loc[period["originalArtistName"] == request.artist]
            )
        peak_day = fields["peakDay"]
        if peak_day is None:
            result["peakDayTracks"] = []
        else:
            result["peakDayTracks"] = _track_rows(
                included.loc[included["day"] == peak_day]
            )
        return result

    def _index(self) -> _History:
        """Build the history tables on first use.

        :return: Shared history tables
        """
        if self._history is None:
            self._history = _History(self._expanded)
        return self._history

    def _discovery(self, history: _History, year: int | None) -> ArtistDiscovery:
        """Return the artist discovery index for one period, built once per period.

        :param history: Shared history tables
        :param year: Calendar year, or None for all time
        :return: ArtistDiscovery over the period's summary and labels
        """
        if year not in self._discoveries:
            period_summary = _artist_summary(_in_year(history.credits, year))
            all_time = history.all_time_table("artist")[["artistName", "first"]]
            all_time = all_time.rename(columns={"first": "first_observation"})
            labels = _in_year(history.included_credit_labels(), year)
            self._discoveries[year] = ArtistDiscovery(period_summary, all_time, labels)
        return self._discoveries[year]

    def _search_artists(
        self, history: _History, request: _SearchParams
    ) -> dict[str, Any]:
        """Search artists through ArtistDiscovery and map its rows.

        :param history: Shared history tables
        :param request: Validated search request
        :return: Search payload
        """
        discovery = self._discovery(history, request.year)
        found = discovery.search(
            query=request.query,
            measure=request.measure,
            first_year=request.first_year,
            minimum_songs=request.minimum_songs,
            label=request.label,
        )
        rows = [
            {
                "kind": "artist",
                "artist": str(item["artistName"]),
                "minutes": _minutes(item["total_ms"]),
                "plays": int(item["total_plays"]),
                "songs": int(item["unique_songs"]),
            }
            for item in found
        ]
        return _search_payload(history, "artist", discovery.labels, rows)

    def _search_identities(
        self, history: _History, request: _SearchParams
    ) -> dict[str, Any]:
        """Search songs or albums by original artist, with filters and ranking.

        :param history: Shared history tables
        :param request: Validated search request for a song or album
        :return: Search payload
        """
        kind = request.kind
        keys = _keys(kind)
        period = _in_year(history.main_plays(kind), request.year)
        summary = _summarise(period, keys)
        if kind == "album":
            summary = summary.merge(_distinct_songs(period, keys), on=keys, how="left")
            summary["songs"] = summary["songs"].fillna(0)
        firsts = history.all_time_table(kind).set_index(keys)["first"].to_dict()
        label_map = _label_map(
            _in_year(history.included_main_labels(), request.year), keys
        )
        title_key = "trackName" if kind == "song" else "albumName"
        summary = _query_filter(summary, request.query, title_key)
        candidates: list[tuple[tuple, dict[str, Any]]] = []
        for record in summary.to_dict("records"):
            identity = tuple(record[key] for key in keys)
            title = str(record[title_key])
            artist = str(record["originalArtistName"])
            if not _identity_matches(
                request,
                title,
                artist,
                firsts[identity],
                label_map.get(identity, frozenset()),
                record,
            ):
                continue
            primary = record["ms"] if request.measure == "time" else record["plays"]
            row = {
                "kind": kind,
                "artist": artist,
                "minutes": _minutes(record["ms"]),
                "plays": int(record["plays"]),
            }
            if kind == "song":
                row["track"] = title
            else:
                row["album"] = title
                row["songs"] = int(record["songs"])
            sort_key = (
                -float(primary),
                title.casefold(),
                title,
                artist.casefold(),
                artist,
            )
            candidates.append((sort_key, row))
        ordered = [row for _, row in sorted(candidates, key=lambda item: item[0])]
        labels = sorted({label for values in label_map.values() for label in values})
        return _search_payload(history, kind, labels, ordered)

    def _entity_rows(self, history: _History, request: _ProfileParams) -> pd.DataFrame:
        """Return every all-time credit row for the requested entity.

        :param history: Shared history tables
        :param request: Validated profile request
        :return: Credit groups for the entity, possibly empty
        """
        if request.kind == "artist":
            return history.credits.loc[history.credits["artistName"] == request.artist]
        frame = history.main_plays(request.kind)
        if request.kind == "song":
            mask = (frame["originalArtistName"] == request.artist) & (
                frame["trackName"] == request.track
            )
        else:
            mask = (frame["originalArtistName"] == request.artist) & (
                frame["albumName"] == request.album
            )
        return frame.loc[mask]


def _query_filter(
    summary: pd.DataFrame, query: str | None, title_key: str
) -> pd.DataFrame:
    """Keep summary rows whose title or original artist contains the query.

    Matching is a literal, case-insensitive substring test, the same rule
    _identity_matches applies. Filtering happens before rows are converted to
    dictionaries, so only matching identities are materialised.

    :param summary: Identity summary with title, originalArtistName columns
    :param query: Query text, or None to keep every row
    :param title_key: Title column, trackName or albumName
    :return: Matching rows, or the frame unchanged when query is None
    """
    if query is None or summary.empty:
        return summary
    needle = query.casefold()
    titles = summary[title_key].map(lambda value: str(value).casefold())
    artists = summary["originalArtistName"].map(lambda value: str(value).casefold())
    return summary.loc[
        (titles.str.contains(needle, regex=False))
        | (artists.str.contains(needle, regex=False))
    ]


def _identity_matches(
    request: _SearchParams,
    title: str,
    artist: str,
    first: pd.Timestamp,
    labels: frozenset[str],
    record: Mapping[str, Any],
) -> bool:
    """Decide whether one song or album identity passes every search filter.

    :param request: Validated search request
    :param title: Track or album name
    :param artist: Original artist name
    :param first: All-time first observation, including skips
    :param labels: Style and genre labels seen in the period
    :param record: Summary row, which carries songs for albums
    :return: True when the identity should be ranked
    """
    if request.query is not None:
        needle = request.query.casefold()
        if needle not in title.casefold() and needle not in artist.casefold():
            return False
    if request.first_year is not None and first.year != request.first_year:
        return False
    if (
        request.kind == "album"
        and request.minimum_songs is not None
        and int(record.get("songs", 0)) < request.minimum_songs
    ):
        return False
    return request.label is None or request.label in labels


def _search_payload(
    history: _History, kind: str, labels: list[str], rows: list[dict[str, Any]]
) -> dict[str, Any]:
    """Assemble the search response.

    :param history: Shared history tables, used for years and first years
    :param kind: artist, song or album
    :param labels: Labels present in the selected period
    :param rows: Ranked rows; only the first MAX_ROWS are returned
    :return: Dictionary with years, firstYears, labels and rows
    """
    return {
        "years": list(history.years),
        "firstYears": _years_desc(history.all_time_table(kind)["first"]),
        "labels": labels,
        "rows": rows[:MAX_ROWS],
    }
