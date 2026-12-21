"""Artists rankings for the shared period and its constituent years."""

from typing import Callable

import pandas as pd
from dash import Input, Output, html

from src.dashboard.theme import TEXT_SECONDARY
from src.dashboard.year_controls import (
    create_year_buttons,
    create_year_panels,
    register_year_controls,
)
from src.dashboard.components import (
    create_ranked_table,
    create_section_header,
    format_number,
    rank_top_artists,
)
from src.pipeline.discovery_analytics import (
    calculate_discovery_outcomes_from_plays,
    prepare_discovery_plays,
)
from src.pipeline.period import select_period, select_period_records

_TOP_N = 10


class ArtistsTab:
    """Artists tab with period and per-year top-10 tables.

    Year tables are shown on button click, one at a time.

    :param data: Pipeline output dictionary
    :param period_provider: Optional shared period data provider
    """

    def __init__(
        self, data: dict, *, period_provider: Callable[..., dict] | None = None
    ) -> None:
        self._data = data
        self._period_provider = period_provider
        self._expanded = data["expanded_valid_plays"]
        self._expanded_records = data["expanded_records"]
        self._artist_year = data["plays_per_artist_year"]
        self._artist_day = data["plays_per_artist_day"]
        self._years = [int(y) for y in sorted(self._expanded["year"].unique())]
        self._discovery_cache: tuple[pd.DataFrame, pd.DataFrame] | None = None

    def get_layout(self) -> html.Div:
        """Build the Artists tab layout.

        :return: Div containing all artist tables
        """
        return html.Div(
            [
                html.Div(id="artist-discoveries"),
                html.Div(self._build_results(), id="artists-results"),
            ]
        )

    def _build_results(self, period: str = "all") -> list:
        """Build ranking tables from this instance's selected data.

        :param period: Selection type, used to label the overall ranking
        :return: Tables and initially hidden year controls
        """
        return [
            create_section_header(
                "All-Time Top 10 Artists"
                if period == "all"
                else "Top 10 Artists in Selected Period"
            ),
            self._build_period_table(),
            create_section_header("Top 10 Artists by Year"),
            create_year_buttons(self._years, "artists"),
            create_year_panels(self._years, "artists", self._build_year_table),
        ]

    def register_callbacks(self, app) -> None:
        """Register period refresh and exclusive year controls once.

        :param app: Dash app instance
        """

        @app.callback(
            Output("artist-discoveries", "children"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
        )
        def update_discoveries(period, year, start_date, end_date):
            records = self._data["expanded_records"][["artistName", "timestamp"]].copy()
            records["timestamp"] = pd.to_datetime(
                records["timestamp"], utc=True, format="mixed", errors="coerce"
            )
            observation_times = pd.to_datetime(
                self._data["records"]["timestamp"],
                utc=True,
                format="mixed",
                errors="coerce",
            )
            observation_start = observation_times.min()
            observation_end = observation_times.max()
            names = records["artistName"]
            records = records.loc[
                names.map(lambda name: isinstance(name, str) and bool(name.strip()))
                & records["timestamp"].notna()
            ]
            first = records.groupby("artistName", as_index=False)["timestamp"].min()
            try:
                selected = select_period_records(
                    first, period, year=year, start_date=start_date, end_date=end_date
                ).sort_values(["timestamp", "artistName"])
            except ValueError:
                return html.Div(
                    "Choose a valid date range.", style={"color": TEXT_SECONDARY}
                )
            rows = [
                [str(index), row.artistName, row.timestamp.strftime("%d %B %Y")]
                for index, row in enumerate(selected.itertuples(index=False), 1)
            ]
            return html.Div(
                [
                    create_section_header(
                        "Artist first appearances in imported history"
                    ),
                    html.P(
                        "First dated appearance across all included imported history, shown "
                        "when its UTC record end date falls in the selected period. "
                        "Imported history may be incomplete, so earlier listening may be missing. "
                        "Includes short and zero-duration records, not just plays; records "
                        "with unknown duration, overlong records and undated records are excluded. "
                        "An artist may have appeared earlier in an excluded record. "
                        "The main name comes from the record's album-artist field. "
                        "Featured and remix credits are inferred from song titles and can be "
                        "missing or mistaken: featured group names may be split, and remix "
                        "artists are only recognised when a main artist name from the imported "
                        "history matches part of the remix description. Names that match exactly are grouped, "
                        "which can combine different artists with the same name; different "
                        "spellings can appear separately.",
                        style={"color": TEXT_SECONDARY},
                    ),
                    (
                        html.Div(
                            create_ranked_table(
                                headers=["#", "Artist", "First appearance (UTC)"],
                                rows_data=rows,
                                title=(
                                    "First appearances across all imported history"
                                    if period == "all"
                                    else "First appearances in selected period"
                                ),
                            ),
                            style={
                                "overflowX": "auto",
                                "maxHeight": "480px",
                                "overflowY": "auto",
                            },
                            role="region",
                            tabIndex=0,
                            **{"aria-label": "Artist first appearances"},
                        )
                        if rows
                        else html.P(
                            (
                                "No artist first appearances in imported history."
                                if period == "all"
                                else "No artist first appearances in this period."
                            ),
                            style={"color": TEXT_SECONDARY},
                        )
                    ),
                    self._build_discovery_outcomes(
                        selected, observation_start, observation_end
                    ),
                ],
                style={"marginBottom": "24px"},
            )

        @app.callback(
            Output("artists-results", "children"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
        )
        def update_artists(
            period: str, year: int | None, start_date: str | None, end_date: str | None
        ) -> list | html.Div:
            try:
                if self._period_provider is None:
                    data = select_period(
                        self._data,
                        period,
                        year=year,
                        start_date=start_date,
                        end_date=end_date,
                    )
                else:
                    data = self._period_provider(
                        period, year=year, start_date=start_date, end_date=end_date
                    )
            except ValueError:
                return html.Div(
                    "Choose a valid date range.", style={"color": TEXT_SECONDARY}
                )
            except KeyError:
                return html.Div(
                    "Dates are unavailable for this listening history.",
                    style={"color": TEXT_SECONDARY},
                )
            tab = self if period == "all" else ArtistsTab(data)
            if period != "all" and tab._expanded.empty:
                return html.Div(
                    "No included listening with qualifying plays in this period.",
                    style={"color": TEXT_SECONDARY},
                )
            return tab._build_results(period)

        register_year_controls(app, "artists")

    def _build_discovery_outcomes(
        self,
        first: pd.DataFrame,
        observation_start: pd.Timestamp,
        observation_end: pd.Timestamp,
    ) -> html.Div:
        """Explain outcomes for the selected full-history observation cohort.

        :param first: First observations selected by UTC date
        :param observation_start: Earliest included record timestamp
        :param observation_end: Latest included record timestamp
        :return: Breakthrough and follow-up results and their limitations
        """
        source = self._data["records"][
            ["artistName", "timestamp", "msPlayed", "featuredArtist", "remixArtist"]
        ]
        cached = self._discovery_cache
        if cached is None or not source.equals(cached[0]):
            snapshot = source.copy(deep=True)
            plays = prepare_discovery_plays(snapshot)
            cached = (snapshot, plays)
            self._discovery_cache = cached
        outcomes = calculate_discovery_outcomes_from_plays(
            first, cached[1], observation_end
        )
        rows = []
        for row in outcomes.itertuples(index=False):
            statuses = [
                "Insufficient follow-up" if pd.isna(value) else "Yes" if value else "No"
                for value in (row.return_30, row.return_90)
            ]
            rows.append(
                [
                    row.artistName,
                    row.timestamp.strftime("%d %B %Y"),
                    (
                        row.breakthrough.strftime("%d %B %Y")
                        if pd.notna(row.breakthrough)
                        else "Not observed"
                    ),
                    *statuses,
                ]
            )
        summaries = []
        for label, column in (
            ("0 to 30 days", "return_30"),
            ("30 to 90 days", "return_90"),
        ):
            eligible = outcomes[column].dropna()
            returned = int(eligible.sum())
            summaries.append(
                f"{label}: {returned} of {len(eligible)} eligible artists returned; "
                f"{len(outcomes) - len(eligible)} had insufficient follow-up."
            )
        window = (
            f"{observation_start:%d %B %Y %H:%M:%S} to "
            f"{observation_end:%d %B %Y %H:%M:%S} UTC"
            if pd.notna(observation_start) and pd.notna(observation_end)
            else "Unavailable"
        )
        return html.Div(
            [
                create_section_header("Artist breakthrough and return"),
                html.P(f"Included record observation window: {window}."),
                html.P(
                    "The cohort is the first appearances above, selected by their first "
                    "dated included record across all imported history, not first-ever listening. "
                    "A qualifying play is an included record of at least 30 seconds; "
                    "unknown-duration, overlong and undated records are excluded. "
                    "Artist credits use the same inferred names described above. Each "
                    "included source record counts once per artist, even if credited "
                    "multiple times; overlapping imports can still increase play counts."
                ),
                html.P(
                    "Breakthrough is the first play ending a rolling 30 exact-day window "
                    "with at least five qualifying plays on at least two UTC dates. "
                    "The window excludes its start and includes its end. Not observed "
                    "does not mean it could not occur later."
                ),
                html.P(
                    "A return is at least one qualifying play after the first appearance "
                    "in the stated window: more than 0 and up to 30 exact days, or more "
                    "than 30 and up to 90 exact days. The appearance itself does not count. "
                    "Each denominator includes only cohort artists whose window ends by "
                    "the last included record; others have insufficient follow-up, even if "
                    "a return has already been seen. The last record is only an observation "
                    "limit, not proof of continuous coverage; missing imports can hide plays."
                ),
                html.P(
                    "Outcomes use all imported history, including records after the selected "
                    "period. They describe what was observed later, not what was known at "
                    "the time of first appearance."
                ),
                *[html.P(summary) for summary in summaries],
                (
                    html.Div(
                        create_ranked_table(
                            headers=[
                                "Artist",
                                "First appearance (UTC)",
                                "Breakthrough (UTC)",
                                "Return 0-30 days",
                                "Return 30-90 days",
                            ],
                            rows_data=rows,
                            title="Outcomes for first appearances in the selected period",
                        ),
                        style={
                            "overflowX": "auto",
                            "maxHeight": "480px",
                            "overflowY": "auto",
                        },
                        role="region",
                        tabIndex=0,
                        **{"aria-label": "Artist breakthrough and return outcomes"},
                    )
                    if rows
                    else html.P("No first appearances in this cohort.")
                ),
            ],
            style={"color": TEXT_SECONDARY, "marginTop": "24px"},
        )

    # ── Table builders ───────────────────────────────────────────────────

    def _build_period_table(self) -> html.Div:
        """Build the selected period's top 10 artists table.

        Columns: Rank, Artist, Plays, Hours, Most Played Song, Most Played Year.

        :return: Styled table Div
        """
        agg = rank_top_artists(self._expanded, n=_TOP_N)
        times = self._expanded_records.groupby("artistName")["msPlayed"].sum()
        agg["mins"] = agg["artistName"].map(times)

        top_names = agg["artistName"].tolist()

        # Most played year per artist
        year_df = self._artist_year[self._artist_year["artistName"].isin(top_names)]
        best_year = (
            year_df.sort_values("plays", ascending=False)
            .drop_duplicates("artistName")
            .set_index("artistName")["year"]
        )

        # Most played song per artist, with its main artist where relevant
        artist_songs = self._expanded[self._expanded["artistName"].isin(top_names)]
        song_counts = (
            artist_songs.groupby(["artistName", "trackName"])
            .size()
            .reset_index(name="song_plays")
        )
        best_song_df = song_counts.sort_values(
            "song_plays", ascending=False
        ).drop_duplicates("artistName")
        best_song = best_song_df.set_index("artistName")["trackName"]
        best_song_plays = best_song_df.set_index("artistName")["song_plays"]

        # For each best song, find if artist is featured/remix and get main artist
        best_song_main_artist: dict[str, str] = {}
        for _, brow in best_song_df.iterrows():
            aname = brow["artistName"]
            tname = brow["trackName"]
            matches = artist_songs[
                (artist_songs["artistName"] == aname)
                & (artist_songs["trackName"] == tname)
            ]
            if not matches.empty:
                first = matches.iloc[0]
                role = first.get("artist_role", "main")
                orig = first.get("originalArtistName", "")
                if role != "main" and orig and orig != aname:
                    best_song_main_artist[aname] = orig

        rows = []
        for rank, (_, row) in enumerate(agg.iterrows(), 1):
            name = row["artistName"]
            plays = format_number(int(row["plays"]))
            hours = f"{row['mins'] / 60_000 / 60:.1f}h"
            song_name = str(best_song.get(name, "—"))
            song_pl = int(best_song_plays.get(name, 0))
            if song_name != "—":
                main_art = best_song_main_artist.get(name)
                if main_art:
                    song_name = f"{song_name} — {main_art}"
            yr_val = best_year.get(name)
            yr_str = str(int(yr_val)) if yr_val is not None else "—"
            valid = isinstance(name, str) and bool(name.strip())
            button = html.Button(
                name,
                id={
                    "type": "ranking-lookup",
                    "kind": "artist",
                    "artist": str(name),
                    "track": "",
                },
                n_clicks=0,
                type="button",
                disabled=not valid,
                className="ranking-lookup-button",
                title="Open in Lookup" if valid else "Artist profile unavailable",
                **{
                    "aria-label": (
                        f"View {name} in Lookup"
                        if valid
                        else f"Lookup unavailable for {name}"
                    )
                },
            )
            name_cell = (
                button
                if valid
                else html.Span(
                    [
                        button,
                        html.Span(
                            " Lookup unavailable: artist name is missing.",
                            tabIndex=0,
                            **{
                                "aria-label": "Lookup unavailable: artist name is missing."
                            },
                        ),
                    ]
                )
            )
            rows.append([str(rank), name_cell, plays, hours, song_name, yr_str])

        return create_ranked_table(
            headers=[
                "#",
                "Artist",
                "Plays",
                "Hours",
                "Most Played Song",
                "Most Played Year",
            ],
            rows_data=rows,
        )

    def _build_year_table(self, year: int) -> html.Div:
        """Build the top 10 artists table for a single year.

        Columns: Rank, Artist, Plays, Hours, Most Played Song, Most Played Day.

        :param year: The year to filter on
        :return: Styled table Div
        """
        year_plays = self._expanded[self._expanded["year"] == year]
        agg = rank_top_artists(self._expanded, n=_TOP_N, year=year)
        records = self._expanded_records[self._expanded_records["year"] == year]
        times = records.groupby("artistName")["msPlayed"].sum()
        agg["mins"] = agg["artistName"].map(times)

        top_names = agg["artistName"].tolist()

        # Most played song per artist for this year — with play count and main artist
        artist_year_plays = year_plays[year_plays["artistName"].isin(top_names)]
        song_counts = (
            artist_year_plays.groupby(["artistName", "trackName"])
            .size()
            .reset_index(name="song_plays")
        )
        best_song_df = song_counts.sort_values(
            "song_plays", ascending=False
        ).drop_duplicates("artistName")
        best_song = best_song_df.set_index("artistName")["trackName"]
        best_song_plays = best_song_df.set_index("artistName")["song_plays"]

        # For each best song, find if artist is featured/remix and get main artist
        best_song_main_artist: dict[str, str] = {}
        for _, brow in best_song_df.iterrows():
            aname = brow["artistName"]
            tname = brow["trackName"]
            matches = artist_year_plays[
                (artist_year_plays["artistName"] == aname)
                & (artist_year_plays["trackName"] == tname)
            ]
            if not matches.empty:
                first = matches.iloc[0]
                role = first.get("artist_role", "main")
                orig = first.get("originalArtistName", "")
                if role != "main" and orig and orig != aname:
                    best_song_main_artist[aname] = orig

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
            song_name = str(best_song.get(name, "—"))
            song_pl = int(best_song_plays.get(name, 0))
            if song_name != "—":
                main_art = best_song_main_artist.get(name)
                if main_art:
                    song_name = f"{song_name} — {main_art}"
            day_val = best_day.get(name)
            day_str = day_val.strftime("%B %d") if pd.notna(day_val) else "—"
            rows.append([str(rank), name, plays, hours, song_name, day_str])

        return create_ranked_table(
            headers=[
                "#",
                "Artist",
                "Plays",
                "Hours",
                "Most Played Song",
                "Most Played Day",
            ],
            rows_data=rows,
        )
