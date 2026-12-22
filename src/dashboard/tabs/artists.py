"""Artists rankings for the shared period and its constituent years."""

from typing import Callable

import pandas as pd
from dash import Input, Output, dcc, html

from src.dashboard.artist_concentration import build_artist_concentration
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
_DISCOVERY_ROW_LIMIT = 100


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
        self._discovery_cache: (
            tuple[pd.DataFrame, pd.DataFrame, tuple, pd.Timestamp, pd.Timestamp] | None
        ) = None

    def get_layout(self) -> html.Div:
        """Build the Artists tab layout.

        :return: Div containing all artist tables
        """
        return html.Div(
            [
                html.Label(
                    "Search first appearances by artist",
                    htmlFor="artist-discovery-search",
                ),
                dcc.Input(
                    id="artist-discovery-search",
                    type="search",
                    value="",
                    debounce=True,
                    placeholder="Artist name",
                ),
                html.Label("Results page", htmlFor="artist-discovery-page"),
                dcc.Input(
                    id="artist-discovery-page",
                    type="number",
                    min=1,
                    step=1,
                    value=1,
                    debounce=True,
                ),
                html.P(
                    "Enter a page number to browse both tables; out-of-range pages show the nearest available page."
                ),
                html.Div(id="artist-discoveries"),
                html.Div(self._build_results(), id="artists-results"),
            ]
        )

    def _build_results(self, period: str = "all") -> list:
        """Build ranking tables from this instance's selected data.

        :param period: Selection type, used to label the overall ranking
        :return: Tables and initially hidden year controls
        """
        if self._expanded.empty:
            return [
                build_artist_concentration(self._expanded),
                html.Div(
                    "No included listening with qualifying plays in this period.",
                    style={"color": TEXT_SECONDARY},
                ),
            ]
        return [
            build_artist_concentration(self._expanded),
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
            Output("artist-discovery-page", "value"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
            Input("artist-discovery-search", "value"),
            Input("artist-discovery-page", "value"),
        )
        def update_discoveries(period, year, start_date, end_date, search, page):
            outcomes, observation_start, observation_end = self._discovery_results()
            try:
                selected = select_period_records(
                    outcomes,
                    period,
                    year=year,
                    start_date=start_date,
                    end_date=end_date,
                ).sort_values(["timestamp", "artistName"])
            except ValueError:
                return (
                    html.Div(
                        "Choose a valid date range.", style={"color": TEXT_SECONDARY}
                    ),
                    1,
                )
            query = search.strip().casefold() if isinstance(search, str) else ""
            matching = selected.loc[
                selected["artistName"]
                .map(lambda name: query in name.casefold())
                .astype(bool)
            ]
            page_count = max(
                1, (len(matching) + _DISCOVERY_ROW_LIMIT - 1) // _DISCOVERY_ROW_LIMIT
            )
            if type(page) is int or (type(page) is float and page.is_integer()):
                page = min(max(int(page), 1), page_count)
            else:
                page = 1
            offset = (page - 1) * _DISCOVERY_ROW_LIMIT
            page_matches = matching.iloc[offset : offset + _DISCOVERY_ROW_LIMIT]
            rows = [
                [str(index), row.artistName, row.timestamp.strftime("%d %B %Y")]
                for index, row in enumerate(
                    page_matches.itertuples(index=False), offset + 1
                )
            ]
            return (
                html.Div(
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
                        self._discovery_limit_notice(
                            len(matching), len(selected), page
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
                                    "No artist names match this search."
                                    if len(selected) and query
                                    else (
                                        "No artist first appearances in imported history."
                                        if period == "all"
                                        else "No artist first appearances in this period."
                                    )
                                ),
                                style={"color": TEXT_SECONDARY},
                            )
                        ),
                        self._build_discovery_outcomes(
                            selected, observation_start, observation_end, matching, page
                        ),
                    ],
                    style={"marginBottom": "24px"},
                ),
                page,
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
            return tab._build_results(period)

        register_year_controls(app, "artists")

    def _discovery_results(self) -> tuple[pd.DataFrame, pd.Timestamp, pd.Timestamp]:
        """Calculate full-history results once per exact input snapshot.

        :return: Independent outcome frame and included-record observation bounds
        """
        source = self._data["records"][
            ["artistName", "timestamp", "msPlayed", "featuredArtist", "remixArtist"]
        ]
        expanded = self._data["expanded_records"][["artistName", "timestamp"]]
        cached = self._discovery_cache
        # Compare snapshots because shared frames can be replaced or edited in place.
        if cached is None or not (
            cached[0].equals(source) and cached[1].equals(expanded)
        ):
            records = expanded.copy()
            records["timestamp"] = pd.to_datetime(
                records["timestamp"], utc=True, format="mixed", errors="coerce"
            )
            names = records["artistName"]
            records = records.loc[
                names.map(lambda name: isinstance(name, str) and bool(name.strip()))
                & records["timestamp"].notna()
            ]
            first = records.groupby("artistName", as_index=False)["timestamp"].min()
            times = pd.to_datetime(
                source["timestamp"], utc=True, format="mixed", errors="coerce"
            )
            start, end = times.min(), times.max()
            outcomes = calculate_discovery_outcomes_from_plays(
                first, prepare_discovery_plays(source), end
            )
            cached = (
                source.copy(deep=True),
                expanded.copy(deep=True),
                tuple(outcomes.itertuples(index=False, name=None)),
                start,
                end,
            )
            self._discovery_cache = cached
        return (
            pd.DataFrame(
                cached[2],
                columns=[
                    "artistName",
                    "timestamp",
                    "breakthrough",
                    "return_30",
                    "return_90",
                ],
            ),
            cached[3],
            cached[4],
        )

    @staticmethod
    def _discovery_limit_notice(matches: int, total: int, page: int = 1) -> html.P:
        """Describe the displayed search results and any truncation.

        :param matches: Number of matching artists
        :param total: Number of artists in the selected cohort
        :param page: One-based page of matching artists
        :return: Search result and truncation notice
        """
        return html.P(
            f"Showing {min(max(0, matches - (page - 1) * _DISCOVERY_ROW_LIMIT), _DISCOVERY_ROW_LIMIT)} of {matches} matching "
            f"artists ({total} in the cohort), ordered by first appearance and name. "
            f"Page {page} of {max(1, (matches + _DISCOVERY_ROW_LIMIT - 1) // _DISCOVERY_ROW_LIMIT)}."
        )

    def _build_discovery_outcomes(
        self,
        outcomes: pd.DataFrame,
        observation_start: pd.Timestamp,
        observation_end: pd.Timestamp,
        matching: pd.DataFrame | None = None,
        page: int = 1,
    ) -> html.Div:
        """Explain outcomes for the selected full-history observation cohort.

        :param outcomes: Full-history outcomes selected by first observation UTC date
        :param observation_start: Earliest included record timestamp
        :param observation_end: Latest included record timestamp
        :param matching: Search matches, or None to display the full cohort
        :param page: One-based page of matching artists
        :return: Breakthrough and follow-up results and their limitations
        """
        if matching is None:
            matching = outcomes
        rows = []
        offset = (page - 1) * _DISCOVERY_ROW_LIMIT
        for row in matching.iloc[offset : offset + _DISCOVERY_ROW_LIMIT].itertuples(
            index=False
        ):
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
                        else (
                            "Insufficient observation"
                            if pd.isna(row.timestamp)
                            or pd.isna(observation_end)
                            or observation_end < row.timestamp + pd.Timedelta(days=30)
                            else "Not observed"
                        )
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
                    "The cohort contains all artists whose first dated included record "
                    "across imported history falls in the selected period, not first-ever listening. "
                    "A qualifying play is an included record of at least 30 seconds; "
                    "unknown-duration, overlong and undated records are excluded. "
                    "Artist credits use the same inferred names described above. Each "
                    "included source record counts once per artist, even if credited "
                    "multiple times; overlapping imports can still increase play counts."
                ),
                html.P(
                    "Breakthrough is the first qualifying play on or after first appearance "
                    "ending a rolling 30 exact-day window with at least five qualifying plays "
                    "on at least two UTC dates, counting plays from first appearance onwards. "
                    "The window excludes its start and includes its end. If no breakthrough "
                    "is seen, less than 30 exact days from first appearance to the last "
                    "included record is labelled insufficient observation; otherwise it is "
                    "not observed. It could still occur later."
                ),
                html.P(
                    "A return is at least one qualifying play after the first appearance "
                    "in the stated window: more than 0 and up to 30 exact days, or more "
                    "than 30 and up to 90 exact days. The appearance itself does not count. "
                    "Summaries cover the full cohort, regardless of search or table limits. "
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
                self._discovery_limit_notice(len(matching), len(outcomes), page),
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
                    else html.P(
                        "No artist names match this search."
                        if len(outcomes)
                        else "No first appearances in this cohort."
                    )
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
