"""Artist and song play comparisons for consecutive UTC calendar years."""

import json

import pandas as pd
from dash import Input, Output, dcc, html

from src.dashboard.theme import CARD_BG, CARD_BORDER, TEXT_SECONDARY, WHITE


class YearComparison:
    """Compare full rankings without changing the existing year-view rankings."""

    def __init__(self, data: dict) -> None:
        """Prepare dated play counts, first observations and observed boundaries.

        :param data: All-history pipeline results
        """
        self._counts = {}
        self._first = {}
        for kind, plays_key, records_key, keys in (
            ("artist", "expanded_valid_plays", "expanded_records", ["artistName"]),
            ("song", "valid_plays", "records", ["artistName", "trackName"]),
        ):
            plays = data[plays_key].copy()
            plays["_date"] = pd.to_datetime(
                plays["timestamp"], utc=True, format="mixed", errors="coerce"
            )
            plays = plays.dropna(subset=["_date"])
            plays["_year"] = plays["_date"].dt.year
            self._counts[kind] = plays.groupby(["_year", *keys]).size()

            records = data[records_key].copy()
            records["_date"] = pd.to_datetime(
                records["timestamp"], utc=True, format="mixed", errors="coerce"
            )
            self._first[kind] = records.groupby(keys)["_date"].min()

        dates = pd.to_datetime(
            data["records"]["timestamp"], utc=True, format="mixed", errors="coerce"
        ).dropna()
        self._bounds = (
            (dates.min().date(), dates.max().date()) if not dates.empty else None
        )

    def get_layout(self) -> html.Section:
        """Build controls separate from the existing optional year comparison.

        :return: Comparison panel
        """
        return html.Section(
            [
                html.H3("Artist or song: year on year", style={"color": WHITE}),
                html.P(
                    "Uses the year above and the preceding calendar year, regardless of "
                    "the optional comparison or the shared date filter.",
                    style={"color": TEXT_SECONDARY},
                ),
                html.Label("Compare an artist or song", htmlFor="year-comparison-kind"),
                dcc.Dropdown(
                    id="year-comparison-kind",
                    options=[
                        {"label": "Artist", "value": "artist"},
                        {"label": "Song", "value": "song"},
                    ],
                    value="artist",
                    clearable=False,
                    className="music-in-full-dropdown",
                ),
                html.Label("Artist or song", htmlFor="year-comparison-item"),
                dcc.Dropdown(
                    id="year-comparison-item",
                    placeholder="Search imported history...",
                    className="music-in-full-dropdown",
                ),
                html.Div(id="year-comparison-result", style={"marginTop": "12px"}),
            ],
            style={
                "backgroundColor": CARD_BG,
                "border": f"1px solid {CARD_BORDER}",
                "borderRadius": "10px",
                "padding": "20px",
                "marginBottom": "24px",
                "color": TEXT_SECONDARY,
            },
        )

    def register_callbacks(self, app) -> None:
        """Connect the panel to its own controls and the existing year selector.

        :param app: Dash application
        """

        @app.callback(
            Output("year-comparison-item", "options"),
            Output("year-comparison-item", "value"),
            Input("year-comparison-kind", "value"),
        )
        def update_options(kind: str) -> tuple[list[dict], None]:
            return self.options(kind), None

        @app.callback(
            Output("year-comparison-result", "children"),
            Input("music-in-full-year", "value"),
            Input("year-comparison-kind", "value"),
            Input("year-comparison-item", "value"),
        )
        def update_comparison(
            year: int | None, kind: str, item: str | None
        ) -> html.Div:
            return self.render(year, kind, item)

    def options(self, kind: str) -> list[dict]:
        """List identities with at least one qualifying play in imported history.

        :param kind: artist or song
        :return: Dropdown options with unambiguous JSON identities
        """
        if kind not in self._counts:
            return []
        identities = self._counts[kind].index.droplevel(0).unique()
        result = []
        for identity in identities:
            parts = [identity] if kind == "artist" else list(identity)
            label = parts[0] if kind == "artist" else f"{parts[1]} - {parts[0]}"
            result.append({"label": label, "value": json.dumps(parts)})
        return sorted(result, key=lambda option: option["label"].casefold())

    def _year_stats(self, kind: str, identity: tuple[str, ...], year: int) -> dict:
        """Calculate rank and share against the corresponding full play universe.

        :param kind: artist or song
        :param identity: Artist or artist/song identity
        :param year: UTC calendar year
        :return: Play count, denominator, share and competition rank
        """
        counts = self._counts[kind]
        if year not in counts.index.get_level_values(0):
            return {"plays": 0, "total": 0, "share": None, "rank": None}
        ranked = counts.xs(year, level=0)
        key = identity[0] if kind == "artist" else identity
        plays = int(ranked.get(key, 0))
        total = int(ranked.sum())
        return {
            "plays": plays,
            "total": total,
            "share": plays / total if total else None,
            "rank": int((ranked > plays).sum()) + 1 if plays else None,
        }

    def _spans_year(self, year: int) -> bool:
        """Check only whether observed history reaches both UTC boundary dates.

        :param year: Calendar year
        :return: Whether its boundary dates fall inside the observed span
        """
        start = pd.Timestamp(year=year, month=1, day=1).date()
        end = pd.Timestamp(year=year, month=12, day=31).date()
        return (
            self._bounds is not None
            and self._bounds[0] <= start
            and self._bounds[1] >= end
        )

    def render(self, year: int | None, kind: str, item: str | None) -> html.Div:
        """Render absolute plays, compatible share and defensible rank movement.

        :param year: Selected calendar year
        :param kind: artist or song
        :param item: JSON-encoded identity from the dropdown
        :return: Comparison result and limitations
        """
        if year is None or item is None:
            return html.Div("Select an artist or song to compare consecutive years.")
        try:
            identity = json.loads(item)
            if kind not in self._counts or not isinstance(identity, list):
                raise ValueError
            if len(identity) != (1 if kind == "artist" else 2) or not all(
                isinstance(part, str) for part in identity
            ):
                raise ValueError
            key = identity[0] if kind == "artist" else tuple(identity)
            if key not in self._counts[kind].index.droplevel(0):
                raise ValueError
            if isinstance(year, bool) or not isinstance(year, int):
                raise ValueError
            year = int(year)
            current = self._year_stats(kind, tuple(identity), year)
            previous = self._year_stats(kind, tuple(identity), year - 1)
        except (ValueError, TypeError, OverflowError):
            return html.Div("Comparison unavailable for this selection.")

        def row(label: str, stats: dict, target_year: int) -> html.Tr:
            share = (
                "Unavailable (no plays)"
                if stats["share"] is None
                else f"{stats['share']:.1%}"
            )
            rank = (
                "Not ranked in imported history"
                if stats["rank"] is None
                else f"#{stats['rank']}"
            )
            span = (
                "within observed span"
                if self._spans_year(target_year)
                else "partial observed span"
            )
            return html.Tr(
                [
                    html.Td(f"{label}: {target_year} ({span})"),
                    html.Td(f"{stats['plays']:,}"),
                    html.Td(f"{stats['total']:,}"),
                    html.Td(share),
                    html.Td(rank),
                ]
            )

        key = identity[0] if kind == "artist" else tuple(identity)
        first = self._first[kind].get(key)
        first_text = "Unavailable" if pd.isna(first) else f"{first.day} {first:%B %Y}"
        denominator = (
            "all artist credits on qualifying plays"
            if kind == "artist"
            else "all qualifying song plays"
        )
        return html.Div(
            [
                html.Table(
                    [
                        html.Thead(
                            html.Tr(
                                [
                                    html.Th("Period"),
                                    html.Th("Plays"),
                                    html.Th("Denominator"),
                                    html.Th("Share"),
                                    html.Th("Imported-history rank"),
                                ]
                            )
                        ),
                        html.Tbody(
                            [
                                row("Selected", current, year),
                                row("Previous", previous, year - 1),
                            ]
                        ),
                    ],
                    style={"width": "100%", "color": WHITE},
                ),
                html.P(
                    "Rank movement: Unavailable. The imported history does not verify "
                    "complete coverage of either year, so ranks cannot be compared as "
                    "complete periods. A missing rank is not necessarily a first observation."
                ),
                (
                    html.P(
                        "Present in the selected year's imported-history ranking but not "
                        "the previous year's. This is not necessarily a first observation."
                    )
                    if current["rank"] is not None
                    and previous["rank"] is None
                    and previous["total"] > 0
                    else None
                ),
                html.P(
                    f"First observation in imported history (UTC): {first_text}. This includes skips and is not necessarily a first-ever listen."
                ),
                html.P(
                    f"Share is plays divided by {denominator} in that year; absolute plays measure volume, not share. "
                    "A play is an included record of at least 30 seconds. Artist credits include featured and remix credits, "
                    "including repeated credits; song identity is artist and track. Rankings use all imported plays in each year and competition ranks: ties share a rank and leave gaps."
                ),
                html.P(
                    "Years use UTC record end dates, including both boundary dates. Calendar years can differ in length "
                    "(including leap years); partial spans make volumes and ranks less comparable. An observed span does not "
                    "prove complete coverage or rule out gaps. No plays means share is unavailable; zeros reflect imported "
                    "records only, not necessarily no listening. Unknown durations, overlong and undated records are excluded."
                ),
            ],
            style={"overflowX": "auto", "fontSize": "13px"},
        )
