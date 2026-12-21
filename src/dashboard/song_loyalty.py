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
    identifiers = plays.get("spotifyTrackURI", pd.Series(None, index=plays.index))
    identifiers = identifiers.map(
        lambda value: (
            value.strip() if isinstance(value, str) and value.strip() else None
        )
    )
    counts = identifiers.dropna().value_counts()
    identified, total = int(counts.sum()), len(plays)
    explanation = html.P(
        "A qualifying play is an included record from 30 seconds to one hour, "
        "regardless of the export's skip flag. These are play counts, not listening "
        "time, which also includes skips. Unknown durations and overlong records "
        "are excluded. Dates use UTC record ends. Imported history may be incomplete "
        "or contain duplicates.",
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
