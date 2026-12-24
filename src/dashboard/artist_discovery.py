"""Search and filter the artist summary for the artist discovery panel.

Numbers always come from the selected period's summary. Labels and first-year
filters only decide which artists are shown; they never change those numbers.
"""

from typing import Any

import pandas as pd

MAX_RESULTS = 10
DEFAULT_MEASURE = "time"
MEASURES = ("plays", "time")
_NAME = "artistName"
_PLAYS = "total_plays"
_MS = "total_ms"
_SONGS = "unique_songs"
_FIRST_OBSERVATION = "first_observation"
_LABEL_COLUMNS = ("styles", "genres")
_SORT_PLAYS = "_sort_plays"
_SORT_MS = "_sort_ms"
_FOLD = "_name_casefold"


def _text(value: object) -> str | None:
    """Return a value as a string when it is a non-blank string.

    :param value: Any cell value
    :return: The string, or None when missing, non-string or blank
    """
    if isinstance(value, str) and value.strip():
        return value
    return None


def _as_int(value: object) -> int | None:
    """Parse a UI value as a whole number, ignoring anything that is not one.

    :param value: Number, numeric string, or any other value
    :return: The integer, or None when it cannot be read as a whole number
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def _label_names(value: object) -> set[str]:
    """Return the non-blank label names carried by one cell.

    :param value: List, tuple or set of labels, or any other value
    :return: Set of label names; empty for non-collections
    """
    if not isinstance(value, (list, tuple, set)):
        return set()
    return {name for name in value if _text(name) is not None}


def _first_year_map(all_time_summary: pd.DataFrame) -> dict[str, int]:
    """Map each artist name to the UTC year of its first observation.

    :param all_time_summary: All-time artist summary with first_observation timestamps
    :return: Dictionary of artist name to year; artists without a usable timestamp are omitted
    """
    if (
        _NAME not in all_time_summary.columns
        or _FIRST_OBSERVATION not in all_time_summary.columns
    ):
        return {}
    timestamps = pd.to_datetime(
        all_time_summary[_FIRST_OBSERVATION],
        utc=True,
        format="mixed",
        errors="coerce",
    )
    years: dict[str, int] = {}
    for name, stamp in zip(all_time_summary[_NAME].tolist(), timestamps.tolist()):
        if _text(name) is None or pd.isna(stamp):
            continue
        years[name] = int(stamp.year)
    return years


def _labels_by_artist(expanded_records: pd.DataFrame) -> dict[str, frozenset[str]]:
    """Collect the genre and style labels credited to each artist in the period.

    :param expanded_records: Selected period's expanded artist-credit rows
    :return: Dictionary of artist name to the labels seen on any of its rows
    """
    if _NAME not in expanded_records.columns:
        return {}
    present = [
        column for column in _LABEL_COLUMNS if column in expanded_records.columns
    ]
    collected: dict[str, set[str]] = {}
    if not present:
        return {}
    names = expanded_records[_NAME].tolist()
    columns = [expanded_records[column].tolist() for column in present]
    for row_index, name in enumerate(names):
        if _text(name) is None:
            continue
        for values in columns:
            labels = _label_names(values[row_index])
            if labels:
                collected.setdefault(name, set()).update(labels)
    return {name: frozenset(labels) for name, labels in collected.items()}


def _prepare_summary(period_summary: pd.DataFrame) -> pd.DataFrame:
    """Return the period summary with usable names and private sort keys.

    Original columns keep their values. Rows without an artist name are dropped.
    Missing numeric columns are added as NaN so searches and sorts still work.

    :param period_summary: Selected period's artist summary
    :return: Copy of the summary with sort helper columns prefixed by an underscore
    """
    frame = period_summary.copy()
    for column in (_NAME, _PLAYS, _MS, _SONGS):
        if column not in frame.columns:
            frame[column] = pd.Series(dtype="object", index=frame.index)
    frame = _select(
        frame, frame[_NAME].map(lambda name: _text(name) is not None)
    ).reset_index(drop=True)
    frame[_SORT_PLAYS] = pd.to_numeric(frame[_PLAYS], errors="coerce").fillna(0.0)
    frame[_SORT_MS] = pd.to_numeric(frame[_MS], errors="coerce").fillna(0.0)
    frame[_FOLD] = frame[_NAME].map(lambda name: name.casefold())
    return frame


def _select(frame: pd.DataFrame, mask: pd.Series) -> pd.DataFrame:
    """Keep rows where the mask is true, preserving columns even when empty.

    :param frame: Rows to select from
    :param mask: Boolean-like series aligned with the frame's index
    :return: Selected rows with every column retained
    """
    return frame.loc[mask.astype(bool).to_numpy()]


class ArtistDiscovery:
    """Find artists in a period summary by text, first year, songs and label.

    Lookups for first years and labels are built once in the constructor, so each
    search only applies boolean masks and a single sort.
    """

    def __init__(
        self,
        period_summary: pd.DataFrame,
        all_time_summary: pd.DataFrame,
        expanded_records: pd.DataFrame,
    ) -> None:
        """Index the summaries and labels for later searches.

        :param period_summary: Selected period's artist summary with artistName, total_plays, total_ms and unique_songs
        :param all_time_summary: All-time artist summary with artistName and first_observation timestamps
        :param expanded_records: Selected period's expanded artist-credit rows with artistName and optional styles or genres lists
        """
        self._summary = _prepare_summary(period_summary)
        self._first_years = _first_year_map(all_time_summary)
        self._labels_by_artist = _labels_by_artist(expanded_records)
        self._labels = sorted(
            {label for labels in self._labels_by_artist.values() for label in labels}
        )

    @property
    def labels(self) -> list[str]:
        """Return every style or genre label credited in the selected period.

        :return: Sorted list of unique label names
        """
        return list(self._labels)

    @property
    def first_years(self) -> list[int]:
        """Return the distinct first-observation years, newest first.

        :return: Sorted descending list of years from the all-time summary
        """
        return sorted(set(self._first_years.values()), reverse=True)

    def search(
        self,
        query: str | None = None,
        measure: str = DEFAULT_MEASURE,
        first_year: int | str | None = None,
        minimum_songs: int | str | None = None,
        label: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return up to ten matching artists from the selected period.

        Filters apply to the whole period summary before the ten-row bound. Unreadable
        first_year and minimum_songs values are ignored; an unknown measure falls back
        to time. An unknown label, or a first year no artist has, gives no rows.

        :param query: Literal, case-insensitive substring of the artist name; blank or None means no text filter
        :param measure: 'time' orders by total_ms, 'plays' by total_plays; both break ties by casefolded then exact name
        :param first_year: Year of the artist's all-time first observation (UTC); None or unreadable means no filter
        :param minimum_songs: Keep artists with at least this many unique songs; None or unreadable means no filter
        :param label: Keep artists with any credited row carrying this style or genre; None or blank means no filter
        :return: Up to ten dictionaries of summary fields, ordered by the measure, with values from the selected period
        """
        frame = self._summary
        frame = self._filter_text(frame, query)
        frame = self._filter_first_year(frame, _as_int(first_year))
        frame = self._filter_minimum_songs(frame, _as_int(minimum_songs))
        frame = self._filter_label(frame, _text(label))
        ordered = self._order(frame, measure)
        return (
            ordered.head(MAX_RESULTS)
            .drop(
                columns=[column for column in ordered.columns if column.startswith("_")]
            )
            .to_dict("records")
        )

    def _filter_text(self, frame: pd.DataFrame, query: str | None) -> pd.DataFrame:
        """Keep artists whose casefolded name contains the casefolded query.

        :param frame: Prepared summary rows
        :param query: Text typed by the user
        :return: Rows whose name contains the query literally
        """
        text = _text(query)
        if text is None:
            return frame
        needle = text.strip().casefold()
        return _select(frame, frame[_FOLD].map(lambda folded: needle in folded))

    def _filter_first_year(self, frame: pd.DataFrame, year: int | None) -> pd.DataFrame:
        """Keep artists whose all-time first observation fell in the given year.

        :param frame: Prepared summary rows
        :param year: Parsed year, or None for no filter
        :return: Rows whose artist first appears in that year
        """
        if year is None:
            return frame
        return _select(
            frame, frame[_NAME].map(lambda name: self._first_years.get(name) == year)
        )

    def _filter_minimum_songs(
        self, frame: pd.DataFrame, minimum: int | None
    ) -> pd.DataFrame:
        """Keep artists with at least the given number of unique songs.

        :param frame: Prepared summary rows
        :param minimum: Parsed minimum, or None for no filter
        :return: Rows with a unique song count of at least the minimum
        """
        if minimum is None:
            return frame
        songs = pd.to_numeric(frame[_SONGS], errors="coerce")
        return _select(frame, songs >= minimum)

    def _filter_label(self, frame: pd.DataFrame, label: str | None) -> pd.DataFrame:
        """Keep artists with any credited row carrying the label.

        :param frame: Prepared summary rows
        :param label: Label name, or None for no filter
        :return: Rows whose artist carries that label in the selected period
        """
        if label is None:
            return frame
        return _select(
            frame,
            frame[_NAME].map(
                lambda name: label in self._labels_by_artist.get(name, ())
            ),
        )

    def _order(self, frame: pd.DataFrame, measure: str) -> pd.DataFrame:
        """Sort rows by the chosen measure, then casefolded name, then exact name.

        :param frame: Filtered summary rows
        :param measure: 'plays' or 'time'; anything else falls back to time
        :return: Sorted copy of the rows
        """
        primary = _SORT_PLAYS if measure == "plays" else _SORT_MS
        return frame.sort_values(
            by=[primary, _FOLD, _NAME],
            ascending=[False, True, True],
            kind="mergesort",
        )
