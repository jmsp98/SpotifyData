"""Concentration of the artist-credit rows used in artist rankings."""

import pandas as pd
from dash import html

from src.dashboard.theme import TEXT_SECONDARY, WHITE


def build_artist_concentration(expanded_plays: pd.DataFrame) -> html.Section:
    """Describe leading artists' shares of ranked artist-credit rows.

    :param expanded_plays: Selected period's expanded qualifying plays
    :return: Concentration measures and their definitions
    """
    counts = expanded_plays.groupby("artistName").size().sort_values(ascending=False)
    total = int(counts.sum())
    if total:
        measures = []
        for limit in (5, 10):
            cutoff = counts.iloc[min(limit, len(counts)) - 1]
            leading = counts[counts >= cutoff]
            credits = int(leading.sum())
            measures.append(
                html.P(
                    f"Top {limit}: {credits:,} of {total:,} artist-credit rows "
                    f"({credits / total:.1%}) belong to the leading {len(leading):,} "
                    f"{'artist' if len(leading) == 1 else 'artists'}, "
                    "including cutoff ties."
                )
            )
    else:
        measures = [
            html.P(
                "No ranked artist-credit rows in this period; shares are unavailable."
            )
        ]

    return html.Section(
        [
            html.H2("Artist concentration", id="artist-concentration-heading"),
            html.P(
                "Artists are ranked by the same expanded qualifying-play counts as the "
                "artist table. For each share, the numerator is the rows credited to "
                "the leading artists; the denominator is all ranked artist-credit rows "
                "in the selected period. All artists tied at fifth or tenth are included; "
                "if fewer artists are available, all are included."
            ),
            html.P(
                "A qualifying play is an included record from 30 seconds to one hour, "
                "regardless of the export's skip flag. Shorter records count towards "
                "listening time, not plays; unknown durations and overlong records are "
                "excluded. Dates use UTC record ends. Imported history may be incomplete "
                "or contain duplicates.",
                style={"color": TEXT_SECONDARY},
            ),
            html.P(
                "The main name comes from the record's album-artist field; featured and "
                "remix artists are inferred from song titles and can be missing or "
                "mistaken. A play can produce multiple artist-credit rows, including "
                "repeated credits for the same artist. These shares are not a share of "
                "distinct plays or listening time. Names are grouped exactly as in the "
                "artist ranking; missing names are excluded from its denominator."
            ),
            *measures,
        ],
        id="artist-concentration",
        style={"color": WHITE, "overflowWrap": "anywhere"},
        **{"aria-labelledby": "artist-concentration-heading"},
    )
