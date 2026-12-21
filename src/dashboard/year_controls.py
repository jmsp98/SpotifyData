"""Shared exclusive year buttons for the ranking tabs."""

from collections.abc import Callable

from dash import ALL, Dash, Input, Output, State, ctx, html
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
                type="button",
                **{"aria-pressed": "false"},
            )
            for year in years
        ],
        style={
            "display": "flex",
            "flexWrap": "wrap",
            "marginBottom": "16px",
            "marginTop": "8px",
        },
        role="group",
        **{"aria-label": f"{prefix.capitalize()} rankings by year"},
    )


def create_year_panels(
    years: list[int], prefix: str, build_table: Callable[[int], html.Div]
) -> html.Div:
    """Build hidden year panels around the view's own ranked tables.

    :param years: Years to display, in order
    :param prefix: Tab-specific prefix for panel IDs
    :param build_table: Builder for one year's table
    :return: Container of initially hidden panels
    """
    return html.Div(
        [
            html.Div(
                build_table(year),
                id={"type": f"{prefix}-year-panel", "index": year},
                style={"display": "none"},
            )
            for year in years
        ],
        id=f"{prefix}-year-container",
    )


def register_year_controls(app: Dash, prefix: str) -> None:
    """Register exclusive year selection for a ranking view.

    :param app: Dash app instance
    :param prefix: Tab-specific prefix for button and panel IDs
    """

    @app.callback(
        Output({"type": f"{prefix}-year-panel", "index": ALL}, "style"),
        Output({"type": f"{prefix}-year-btn", "index": ALL}, "style"),
        Output({"type": f"{prefix}-year-btn", "index": ALL}, "aria-pressed"),
        Input({"type": f"{prefix}-year-btn", "index": ALL}, "n_clicks"),
        State({"type": f"{prefix}-year-panel", "index": ALL}, "id"),
        State({"type": f"{prefix}-year-btn", "index": ALL}, "id"),
        prevent_initial_call=True,
    )
    def select_year(
        clicks: list[int], panels: list[dict], buttons: list[dict]
    ) -> tuple[list[dict], list[dict], list[str]]:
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
            ["true" if button["index"] == year else "false" for button in buttons],
        )
