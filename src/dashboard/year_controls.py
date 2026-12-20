"""Shared exclusive year buttons for the ranking tabs."""

from dash import html

from src.dashboard.theme import ACCENT, BLACK, CARD_BG, CARD_BORDER, TEXT_SECONDARY

_BUTTON_STYLE = {
    "padding": "8px 16px",
    "border": f"1px solid {CARD_BORDER}",
    "borderRadius": "6px",
    "cursor": "pointer",
    "fontSize": "14px",
    "fontWeight": "600",
    "marginRight": "8px",
    "marginBottom": "8px",
    "backgroundColor": CARD_BG,
    "color": TEXT_SECONDARY,
}
_ACTIVE_BUTTON_STYLE = {
    **_BUTTON_STYLE,
    "backgroundColor": ACCENT,
    "color": BLACK,
    "border": f"1px solid {ACCENT}",
}


def create_year_buttons(years: list[int], prefix: str) -> html.Div:
    """Build the initially unselected year buttons for a ranking tab.

    :param years: Years to display, in order
    :param prefix: Tab-specific prefix for button IDs
    :return: Flex row of year buttons
    """
    return html.Div(
        [
            html.Button(
                str(year),
                id={"type": f"{prefix}-year-btn", "index": year},
                n_clicks=0,
                style=_BUTTON_STYLE,
            )
            for year in years
        ],
        style={
            "display": "flex",
            "flexWrap": "wrap",
            "marginBottom": "16px",
            "marginTop": "8px",
        },
    )
