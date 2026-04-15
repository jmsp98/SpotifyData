"""Artists tab — all-time and per-year top 10 tables.

Phase 4: simplified table-only layout.  All artist data uses
``expanded_valid_plays`` so featured/remix plays count toward totals.
"""

import pandas as pd
from dash import html

from src.dashboard.theme import WHITE
from src.dashboard.components import (
    create_ranked_table,
    create_section_header,
    format_number,
)

_TOP_N = 10


class ArtistsTab:
    """Artists tab with all-time and per-year top-10 tables.

    :param data: Pipeline output dictionary
    """

    def __init__(self, data: dict) -> None:
        self._expanded = data["expanded_valid_plays"]
        self._artist_year = data["plays_per_artist_year"]
        self._artist_day = data["plays_per_artist_day"]

    def get_layout(self) -> html.Div:
        """Build the Artists tab layout.

        :return: Div containing all artist tables
        """
        children: list = [
            html.H2(
                "Artists",
                style={"color": WHITE, "marginBottom": "20px", "fontWeight": "700"},
            ),
            create_section_header("All-Time Top 10 Artists"),
            self._build_all_time_table(),
        ]

        years = sorted(self._expanded["year"].unique())
        for year in years:
            children.append(create_section_header(f"Top 10 Artists — {year}"))
            children.append(self._build_year_table(year))

        return html.Div(children)

    def register_callbacks(self, app) -> None:
        """No callbacks needed for static tables.

        :param app: Dash app instance
        """

    # ── Table builders ───────────────────────────────────────────────────

    def _build_all_time_table(self) -> html.Div:
        """Build the all-time top 10 artists table.

        Columns: Rank, Artist, Plays, Hours, Most Played Year.

        :return: Styled table Div
        """
        # Aggregate from expanded_valid_plays
        agg = (
            self._expanded.groupby("artistName")
            .agg(plays=("artistName", "size"), mins=("msPlayed", "sum"))
            .reset_index()
            .nlargest(_TOP_N, "plays")
        )

        # Most played year per artist
        top_names = agg["artistName"].tolist()
        year_df = self._artist_year[self._artist_year["artistName"].isin(top_names)]
        best_year = (
            year_df.sort_values("plays", ascending=False)
            .drop_duplicates("artistName")
            .set_index("artistName")["year"]
        )

        rows = []
        for rank, (_, row) in enumerate(agg.iterrows(), 1):
            name = row["artistName"]
            plays = format_number(int(row["plays"]))
            hours = f"{row['mins'] / 60_000 / 60:.1f}h"
            yr = str(best_year.get(name, "—"))
            rows.append([str(rank), name, plays, hours, yr])

        return create_ranked_table(
            headers=["#", "Artist", "Plays", "Hours", "Most Played Year"],
            rows_data=rows,
        )

    def _build_year_table(self, year: int) -> html.Div:
        """Build the top 10 artists table for a single year.

        Columns: Rank, Artist, Plays, Hours, Most Played Day.

        :param year: The year to filter on
        :return: Styled table Div
        """
        year_plays = self._expanded[self._expanded["year"] == year]
        agg = (
            year_plays.groupby("artistName")
            .agg(plays=("artistName", "size"), mins=("msPlayed", "sum"))
            .reset_index()
            .nlargest(_TOP_N, "plays")
        )

        top_names = agg["artistName"].tolist()

        # Most played day per artist for this year
        day_df = self._artist_day[
            (self._artist_day["artistName"].isin(top_names))
        ].copy()
        day_df["date"] = pd.to_datetime(day_df["date"])
        day_df = day_df[day_df["date"].dt.year == year]
        best_day = (
            day_df.sort_values("plays", ascending=False)
            .drop_duplicates("artistName")
            .set_index("artistName")["date"]
        )

        rows = []
        for rank, (_, row) in enumerate(agg.iterrows(), 1):
            name = row["artistName"]
            plays = format_number(int(row["plays"]))
            hours = f"{row['mins'] / 60_000 / 60:.1f}h"
            day_val = best_day.get(name)
            day_str = day_val.strftime("%b %d") if pd.notna(day_val) else "—"
            rows.append([str(rank), name, plays, hours, day_str])

        return create_ranked_table(
            headers=["#", "Artist", "Plays", "Hours", "Most Played Day"],
            rows_data=rows,
        )
