"""Reusable UI components for the Spotify dashboard.

Provides factory functions for stat cards, styled data tables, and other
shared Dash layout elements.
"""

from typing import Optional

import dash_bootstrap_components as dbc
from dash import html

from src.dashboard.theme import (
    CARD_BG,
    CARD_BORDER,
    CHART_COLOURS,
    GREEN,
    HIGHLIGHT_CARD_STYLE,
    STAT_CARD_STYLE,
    TEXT_SECONDARY,
    WHITE,
    NEGATIVE_DELTA,
    POSITIVE_DELTA,
)


def create_stat_card(
    title: str,
    value: str,
    subtitle: Optional[str] = None,
    highlight: bool = False,
) -> dbc.Card:
    """Create a single statistic card.

    :param title: Short label displayed above the value (e.g. "Total Hours")
    :param value: Primary metric text (e.g. "4,321")
    :param subtitle: Optional secondary text below the value
    :param highlight: If True, adds a green left-border accent
    :return: Dash Bootstrap Card component
    """
    style = HIGHLIGHT_CARD_STYLE if highlight else STAT_CARD_STYLE

    children = [
        html.P(
            title,
            style={
                "margin": "0",
                "fontSize": "12px",
                "color": TEXT_SECONDARY,
                "textTransform": "uppercase",
                "letterSpacing": "1px",
            },
        ),
        html.H3(
            value,
            style={
                "margin": "4px 0 0 0",
                "fontSize": "28px",
                "fontWeight": "700",
                "color": WHITE,
            },
        ),
    ]

    if subtitle:
        children.append(
            html.P(
                subtitle,
                style={
                    "margin": "4px 0 0 0",
                    "fontSize": "12px",
                    "color": TEXT_SECONDARY,
                },
            )
        )

    return dbc.Card(dbc.CardBody(children, style={"padding": "0"}), style=style)


def create_stat_card_with_delta(
    title: str,
    value: str,
    delta: Optional[str] = None,
    delta_positive: bool = True,
    highlight: bool = False,
) -> dbc.Card:
    """Create a stat card that includes a delta indicator.

    :param title: Short label
    :param value: Primary metric text
    :param delta: Delta text (e.g. "+12%") or None
    :param delta_positive: Whether delta is a positive change
    :param highlight: If True, adds green left-border accent
    :return: Dash Bootstrap Card component
    """
    delta_colour = POSITIVE_DELTA if delta_positive else NEGATIVE_DELTA
    delta_arrow = "^" if delta_positive else "v"

    children = [
        html.P(
            title,
            style={
                "margin": "0",
                "fontSize": "12px",
                "color": TEXT_SECONDARY,
                "textTransform": "uppercase",
                "letterSpacing": "1px",
            },
        ),
        html.Div(
            [
                html.H3(
                    value,
                    style={
                        "margin": "4px 8px 0 0",
                        "fontSize": "28px",
                        "fontWeight": "700",
                        "color": WHITE,
                        "display": "inline-block",
                    },
                ),
                html.Span(
                    f"{delta_arrow} {delta}" if delta else "",
                    style={
                        "fontSize": "14px",
                        "fontWeight": "600",
                        "color": delta_colour,
                    },
                ),
            ]
        ),
    ]

    style = HIGHLIGHT_CARD_STYLE if highlight else STAT_CARD_STYLE
    return dbc.Card(dbc.CardBody(children, style={"padding": "0"}), style=style)


def create_stat_cards_row(cards: list[dbc.Card]) -> dbc.Row:
    """Wrap a list of stat cards into a responsive row.

    :param cards: List of Card components
    :return: Bootstrap Row with equal-width columns
    """
    cols = [dbc.Col(card, className="mb-3") for card in cards]
    return dbc.Row(cols, className="g-3")


def create_section_header(title: str) -> html.H4:
    """Create a styled section header for separating chart groups.

    :param title: Section title text
    :return: Styled H4 element
    """
    return html.H4(
        title,
        style={
            "color": WHITE,
            "marginTop": "32px",
            "marginBottom": "16px",
            "fontWeight": "600",
            "fontSize": "18px",
            "borderBottom": f"1px solid {CARD_BORDER}",
            "paddingBottom": "8px",
        },
    )


def create_chart_container(
    chart_id: str, title: Optional[str] = None, height: str = "400px"
) -> html.Div:
    """Create a styled container for a Plotly chart.

    :param chart_id: Dash component ID for the Graph
    :param title: Optional title above the chart
    :param height: CSS height string
    :return: Styled Div wrapping a dcc.Graph
    """
    from dash import dcc

    children = []
    if title:
        children.append(
            html.H5(
                title,
                style={
                    "color": WHITE,
                    "margin": "0 0 8px 0",
                    "fontSize": "14px",
                    "fontWeight": "600",
                },
            )
        )

    children.append(
        dcc.Graph(
            id=chart_id,
            config={"displayModeBar": False},
            style={"height": height},
        )
    )

    return html.Div(
        children,
        style={
            "backgroundColor": CARD_BG,
            "borderRadius": "8px",
            "padding": "16px",
            "border": f"1px solid {CARD_BORDER}",
            "marginBottom": "16px",
        },
    )


