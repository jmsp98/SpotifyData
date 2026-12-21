"""Album rankings for the shared period and its constituent years."""

from typing import Callable

import pandas as pd
from dash import ALL, Input, Output, State, ctx, html
from dash.exceptions import PreventUpdate

from src.dashboard.components import (
    create_ranked_table,
    create_section_header,
    format_number,
    rank_top_albums,
)
from src.dashboard.theme import TEXT_SECONDARY, WHITE
from src.dashboard.year_controls import (
    _ACTIVE_BUTTON_STYLE,
    _BUTTON_STYLE,
    create_year_buttons,
)
from src.pipeline.period import select_period

_TOP_N = 10
_MIN_ALBUM_TRACKS = 5
_ALBUM_KEY = ["albumName", "artistName"]


class AlbumsTab:
    """Albums with at least five distinct tracks in the displayed period.

    :param data: Pipeline output dictionary
    :param period_provider: Optional shared period data provider
    """

    def __init__(
        self, data: dict, *, period_provider: Callable[..., dict] | None = None
    ) -> None:
        self._data = data
        self._period_provider = period_provider
        self._albums_df = data.get("plays_per_album", pd.DataFrame())
        self._albums_year = data.get("plays_per_album_year", pd.DataFrame())
        self._valid_plays = data["valid_plays"]
        self._records = data["records"]
        self._years = (
            [int(year) for year in sorted(self._albums_year["year"].dropna().unique())]
            if not self._albums_year.empty
            else []
        )

    def get_layout(self) -> html.Div:
        """Build the stable Albums tab container.

        :return: Div containing the album results
        """
        return html.Div(self._build_results(), id="albums-results")

    def _build_results(self, period: str = "all") -> list | html.Div:
        """Build tables and initially hidden year controls for this period.

        :param period: Selection type, used to label the overall ranking
        :return: Album tables or an empty-state message
        """
        explanation = html.P(
            "Rankings require at least five different track names with a play of "
            "30 seconds or more in the displayed period. Yearly rankings use only "
            "plays in that year. The Tracks column counts observed names, not a "
            "complete tracklist.",
            style={"color": TEXT_SECONDARY},
        )
        if (
            self._albums_df.empty
            or not (self._albums_df["unique_tracks"] >= _MIN_ALBUM_TRACKS).any()
        ):
            if self._albums_df.empty:
                message = (
                    "No album play data available."
                    if period == "all"
                    else "No album play data available in this period."
                )
            else:
                message = "No albums qualify for the rankings."
            return html.Div(
                [html.Div(message), explanation],
                style={"color": TEXT_SECONDARY},
            )

        panels = [
            html.Div(
                self._build_table(year),
                id={"type": "albums-year-panel", "index": year},
                style={"display": "none"},
            )
            for year in self._years
        ]
        return [
            html.H2(
                "Albums",
                style={"color": WHITE, "marginBottom": "20px", "fontWeight": "700"},
            ),
            explanation,
            create_section_header(
                "All-Time Top 10 Albums"
                if period == "all"
                else "Top 10 Albums in Selected Period"
            ),
            self._build_table(),
            create_section_header("Top 10 Albums by Year"),
            create_year_buttons(self._years, "albums"),
            html.Div(panels, id="albums-year-container"),
        ]

    def register_callbacks(self, app) -> None:
        """Register period refresh and exclusive dynamic year controls.

        :param app: Dash app instance
        """

        @app.callback(
            Output("albums-results", "children"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
        )
        def update_albums(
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
            tab = self if period == "all" else AlbumsTab(data)
            return tab._build_results(period)

        @app.callback(
            Output({"type": "albums-year-panel", "index": ALL}, "style"),
            Output({"type": "albums-year-btn", "index": ALL}, "style"),
            Input({"type": "albums-year-btn", "index": ALL}, "n_clicks"),
            State({"type": "albums-year-panel", "index": ALL}, "id"),
            State({"type": "albums-year-btn", "index": ALL}, "id"),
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

    def _build_table(self, year: int | None = None) -> html.Div:
        """Build a period or year table using matching album and artist pairs.

        :param year: Year within the selected period, or None for the full period
        :return: Styled table or empty-state message
        """
        top = rank_top_albums(
            self._albums_year,
            self._albums_df,
            self._valid_plays,
            n=_TOP_N,
            year=year,
            min_tracks=_MIN_ALBUM_TRACKS,
        )
        if top.empty:
            return html.Div(
                "No qualifying albums this year.", style={"color": TEXT_SECONDARY}
            )

        plays = self._valid_plays
        records = self._records
        if year is not None:
            plays = plays[plays["year"] == year]
            records = records[records["year"] == year]

        tracks = plays.groupby(_ALBUM_KEY)["trackName"].nunique()
        times = records.groupby(_ALBUM_KEY)["msPlayed"].sum()
        songs = (
            plays.groupby(_ALBUM_KEY + ["trackName"])
            .size()
            .reset_index(name="plays")
            .sort_values("plays", ascending=False)
            .drop_duplicates(_ALBUM_KEY)
            .set_index(_ALBUM_KEY)["trackName"]
        )
        if year is None:
            best = (
                self._albums_year.sort_values("plays", ascending=False)
                .drop_duplicates(_ALBUM_KEY)
                .set_index(_ALBUM_KEY)["year"]
                if not self._albums_year.empty
                else pd.Series(dtype="float64")
            )
        else:
            days = plays.assign(date=pd.to_datetime(plays["date"]))
            best = (
                days.groupby(_ALBUM_KEY + ["date"])
                .size()
                .reset_index(name="plays")
                .sort_values("plays", ascending=False)
                .drop_duplicates(_ALBUM_KEY)
                .set_index(_ALBUM_KEY)["date"]
            )

        rows = []
        for rank, (_, row) in enumerate(top.iterrows(), 1):
            key = (row["albumName"], row["artistName"])
            best_value = best.get(key)
            if pd.isna(best_value):
                best_label = "—"
            elif year is None:
                best_label = str(int(best_value))
            else:
                best_label = best_value.strftime("%B %d")
            rows.append(
                [
                    str(rank),
                    *key,
                    format_number(int(row["play_count" if year is None else "plays"])),
                    f"{times.get(key, 0) / 3_600_000:.1f}h",
                    str(int(tracks.get(key, 0))),
                    str(songs.get(key, "—")),
                    best_label,
                ]
            )

        return create_ranked_table(
            headers=[
                "#",
                "Album",
                "Artist",
                "Plays",
                "Hours",
                "Tracks",
                "Most Played Song",
                "Most Played Year" if year is None else "Most Played Day",
            ],
            rows_data=rows,
        )
