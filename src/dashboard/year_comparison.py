"""Artist and song play comparisons for consecutive UTC calendar years."""

import json
from datetime import date
from functools import cached_property

import pandas as pd
from dash import Input, Output, dcc, html

from src.dashboard.theme import CARD_BG, CARD_BORDER, TEXT_SECONDARY, WHITE

_OPTION_LIMIT = 50


class _PreparedComparison:
    """Snapshot of comparison counts, ranks, identities and observed dates."""

    def __init__(self, data: dict) -> None:
        """Prepare dated play counts, first observations and observed boundaries.

        :param data: All-history pipeline results
        """
        self._counts = {}
        self._first = {}
        self._totals = {}
        self._ranks = {}
        self._options = {}
        self._option_lookup = {}
        self._identities = {}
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
            counts = self._counts[kind]
            self._totals[kind] = counts.groupby(level=0).sum()
            self._ranks[kind] = counts.groupby(level=0).rank(
                method="min", ascending=False
            )
            identities = counts.index.droplevel(0).unique()
            self._identities[kind] = set(identities)
            options = []
            for identity in identities:
                parts = [identity] if kind == "artist" else list(identity)
                label = parts[0] if kind == "artist" else f"{parts[1]} - {parts[0]}"
                option = {"label": label, "value": json.dumps(parts)}
                options.append((label.casefold(), option))
            self._options[kind] = sorted(options, key=lambda entry: entry[0])
            self._option_lookup[kind] = {
                option["value"]: option for _, option in options
            }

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


class YearComparison:
    """Compare full rankings without changing the existing year-view rankings."""

    def __init__(self, data: dict) -> None:
        """Retain pipeline results without preparing full-history comparisons.

        :param data: All-history pipeline results
        """
        self._data = data

    @cached_property
    def _prepared(self) -> _PreparedComparison:
        """Prepare comparison data on first use and cache the finished snapshot.

        :return: Dated counts, rankings, options and observation boundaries
        """
        return _PreparedComparison(self._data)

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
                html.P(
                    "Search to find more results; the first 50 matches and your selection are shown."
                ),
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
            Output("year-comparison-item", "value"),
            Input("year-comparison-kind", "value"),
        )
        def reset_item(kind: str) -> None:
            return None

        @app.callback(
            Output("year-comparison-item", "options"),
            Input("year-comparison-kind", "value"),
            Input("year-comparison-item", "search_value"),
            Input("year-comparison-item", "value"),
        )
        def update_options(
            kind: str, search: str | None, item: str | None
        ) -> list[dict]:
            return self.options(kind, search, item)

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

    def options(
        self, kind: str, search: str | None = None, selected: str | None = None
    ) -> list[dict]:
        """Find a bounded set of identities, retaining the current selection.

        :param kind: artist or song
        :param search: Case-insensitive label search
        :param selected: Currently selected JSON identity
        :return: Matching dropdown options with unambiguous JSON identities
        """
        if kind not in ("artist", "song"):
            return []
        prepared = self._prepared
        query = (search or "").casefold().strip()
        result = []
        selected_option = prepared._option_lookup[kind].get(selected)
        for folded_label, option in prepared._options[kind]:
            if query in folded_label:
                result.append(option)
            if len(result) == _OPTION_LIMIT:
                break
        if selected_option and selected_option not in result:
            result.append(selected_option)
        return result

    def _year_stats(self, kind: str, identity: tuple[str, ...], year: int) -> dict:
        """Calculate rank and share against the corresponding full play universe.

        :param kind: artist or song
        :param identity: Artist or artist/song identity
        :param year: UTC calendar year
        :return: Play count, denominator, share and competition rank
        """
        prepared = self._prepared
        key = (year, *identity)
        plays = int(prepared._counts[kind].get(key, 0))
        total = int(prepared._totals[kind].get(year, 0))
        return {
            "plays": plays,
            "total": total,
            "share": plays / total if total else None,
            "rank": int(prepared._ranks[kind].get(key)) if plays else None,
        }

    def _spans_year(self, year: int) -> bool:
        """Check only whether observed history reaches both UTC boundary dates.

        :param year: Calendar year
        :return: Whether its boundary dates fall inside the observed span
        """
        start = date(year, 1, 1)
        end = date(year, 12, 31)
        bounds = self._prepared._bounds
        return bounds is not None and bounds[0] <= start and bounds[1] >= end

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
            if kind not in ("artist", "song") or not isinstance(identity, list):
                raise ValueError
            if len(identity) != (1 if kind == "artist" else 2) or not all(
                isinstance(part, str) for part in identity
            ):
                raise ValueError
            key = identity[0] if kind == "artist" else tuple(identity)
            if key not in self._prepared._identities[kind]:
                raise ValueError
            if (
                isinstance(year, bool)
                or not isinstance(year, int)
                or not 2 <= year <= 9999
            ):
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

        if current["rank"] is None or previous["rank"] is None:
            movement = "Unavailable (a rank is missing in at least one year)"
        else:
            change = previous["rank"] - current["rank"]
            direction = (
                "Unchanged"
                if change == 0
                else f"{'Up' if change > 0 else 'Down'} {abs(change)} rank place{'s' if abs(change) != 1 else ''}"
            )
            movement = f"{direction} (#{previous['rank']} to #{current['rank']})"

        key = identity[0] if kind == "artist" else tuple(identity)
        first = self._prepared._first[kind].get(key)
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
                                    html.Th("Observed imported-history rank"),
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
                    f"Observed rank movement: {movement} "
                    "(observed imported-history ranks; coverage not verified)."
                ),
                (
                    html.P(
                        "Entered the selected year's observed ranking: present in its "
                        "imported-history ranking but not the previous year's. This is "
                        "not necessarily a first observation."
                    )
                    if current["rank"] is not None
                    and previous["rank"] is None
                    and previous["total"] > 0
                    else None
                ),
                html.P(
                    f"First observation in imported history (UTC): {first_text}. This includes skips and is not necessarily a first-ever listen. "
                    "Unknown-duration records are excluded from first observations. Undated records cannot establish a first observation."
                ),
                html.P(
                    f"Share is plays divided by {denominator} in that year; absolute plays measure volume, not share. "
                    "A play is an included record of at least 30 seconds. Artist credits include featured and remix credits, "
                    "including repeated credits; song identity is artist and track. The denominator and ranking include dated plays with a non-missing identity, including empty names. "
                    "These full observed rankings are separate from the year view's top 10. "
                    "Competition ranks are one plus the number of identities with more plays: ties share a rank and leave gaps."
                ),
                html.P(
                    "Years use UTC record end dates, including both boundary dates. Calendar years can differ in length "
                    "(including leap years); partial spans make volumes and ranks less comparable. The observed span runs "
                    "from the earliest to the latest dated included record with a known duration, even if there are gaps. A year within that span "
                    "does not have verified coverage: matching the boundary dates does not prove complete coverage or rule out gaps. "
                    "Movement compares observed ranks, not verified complete years. "
                    "A zero denominator makes share unavailable; a missing rank has no numerical movement. Zeros reflect imported "
                    "records only, not necessarily no listening. Unknown durations, overlong and undated records are excluded."
                ),
            ],
            style={"overflowX": "auto", "fontSize": "13px"},
        )