def create_dropdown(
    dropdown_id: str,
    options: list[dict],
    value: object = None,
    placeholder: str = "Select...",
    multi: bool = False,
    searchable: bool = True,
) -> html.Div:
    """Create a styled dropdown component.

    :param dropdown_id: Dash component ID
    :param options: List of dicts with 'label' and 'value' keys
    :param value: Default selected value(s)
    :param placeholder: Placeholder text when nothing is selected
    :param multi: Allow multiple selections
    :param searchable: Allow text search within options
    :return: Styled Div containing a dcc.Dropdown
    """
    from dash import dcc

    return html.Div(
        dcc.Dropdown(
            id=dropdown_id,
            options=options,
            value=value,
            placeholder=placeholder,
            multi=multi,
            searchable=searchable,
            style={
                "backgroundColor": CARD_BG,
                "color": WHITE,
            },
        ),
        style={"marginBottom": "16px"},
    )


def format_hours(total_hours: float) -> str:
    """Format a float of hours into a human-readable string.

    :param total_hours: Total listening hours
    :return: Formatted string like "42d 5h 23m"
    """
    total_minutes = int(total_hours * 60)
    days = total_minutes // (60 * 24)
    remaining = total_minutes % (60 * 24)
    hours = remaining // 60
    minutes = remaining % 60

    parts = []
    if days > 0:
        parts.append(f"{days}d")
    if hours > 0 or days > 0:
        parts.append(f"{hours}h")
    parts.append(f"{minutes}m")
    return " ".join(parts)


def format_number(value: int) -> str:
    """Format an integer with comma separators.

    :param value: Number to format
    :return: Comma-separated string (e.g. "12,345")
    """
    return f"{value:,}"


def format_song_label(track_name: str, artist_name: str) -> str:
    """Format a song label as two lines for bar chart axes.

    Returns "Song Name (Remix Info)<br>Artist Name" — parenthetical info
    stays with the song title on the first line.

    :param track_name: Track name string
    :param artist_name: Artist name string
    :return: HTML-formatted two-line label
    """
    return f"{track_name.strip()}<br>{artist_name.strip()}"


def create_ranked_table(
    headers: list[str],
    rows_data: list[list[str]],
    title: Optional[str] = None,
) -> html.Div:
    """Create a styled ranked table with optional title.

    Each row in *rows_data* is a list of cell strings. The first cell is
    treated as the rank column (green, bold).

    :param headers: Column header strings
    :param rows_data: List of rows, each a list of cell values
    :param title: Optional title displayed above the table
    :return: Styled Div containing the table
    """
    header_cells = [
        html.Th(h, style={"color": TEXT_SECONDARY, "padding": "8px 12px"})
        for h in headers
    ]
    thead = html.Thead(
        html.Tr(header_cells, style={"borderBottom": f"2px solid {CARD_BORDER}"})
    )

    body_rows = []
    for row in rows_data:
        cells = []
        for j, cell_val in enumerate(row):
            if j == 0:
                # Rank column
                style = {
                    "color": GREEN,
                    "fontWeight": "700",
                    "padding": "8px 12px",
                    "width": "40px",
                }
            elif j == 1:
                # Name column
                style = {
                    "color": WHITE,
                    "fontWeight": "600",
                    "padding": "8px 12px",
                }
            else:
                style = {"color": TEXT_SECONDARY, "padding": "8px 12px"}
            cells.append(html.Td(str(cell_val), style=style))
        body_rows.append(
            html.Tr(cells, style={"borderBottom": f"1px solid {CARD_BORDER}"})
        )

    table = html.Table(
        [thead, html.Tbody(body_rows)],
        style={
            "width": "100%",
            "borderCollapse": "collapse",
            "fontSize": "14px",
        },
    )

    children = []
    if title:
        children.append(
            html.H5(
                title,
                style={
                    "color": WHITE,
                    "margin": "0 0 12px 0",
                    "fontSize": "16px",
                    "fontWeight": "600",
                },
            )
        )
    children.append(table)

    return html.Div(
        children,
        style={
            "backgroundColor": CARD_BG,
            "borderRadius": "8px",
            "padding": "16px",
            "border": f"1px solid {CARD_BORDER}",
            "overflowX": "auto",
            "marginBottom": "16px",
        },
    )


def generate_bar_colours(n: int) -> list[str]:
    """Generate a list of varied colours for bar charts.

    Uses the CHART_COLOURS palette, cycling if needed, to avoid monotone
    green bars across all charts (Item 2).

    :param n: Number of colours needed
    :return: List of hex colour strings
    """
    return [CHART_COLOURS[i % len(CHART_COLOURS)] for i in range(n)]


