"""UTC time-of-day profile for one Discogs label against all included listening."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.pipeline.constants import MAX_PLAY_MS
from src.pipeline.hourly import allocate_hourly_utc

ALL_CLASSIFIED = "__all_classified__"
ALL_CLASSIFIED_LABEL = "All classified listening"
_EPOCH = pd.Timestamp("1970-01-01", tz="UTC")


@dataclass(frozen=True)
class GenreClockExclusions:
    """Counts of period records left out of a time-of-day profile.

    :param missing_timestamp: Records without a usable UTC end timestamp
    :param invalid_duration: Records with a missing, non-numeric, negative or boolean duration, or one reaching before 1970
    :param over_one_hour: Records with a duration strictly greater than one hour
    """

    missing_timestamp: int = 0
    invalid_duration: int = 0
    over_one_hour: int = 0


@dataclass(frozen=True)
class GenreClock:
    """Hourly UTC totals for a selected label, all listening and unclassified listening.

    :param hours: One row per UTC hour, with minutes and shares; shares are NaN where no listening occurred
    :param exclusions: Records left out before allocation
    :param included: Number of records allocated to the profile
    """

    hours: pd.DataFrame
    exclusions: GenreClockExclusions
    included: int

    @property
    def classified_minutes(self) -> float:
        """Classified listening across the whole profile, in minutes.

        :return: All listening minus unclassified listening
        """
        return float(
            self.hours["all_minutes"].sum() - self.hours["unclassified_minutes"].sum()
        )

    @property
    def all_minutes(self) -> float:
        """All included listening in the profile, in minutes.

        :return: Sum of all hourly minutes
        """
        return float(self.hours["all_minutes"].sum())


def _label_set(value: object) -> set[str]:
    """Return the non-blank label names carried by one record.

    :param value: List, tuple or set of labels, or any other missing value
    :return: Set of label names
    """
    if not isinstance(value, (list, tuple, set)):
        return set()
    return {item for item in value if isinstance(item, str) and item.strip()}


def _label_sets(records: pd.DataFrame, labels: str) -> list[set[str]]:
    """Return label sets for each record in a frame.

    :param records: Records, possibly lacking the label column
    :param labels: Discogs field, either styles or genres
    :return: One label set per record, in row order
    """
    if labels not in records.columns:
        return [set() for _ in range(len(records))]
    return [_label_set(value) for value in records[labels].tolist()]


def label_options(records: pd.DataFrame, labels: str) -> list[str]:
    """List labels present in the records, most listening time first.

    :param records: Included records, unexpanded
    :param labels: Discogs field, either styles or genres
    :return: Label names ordered by listening time, then name
    """
    usable, _ = _usable_mask(records)
    records = records.loc[usable]
    totals: dict[str, float] = {}
    if records.empty:
        return []
    durations = pd.to_numeric(records["msPlayed"]).tolist()
    for names, duration in zip(_label_sets(records, labels), durations):
        if duration == 0:
            continue
        for name in names:
            totals[name] = totals.get(name, 0.0) + float(duration)
    return sorted(totals, key=lambda name: (-totals[name], name))


def _usable_mask(records: pd.DataFrame) -> tuple[pd.Series, GenreClockExclusions]:
    """Mark records that allocate_hourly_utc accepts, and count the rest.

    :param records: Included records, unexpanded
    :return: Boolean mask of usable records and the exclusion counts
    """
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
    raw = (
        records["msPlayed"]
        if "msPlayed" in records.columns
        else pd.Series(np.nan, index=records.index, dtype="object")
    )
    is_bool = raw.map(lambda value: isinstance(value, (bool, np.bool_)))
    durations = pd.to_numeric(raw, errors="coerce").astype("float64")
    missing = timestamps.isna()
    before_epoch = timestamps.lt(
        _EPOCH
        + pd.to_timedelta(
            durations.clip(lower=0, upper=MAX_PLAY_MS).fillna(0), unit="ms"
        )
    )
    invalid = ~missing & (
        ~np.isfinite(durations) | durations.lt(0) | is_bool | before_epoch
    )
    overlong = ~missing & ~invalid & durations.gt(MAX_PLAY_MS)
    usable = ~missing & ~invalid & ~overlong
    return usable, GenreClockExclusions(
        missing_timestamp=int(missing.sum()),
        invalid_duration=int(invalid.sum()),
        over_one_hour=int(overlong.sum()),
    )


def _hourly_ms(records: pd.DataFrame) -> np.ndarray:
    """Sum allocated listening into 24 UTC hour totals across all dates.

    :param records: Usable records, unexpanded
    :return: Array of 24 millisecond totals
    """
    allocated = allocate_hourly_utc(records)
    return (
        allocated.groupby("hour")["listening_ms"]
        .sum()
        .reindex(range(24), fill_value=0.0)
        .to_numpy(dtype="float64")
    )


def build_genre_clock(records: pd.DataFrame, labels: str, selection: str) -> GenreClock:
    """Profile one label, or all classified listening, by UTC hour.

    Allocation happens on unexpanded records, before artist credit expansion,
    so a record with several labels counts in full towards each of them. The
    share denominator is all included listening in the hour, including
    unclassified listening. Hours with no listening have NaN shares rather than
    zero. Absolute minutes are summed over every date in the selected records.

    :param records: Included records for the selected period, unexpanded
    :param labels: Discogs field, either styles or genres
    :param selection: A label name, or ALL_CLASSIFIED for any classified listening
    :return: Hourly profile with exclusion counts
    """
    usable, exclusions = _usable_mask(records)
    valid = records.loc[usable]
    sets = _label_sets(valid, labels)
    classified = np.array([bool(names) for names in sets], dtype=bool)
    if selection == ALL_CLASSIFIED:
        selected = classified
    else:
        selected = np.array([selection in names for names in sets], dtype=bool)

    all_ms = _hourly_ms(valid)
    unclassified_ms = _hourly_ms(valid.loc[~classified])
    selected_ms = _hourly_ms(valid.loc[selected])
    has_listening = all_ms > 0
    with np.errstate(divide="ignore", invalid="ignore"):
        share = np.where(
            has_listening, selected_ms / np.where(has_listening, all_ms, 1), np.nan
        )
        unclassified_share = np.where(
            has_listening, unclassified_ms / np.where(has_listening, all_ms, 1), np.nan
        )
    hours = pd.DataFrame(
        {
            "hour": range(24),
            "time_of_day": [f"{hour:02d}:00" for hour in range(24)],
            "selected_minutes": selected_ms / 60000,
            "all_minutes": all_ms / 60000,
            "unclassified_minutes": unclassified_ms / 60000,
            "share": share,
            "unclassified_share": unclassified_share,
        }
    )
    return GenreClock(hours=hours, exclusions=exclusions, included=int(usable.sum()))
