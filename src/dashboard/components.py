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
