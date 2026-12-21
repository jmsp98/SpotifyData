"""Breakthrough and follow-up for a full-history first-observation cohort."""

import pandas as pd

from src.pipeline.aggregations import Aggregator
from src.pipeline.constants import MIN_PLAY_MS


def prepare_discovery_plays(records: pd.DataFrame) -> pd.DataFrame:
    """Expand full-history credits and retain each source play once per artist.

    Temporary row identities preserve independent identical source records.

    :param records: Full-history included unexpanded records with artist credits
    :return: Dated qualifying artist plays with artistName and UTC timestamp
    """
    source = records[
        ["artistName", "timestamp", "msPlayed", "featuredArtist", "remixArtist"]
    ].copy()
    source["_discovery_record_id"] = range(len(source))
    plays = Aggregator(source, source)._expand_dataframe(source)
    plays = plays.loc[plays["msPlayed"] >= MIN_PLAY_MS].drop_duplicates(
        ["_discovery_record_id", "artistName"]
    )
    plays["timestamp"] = pd.to_datetime(
        plays["timestamp"], utc=True, format="mixed", errors="coerce"
    )
    return plays.dropna(subset=["timestamp"])[["artistName", "timestamp"]]


def calculate_discovery_outcomes(
    first: pd.DataFrame, records: pd.DataFrame, observation_end: pd.Timestamp
) -> pd.DataFrame:
    """Calculate outcomes using full-history included unexpanded records.

    :param first: Full-history first observations, with artistName and timestamp
    :param records: Full-history included unexpanded records with artist credits
    :param observation_end: Last dated included record across all artists, in UTC
    :return: Cohort with breakthrough timestamp and nullable return statuses
    """
    return calculate_discovery_outcomes_from_plays(
        first, prepare_discovery_plays(records), observation_end
    )


def calculate_discovery_outcomes_from_plays(
    first: pd.DataFrame, plays: pd.DataFrame, observation_end: pd.Timestamp
) -> pd.DataFrame:
    """Describe outcomes using full-history plays from prepare_discovery_plays.

    Breakthrough is the first play ending a 30 exact-day window, exclusive of
    its start, containing five plays on two UTC dates. Follow-up windows are
    (0, 30] and (30, 90] days after first observation. Return status is unknown
    when the observation date is missing or the global end is too early.

    :param first: Full-history first observations, with artistName and timestamp
    :param plays: Full-history result of prepare_discovery_plays
    :param observation_end: Last dated included record across all artists, in UTC
    :return: Cohort with breakthrough timestamp and nullable return statuses
    """
    cohort = first[["artistName", "timestamp"]].copy()
    cohort["timestamp"] = pd.to_datetime(
        cohort["timestamp"], utc=True, format="mixed", errors="coerce"
    )
    if cohort.empty:
        return cohort.assign(breakthrough=pd.NaT, return_30=None, return_90=None)
    plays = plays[plays["artistName"].isin(cohort["artistName"])]
    groups = {
        artist: pd.DatetimeIndex(group["timestamp"].sort_values())
        for artist, group in plays.groupby("artistName", sort=False)
    }
    observation_end = pd.to_datetime(observation_end, utc=True, errors="coerce")
    outcomes = []
    for row in cohort.itertuples(index=False):
        if pd.isna(row.timestamp):
            outcomes.append((pd.NaT, None, None))
            continue
        timestamps = groups.get(row.artistName, pd.DatetimeIndex([], tz="UTC"))
        timestamps = timestamps[timestamps >= row.timestamp]
        breakthrough = pd.NaT
        if len(timestamps):
            ends = timestamps.unique()
            starts = timestamps.searchsorted(ends - pd.Timedelta(days=30), side="right")
            counts = timestamps.searchsorted(ends, side="right") - starts
            matches = ends[
                (counts >= 5) & (timestamps[starts].normalize() != ends.normalize())
            ]
            if len(matches):
                breakthrough = matches[0]
        statuses = []
        for start_day, end_day in ((0, 30), (30, 90)):
            start = row.timestamp + pd.Timedelta(days=start_day)
            end = row.timestamp + pd.Timedelta(days=end_day)
            if pd.isna(observation_end) or observation_end < end:
                statuses.append(None)
            else:
                statuses.append(
                    bool(((timestamps > start) & (timestamps <= end)).any())
                )
        outcomes.append((breakthrough, *statuses))
    cohort[["breakthrough", "return_30", "return_90"]] = pd.DataFrame(
        outcomes, index=cohort.index, columns=["breakthrough", "return_30", "return_90"]
    )
    return cohort
