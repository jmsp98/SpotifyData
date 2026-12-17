"""Shared exclusive year buttons for the ranking tabs."""

import json

from dash import Dash, callback_context, html
from dash.dependencies import Input, Output
from dash.exceptions import PreventUpdate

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


def register_year_controls(app: Dash, years: list[int], prefix: str) -> None:
    """Register exclusive panel selection; repeated clicks keep the panel open.

    :param app: Dash app instance
    :param years: Years with corresponding buttons and panels, in order
    :param prefix: Tab-specific prefix for button and panel IDs
    :return: None
    """
    if not years:
        return

    @app.callback(
        [
            Output({"type": f"{prefix}-year-panel", "index": year}, "style")
            for year in years
        ]
        + [
            Output({"type": f"{prefix}-year-btn", "index": year}, "style")
            for year in years
        ],
        [
            Input({"type": f"{prefix}-year-btn", "index": year}, "n_clicks")
            for year in years
        ],
        prevent_initial_call=True,
    )
    def select_year(*n_clicks_list: int | None) -> list[dict[str, str]]:
        if not callback_context.triggered:
            raise PreventUpdate

        prop_id = callback_context.triggered[0]["prop_id"].rsplit(".", 1)[0]
        clicked_year = json.loads(prop_id)["index"]
        return [
            {"display": "block" if year == clicked_year else "none"} for year in years
        ] + [
            _ACTIVE_BUTTON_STYLE if year == clicked_year else _BUTTON_STYLE
            for year in years
        ]
