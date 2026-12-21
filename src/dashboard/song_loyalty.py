"""Song-based repeat and concentration insights for selected records."""

import pandas as pd
from dash import html

from src.dashboard.theme import TEXT_SECONDARY, WHITE
from src.pipeline.constants import MAX_PLAY_MS, MIN_PLAY_MS


def build_song_loyalty(records: pd.DataFrame) -> html.Section:
    """Describe repeats and leading-song concentration using reported song IDs.

    :param records: Included, unexpanded records in the selected period
    :return: Measures and their definitions
    """
    durations = pd.to_numeric(records["msPlayed"], errors="coerce")
    plays = records.loc[durations.between(MIN_PLAY_MS, MAX_PLAY_MS)]
    identifiers = records.get("spotifyTrackURI", pd.Series(None, index=records.index))
    identifiers = identifiers.map(
        lambda value: (
            value.strip() if isinstance(value, str) and value.strip() else None
        )
    )
    play_identifiers = identifiers.loc[plays.index]
    counts = play_identifiers.dropna().value_counts()
    identified, total = int(counts.sum()), len(plays)
    explanation = html.P(
        "A qualifying play is an included record from 30 seconds to one hour, "
        "regardless of the export's skip flag. Repeat and concentration use play "
        "counts; listening time also includes skips. Unknown durations and overlong "
        "records are excluded. Dates use UTC record ends. Imported history may be "
        "incomplete or contain duplicates.",
        style={"color": TEXT_SECONDARY},
    )
    coverage = html.P(
        f"{identified:,} of {total:,} qualifying plays have a song ID. "
        "Only nonblank reported song IDs are used below; plays without one are "
        "excluded from both measures. Each ID is a song, independently of artist "
        "credits; different IDs are treated as different songs. Unlike these measures, "
        "the Songs rankings group by processed song and artist names. Different "
        "releases of the same song may have different IDs, so the results can differ."
    )
    if not identified:
        measures = [
            html.P(
                "No identified qualifying plays in this period; measures are unavailable."
            )
        ]
    else:
        repeated = int((counts >= 2).sum())
        songs = len(counts)
        cutoff = counts.iloc[min(10, songs) - 1]
        leading = counts[counts >= cutoff]
        top_plays = int(leading.sum())
        measures = [
            html.P(
                f"Repeat: {repeated:,} of {songs:,} songs were played at least twice "
                f"({repeated / songs:.1%}). The denominator is all identified songs "
                "with at least one qualifying play in this period."
            ),
            html.P(
                f"Concentration: {top_plays:,} of {identified:,} identified qualifying plays "
                f"({top_plays / identified:.1%}) belong to the leading {len(leading):,} "
                "songs including ties. The leading 10 songs by qualifying plays are "
                "included, plus all songs tied at tenth; if fewer than 10 songs are "
                "identified, all are included."
            ),
        ]
    measures.extend(_build_song_returns(records, plays, identifiers, counts))
    return html.Section(
        [
            html.H2("Repeat listening and concentration"),
            explanation,
            coverage,
            *measures,
        ],
        id="song-loyalty",
        style={"color": WHITE, "overflowWrap": "anywhere"},
    )


def _build_song_returns(
    records: pd.DataFrame,
    plays: pd.DataFrame,
    identifiers: pd.Series,
    counts: pd.Series,
) -> list:
    """Compare dated qualifying plays for the most played identified songs.

    :param records: Included records in the selected period
    :param plays: Qualifying plays in the same period
    :param identifiers: Cleaned song IDs aligned to included records
    :param counts: Qualifying play counts per identified song
    :return: Observation span, definitions and comparison table
    """
    dates = pd.to_datetime(
        records.get("timestamp", pd.Series(pd.NaT, index=records.index)),
        utc=True,
        format="mixed",
        errors="coerce",
    )
    dated = dates.dropna()
    if dated.empty:
        span = (
            "Observation span of all included records: no dated records in this period."
        )
    else:
        span = (
            f"Observation span of all included records: {dated.min():%d %B %Y} "
            f"to {dated.max():%d %B %Y} "
            "(first and last UTC record-end dates in the selected period, "
            "including records for other songs and below the qualifying-play threshold)."
        )

    if counts.empty:
        return [html.H3("Returning and peak listening"), html.P(span)]

    selected = plays.copy()
    selected["_song_id"] = identifiers.loc[plays.index]
    selected["_date"] = pd.to_datetime(
        selected.get("timestamp", pd.Series(pd.NaT, index=selected.index)),
        utc=True,
        format="mixed",
        errors="coerce",
    )
    # Break play-count ties by ID, without displaying the ID in the dashboard.
    leading_ids = sorted(counts.index, key=lambda song_id: (-counts[song_id], song_id))[
        :10
    ]
    durations = pd.to_numeric(records["msPlayed"], errors="coerce")
    time_by_song = (
        durations.where(durations.between(0, MAX_PLAY_MS)).groupby(identifiers).sum()
    )
    rows = []
    for song_id in leading_ids:
        song = selected.loc[selected["_song_id"] == song_id]
        track = next(
            (
                value
                for value in song.get("trackName", [])
                if isinstance(value, str) and value.strip()
            ),
            "Unknown song",
        )
        artist = next(
            (
                value
                for value in song.get("artistName", [])
                if isinstance(value, str) and value.strip()
            ),
            "Unknown artist",
        )
        song_dates = song["_date"].dropna()
        if song_dates.empty:
            active_days = active_months = peak = "Unavailable"
        else:
            months = song_dates.dt.strftime("%Y-%m")
            month_counts = months.value_counts().sort_index()
            peak_month = month_counts.idxmax()
            active_days = f"{song_dates.dt.date.nunique():,}"
            active_months = f"{months.nunique():,}"
            peak_count = month_counts[peak_month]
            peak = f"{pd.Timestamp(peak_month):%B %Y}: {peak_count:,} "
            peak += "play" if peak_count == 1 else "plays"
        rows.append(
            html.Tr(
                [
                    html.Td(value)
                    for value in (
                        track,
                        artist,
                        f"{len(song):,}",
                        f"{time_by_song.get(song_id, 0) / 60000:,.2f}",
                        active_days,
                        active_months,
                        peak,
                    )
                ]
            )
        )

    return [
        html.H3("Returning and peak listening"),
        html.P(span),
        html.P(
            "Active days and months count distinct UTC calendar days and months "
            "with a qualifying play. Peak month is the calendar month with the most "
            "qualifying plays within the selected period, including partial months; "
            "the earliest month is shown when tied. Undated plays "
            "are included in totals but excluded from date measures. "
            "The observation span is not a guarantee of complete history."
        ),
        html.P(
            "Listening minutes sum included records for the same song ID from zero "
            "to one hour, including skips under 30 seconds; unknown durations and "
            "overlong records are excluded. Minutes are rounded to two decimal places."
        ),
        html.P(
            "Showing up to 10 identified songs with the most qualifying plays; "
            "ties at the limit are ordered by song ID. Names and artists are the "
            "first nonblank values in qualifying records for each ID, possibly from "
            "different records. Different IDs may have the same name."
        ),
        html.Div(
            html.Table(
                [
                    html.Thead(
                        html.Tr(
                            [
                                html.Th(label, scope="col")
                                for label in (
                                    "Song",
                                    "Artist",
                                    "Qualifying plays",
                                    "Listening minutes",
                                    "Active days",
                                    "Active months",
                                    "Peak month",
                                )
                            ]
                        )
                    ),
                    html.Tbody(rows),
                ]
            ),
            style={"overflowX": "auto"},
        ),
    ]
