"""Songs rankings for the shared period and its constituent years.

UI feedback round: year tables hidden behind clickable buttons. Only one
year visible at a time. "Hours" column added to year tables.
"""

from typing import Callable

import pandas as pd
from dash import ALL, Input, Output, State, ctx, html
from dash.exceptions import PreventUpdate

from src.dashboard.theme import TEXT_SECONDARY, WHITE
from src.dashboard.song_loyalty import build_song_loyalty
from src.dashboard.year_controls import (
    _ACTIVE_BUTTON_STYLE,
    _BUTTON_STYLE,
    create_year_buttons,
)
from src.dashboard.components import (
    create_ranked_table,
    create_section_header,
    format_number,
    rank_top_songs,
)
from src.pipeline.period import select_period

_TOP_N = 10


class SongsTab:
    """Songs tab with period and per-year top-10 tables.

    Year tables are shown on button click, one at a time.

    :param data: Pipeline output dictionary
    :param period_provider: Optional shared period data provider
    """

    def __init__(
        self, data: dict, *, period_provider: Callable[..., dict] | None = None
    ) -> None:
        self._data = data
        self._period_provider = period_provider
        self._plays_per_song = data["plays_per_song"]
        self._plays_per_year = data["plays_per_year"]
        self._valid_plays = data["valid_plays"]
        self._records = data["records"]
        self._years = [int(y) for y in sorted(self._plays_per_year["year"].unique())]

    def get_layout(self) -> html.Div:
        """Build the Songs tab layout.

        :return: Div containing all song tables
        """
        return html.Div(
            [
                html.H2(
                    "Songs",
                    style={
                        "color": WHITE,
                        "marginBottom": "20px",
                        "fontWeight": "700",
                    },
                ),
                html.Div(self._build_results(), id="songs-results"),
            ]
        )

    def get_shell(self) -> html.Div:
        """Wait for the shared period before displaying song results.

        :return: Placeholder populated by the period callback
        """
        return html.Div(html.Div("Loading listening data...", id="songs-results"))

    def _build_results(self, period: str = "all") -> list:
        """Build rankings and year controls for this instance's data.

        :param period: Selection type used to label the overall ranking
        :return: Tables and initially hidden year controls
        """
        year_buttons = create_year_buttons(self._years, "songs")

        year_panels = []
        for year in self._years:
            year_panels.append(
                html.Div(
                    self._build_year_table(year),
                    id={"type": "songs-year-panel", "index": year},
                    style={"display": "none"},
                )
            )

        return [
            build_song_loyalty(self._records),
            create_section_header(
                "All-Time Top 10 Songs"
                if period == "all"
                else "Top 10 Songs in Selected Period"
            ),
            self._build_all_time_table(),
            create_section_header("Top 10 Songs by Year"),
            year_buttons,
            html.Div(year_panels, id="songs-year-container"),
        ]

    def register_callbacks(self, app) -> None:
        """Register period refresh and exclusive year controls.

        :param app: Dash app instance
        """

        @app.callback(
            Output("songs-results", "children"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
        )
        def update_songs(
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
            tab = self if period == "all" else SongsTab(data)
            if period != "all" and tab._valid_plays.empty:
                return html.Div(
                    [
                        build_song_loyalty(tab._records),
                        html.Div(
                            "No included listening with qualifying plays in this period."
                        ),
                    ],
                    style={"color": TEXT_SECONDARY},
                )
            return tab._build_results(period)

        @app.callback(
            Output({"type": "songs-year-panel", "index": ALL}, "style"),
            Output({"type": "songs-year-btn", "index": ALL}, "style"),
            Input({"type": "songs-year-btn", "index": ALL}, "n_clicks"),
            State({"type": "songs-year-panel", "index": ALL}, "id"),
            State({"type": "songs-year-btn", "index": ALL}, "id"),
            prevent_initial_call=True,
        )
        def select_year(
            clicks: list[int], panels: list[dict], buttons: list[dict]
        ) -> tuple[list[dict], list[dict]]:
            selected = ctx.triggered_id
            if not isinstance(selected, dict) or not any(clicks or []):
                raise PreventUpdate
            year = selected["index"]
            return (
                [
                    {"display": "block" if panel["index"] == year else "none"}
                    for panel in panels
                ],
                [
                    _ACTIVE_BUTTON_STYLE if button["index"] == year else _BUTTON_STYLE
                    for button in buttons
                ],
            )

    # ── Table builders ───────────────────────────────────────────────────

    def _build_all_time_table(self) -> html.Div:
        """Build the selected period's top 10 songs table.

        Columns: Rank, Song, Artist, Plays, Most Played Year.

        :return: Styled table Div
        """
        top = rank_top_songs(self._plays_per_year, self._plays_per_song, n=_TOP_N)

        # Most played year per song
        year_df = self._plays_per_year.copy()
        top_keys_df = top[["artistName", "trackName"]].drop_duplicates()
        year_filtered = year_df.merge(
            top_keys_df, on=["artistName", "trackName"], how="inner"
        )
        best_year_df = year_filtered.sort_values(
            "plays", ascending=False
        ).drop_duplicates(["artistName", "trackName"])
        best_year = best_year_df.set_index(["artistName", "trackName"])["year"]
        best_year_plays = best_year_df.set_index(["artistName", "trackName"])["plays"]

        # Most played day per song in the selected period
        vp = self._valid_plays.copy()
        vp["date"] = pd.to_datetime(vp["date"])
        vp_filtered = vp.merge(top_keys_df, on=["artistName", "trackName"], how="inner")
        day_counts = (
            vp_filtered.groupby(["artistName", "trackName", "date"])
            .size()
            .reset_index(name="plays")
        )
        best_day_df = day_counts.sort_values("plays", ascending=False).drop_duplicates(
            ["artistName", "trackName"]
        )
        best_day = best_day_df.set_index(["artistName", "trackName"])["date"]
        best_day_plays = best_day_df.set_index(["artistName", "trackName"])["plays"]

        rows = []
        for rank, (_, row) in enumerate(top.iterrows(), 1):
            artist = row["artistName"]
            track = row["trackName"]
            plays = format_number(int(row["plays"]))
            day_val = best_day.get((artist, track))
            if day_val is not None and pd.notna(day_val):
                day_str = day_val.strftime("%B %d, %Y")
            else:
                day_str = "—"
            yr_val = best_year.get((artist, track))
            yr_str = str(int(yr_val)) if yr_val is not None else "—"
            valid = (
                isinstance(artist, str)
                and isinstance(track, str)
                and bool(artist.strip())
                and bool(track.strip())
                and f"{artist}|||{track}".split("|||") == [artist, track]
            )
            button = html.Button(
                track,
                id={
                    "type": "ranking-lookup",
                    "kind": "song",
                    "artist": str(artist),
                    "track": str(track),
                },
                n_clicks=0,
                type="button",
                disabled=not valid,
                className="ranking-lookup-button",
                title="Song profile unavailable" if not valid else "Open in Lookup",
                **{
                    "aria-label": (
                        f"View {track} by {artist} in Lookup"
                        if valid
                        else f"Lookup unavailable for {track} by {artist}"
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
                            " Lookup unavailable: this name cannot be represented safely.",
                            tabIndex=0,
                            **{
                                "aria-label": f"{track} by {artist}: Lookup unavailable because this name cannot be represented safely."
                            },
                        ),
                    ]
                )
            )
            rows.append([str(rank), name_cell, artist, plays, day_str, yr_str])

        return create_ranked_table(
            headers=[
                "#",
                "Song",
                "Artist",
                "Plays",
                "Most Played Day",
                "Most Played Year",
            ],
            rows_data=rows,
        )

    def _build_year_table(self, year: int) -> html.Div:
        """Build the top 10 songs table for a single year.

        Columns: Rank, Song, Artist, Plays, Hours, Most Played Day.

        :param year: The year to filter on
        :return: Styled table Div
        """
        year_songs = rank_top_songs(
            self._plays_per_year, self._plays_per_song, n=_TOP_N, year=year
        )

        # Compute hours from valid_plays for each top song this year
        vp = self._valid_plays[self._valid_plays["year"] == year].copy()
        vp["date"] = pd.to_datetime(vp["date"])

        top_keys_df = year_songs[["artistName", "trackName"]].drop_duplicates()
        vp_filtered = vp.merge(top_keys_df, on=["artistName", "trackName"], how="inner")

        # Hours per song include skips, while day counts remain play-only.
        time_records = self._records[self._records["year"] == year].merge(
            top_keys_df, on=["artistName", "trackName"], how="inner"
        )
        song_hours = (
            time_records.groupby(["artistName", "trackName"])["msPlayed"]
            .sum()
            .reset_index()
        )
        song_hours["hours"] = song_hours["msPlayed"] / 60_000 / 60
        hours_map = song_hours.set_index(["artistName", "trackName"])["hours"]

        # Most played day per song this year
        day_counts = (
            vp_filtered.groupby(["artistName", "trackName", "date"])
            .size()
            .reset_index(name="plays")
        )
        best_day_df = day_counts.sort_values("plays", ascending=False).drop_duplicates(
            ["artistName", "trackName"]
        )
        best_day = best_day_df.set_index(["artistName", "trackName"])["date"]
        best_day_plays = best_day_df.set_index(["artistName", "trackName"])["plays"]

        rows = []
        for rank, (_, row) in enumerate(year_songs.iterrows(), 1):
            artist = row["artistName"]
            track = row["trackName"]
            plays = format_number(int(row["plays"]))
            hrs = hours_map.get((artist, track), 0.0)
            hours_str = f"{hrs:.1f}h"
            day_val = best_day.get((artist, track))
            if day_val is not None and pd.notna(day_val):
                dp = int(best_day_plays.get((artist, track), 0))
                day_str = f"{day_val.strftime('%B %d')} — {dp} plays"
            else:
                day_str = "—"
            rows.append([str(rank), track, artist, plays, hours_str, day_str])

        return create_ranked_table(
            headers=["#", "Song", "Artist", "Plays", "Hours", "Most Played Day"],
            rows_data=rows,
        )