def generate_gradient_colours(
    base_hex: str, n: int, lightness_range: tuple[float, float] = (0.3, 0.9)
) -> list[str]:
    """Generate a gradient of shades from a single base colour.

    Useful for single-category bar charts where items should be visually
    distinct but thematically unified.

    :param base_hex: Base colour hex string (e.g. "#1DB954")
    :param n: Number of shades to generate
    :param lightness_range: (min, max) lightness factors (0-1)
    :return: List of hex colour strings
    """
    import colorsys

    # Parse hex
    base_hex = base_hex.lstrip("#")
    r, g, b = int(base_hex[:2], 16), int(base_hex[2:4], 16), int(base_hex[4:6], 16)
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)

    min_l, max_l = lightness_range
    colours = []
    for i in range(n):
        factor = min_l + (max_l - min_l) * i / max(n - 1, 1)
        new_v = min(1.0, v * factor / 0.6)  # scale relative to base brightness
        new_s = min(1.0, s * (1.0 - 0.3 * (factor - 0.6)))  # desaturate lighter
        r2, g2, b2 = colorsys.hsv_to_rgb(h, max(0, new_s), new_v)
        colours.append(f"#{int(r2 * 255):02x}{int(g2 * 255):02x}{int(b2 * 255):02x}")

    return colours


# ── Shared ranking helpers ───────────────────────────────────────────────────


def rank_top_artists(
    expanded: "pd.DataFrame",
    n: int = 10,
    year: int | None = None,
) -> "pd.DataFrame":
    """Rank top N artists by play count from expanded_valid_plays.

    :param expanded: expanded_valid_plays DataFrame
    :param n: Number of artists to return
    :param year: If given, filter to this year first
    :return: DataFrame with columns [artistName, plays, mins]
    """
    import pandas as pd

    df = expanded[expanded["year"] == year] if year is not None else expanded
    agg = (
        df.groupby("artistName")
        .agg(plays=("artistName", "size"), mins=("msPlayed", "sum"))
        .reset_index()
    )
    return agg.nlargest(n, "plays")


def rank_top_songs(
    plays_per_year: "pd.DataFrame",
    plays_per_song: "pd.DataFrame",
    n: int = 10,
    year: int | None = None,
) -> "pd.DataFrame":
    """Rank top N songs by play count.

    :param plays_per_year: Per-song-per-year DataFrame (artistName, trackName, year, plays)
    :param plays_per_song: All-time per-song DataFrame (artistName, trackName, play_count)
    :param n: Number of songs to return
    :param year: If given, use plays_per_year filtered to this year
    :return: DataFrame with columns [artistName, trackName, plays]
    """
    if year is not None:
        df = plays_per_year[plays_per_year["year"] == year]
        return df.nlargest(n, "plays")
    else:
        top = plays_per_song.nlargest(n, "play_count").copy()
        top = top.rename(columns={"play_count": "plays"})
        return top


def rank_top_albums(
    albums_year: "pd.DataFrame",
    albums_all: "pd.DataFrame",
    valid_plays: "pd.DataFrame",
    n: int = 10,
    year: int | None = None,
    min_tracks: int = 5,
) -> "pd.DataFrame":
    """Rank top N albums by play count, filtered to min unique tracks.

    Albums are uniquely identified by (albumName, artistName) pairs.
    When *year* is given, the unique-tracks filter is applied per-year
    (only tracks listened to in that year count).

    :param albums_year: Per-album-per-year DataFrame
    :param albums_all: All-time plays_per_album DataFrame (with unique_tracks)
    :param valid_plays: Valid plays DataFrame (for per-year track counting)
    :param n: Number of albums to return
    :param year: If given, filter to this year
    :param min_tracks: Minimum unique tracks threshold
    :return: DataFrame with top albums
    """
    import pandas as pd

    if year is not None:
        year_albums = (
            albums_year[albums_year["year"] == year]
            if not albums_year.empty
            else pd.DataFrame()
        )
        if year_albums.empty:
            return pd.DataFrame()
        # Per-year unique track count by (albumName, artistName)
        year_plays = valid_plays[valid_plays["year"] == year]
        track_counts = (
            year_plays.groupby(["albumName", "artistName"])["trackName"]
            .nunique()
            .reset_index(name="year_unique_tracks")
        )
        qualified = set(
            zip(
                track_counts[track_counts["year_unique_tracks"] >= min_tracks][
                    "albumName"
                ],
                track_counts[track_counts["year_unique_tracks"] >= min_tracks][
                    "artistName"
                ],
            )
        )
        filtered = year_albums[
            year_albums.apply(
                lambda r: (r["albumName"], r["artistName"]) in qualified, axis=1
            )
        ]
        return filtered.nlargest(n, "plays")
    else:
        if albums_all.empty:
            return pd.DataFrame()
        filtered = albums_all[albums_all["unique_tracks"] >= min_tracks]
        return filtered.nlargest(n, "play_count")
