"""Main dashboard application — creates the Dash app, sidebar, and tab routing."""

import logging
from typing import Optional

import dash
import dash_bootstrap_components as dbc
from dash import html, dcc, Input, Output, State

from src.dashboard.theme import (
    BLACK,
    CARD_BG,
    CARD_BORDER,
    DARK_SURFACE,
    GREEN,
    SIDEBAR_WIDTH_COLLAPSED,
    SIDEBAR_WIDTH_EXPANDED,
    TEXT_SECONDARY,
    WHITE,
)
from src.dashboard.tabs.overview import OverviewTab
from src.dashboard.tabs.wrapped import WrappedTab
from src.dashboard.tabs.artists import ArtistsTab
from src.dashboard.tabs.songs import SongsTab
from src.dashboard.tabs.albums import AlbumsTab
from src.dashboard.tabs.lookup import LookupTab

logger = logging.getLogger(__name__)

# ── Navigation items ─────────────────────────────────────────────────────────
NAV_ITEMS = [
    {"id": "overview", "label": "Overview", "icon": "bi bi-house-fill"},
    {"id": "wrapped", "label": "Wrapped", "icon": "bi bi-gift-fill"},
    {"id": "artists", "label": "Artists", "icon": "bi bi-person-fill"},
    {"id": "songs", "label": "Songs", "icon": "bi bi-music-note-beamed"},
    {"id": "albums", "label": "Albums", "icon": "bi bi-disc-fill"},
    {"id": "lookup", "label": "Lookup", "icon": "bi bi-search"},
]


class DashboardApp:
    """Spotify Listening History Dashboard.

    Composes a Dash application with a collapsible sidebar, global date-range
    filter, and six content tabs.  Delegates rendering and callback
    registration to individual tab classes.

    :param data: Dictionary of pipeline outputs (DataFrames and objects)
    """

    def __init__(self, data: dict) -> None:
        self._data = data
        self._app = dash.Dash(
            __name__,
            assets_folder=str(
                __import__("pathlib").Path(__file__).resolve().parent.parent.parent
                / "assets"
            ),
            external_stylesheets=[
                dbc.themes.DARKLY,
                dbc.icons.BOOTSTRAP,
            ],
            suppress_callback_exceptions=True,
        )
        self._app.title = "Spotify Dashboard"

        # Initialise tab objects
        self._tabs = {
            "overview": OverviewTab(data),
            "wrapped": WrappedTab(data),
            "artists": ArtistsTab(data),
            "songs": SongsTab(data),
            "albums": AlbumsTab(data),
            "lookup": LookupTab(data),
        }

        self._setup_layout()
        self._register_callbacks()

    # ── Layout ───────────────────────────────────────────────────────────

    def _setup_layout(self) -> None:
        """Build the top-level Dash layout: sidebar + all tab panels.

        All tabs are rendered upfront and shown/hidden via CSS display
        to preserve tab state across navigation (Item 4).
        """
        # Pre-render all tab layouts
        tab_panels = []
        for tab_id, tab_obj in self._tabs.items():
            is_default = tab_id == "overview"
            tab_panels.append(
                html.Div(
                    tab_obj.get_layout(),
                    id=f"tab-panel-{tab_id}",
                    style={"display": "block" if is_default else "none"},
                )
            )

        self._app.layout = html.Div(
            [
                dcc.Store(id="sidebar-collapsed", data=False),
                dcc.Store(id="active-tab", data="overview"),
                dcc.Location(id="url", refresh=False),
                html.Div(
                    [
                        self._build_sidebar(),
                        html.Div(
                            tab_panels,
                            id="page-content",
                            style={
                                "marginLeft": SIDEBAR_WIDTH_EXPANDED,
                                "padding": "24px 32px",
                                "backgroundColor": BLACK,
                                "minHeight": "100vh",
                                "transition": "margin-left 0.3s",
                            },
                        ),
                    ]
                ),
            ],
            style={"backgroundColor": BLACK},
        )

    def _build_sidebar(self) -> html.Div:
        """Build the collapsible sidebar with navigation links and global filter.

        :return: Sidebar Div component
        """
        brand = html.Div(
            [
                html.Img(
                    src="https://storage.googleapis.com/pr-newsroom-wp/1/2023/05/Spotify_Primary_Logo_RGB_Green.png",
                    style={"width": "32px", "height": "32px", "marginRight": "10px"},
                    id="sidebar-logo",
                ),
                html.Span(
                    "Spotify Data",
                    id="sidebar-title",
                    style={
                        "fontSize": "18px",
                        "fontWeight": "700",
                        "color": WHITE,
                    },
                ),
            ],
            style={
                "display": "flex",
                "alignItems": "center",
                "padding": "20px 16px",
                "borderBottom": f"1px solid {CARD_BORDER}",
                "marginBottom": "8px",
            },
        )

        nav_links = []
        for item in NAV_ITEMS:
            nav_links.append(
                html.Div(
                    [
                        html.I(className=item["icon"], style={"fontSize": "18px"}),
                        html.Span(
                            item["label"],
                            className="sidebar-label",
                            style={"marginLeft": "12px", "fontSize": "14px"},
                        ),
                    ],
                    id=f"nav-{item['id']}",
                    n_clicks=0,
                    style={
                        "display": "flex",
                        "alignItems": "center",
                        "padding": "10px 16px",
                        "cursor": "pointer",
                        "borderRadius": "6px",
                        "margin": "2px 8px",
                        "color": TEXT_SECONDARY,
                        "transition": "background-color 0.2s, color 0.2s",
                    },
                )
            )

        collapse_btn = html.Div(
            html.I(
                className="bi bi-chevron-left",
                id="collapse-icon",
                style={"fontSize": "16px"},
            ),
            id="sidebar-toggle",
            n_clicks=0,
            style={
                "display": "flex",
                "alignItems": "center",
                "justifyContent": "center",
                "padding": "10px",
                "cursor": "pointer",
                "borderTop": f"1px solid {CARD_BORDER}",
                "marginTop": "auto",
                "color": TEXT_SECONDARY,
            },
        )

        # Global date-range filter
        date_filter = html.Div(
            [
                html.P(
                    "DATE RANGE",
                    id="date-filter-label",
                    style={
                        "color": TEXT_SECONDARY,
                        "fontSize": "11px",
                        "letterSpacing": "1px",
                        "margin": "0 0 6px 0",
                    },
                ),
                dcc.DatePickerRange(
                    id="global-date-range",
                    style={"fontSize": "12px"},
                    display_format="YYYY-MM-DD",
                ),
            ],
            id="date-filter-container",
            style={
                "padding": "12px 16px",
                "borderTop": f"1px solid {CARD_BORDER}",
                "marginTop": "16px",
            },
        )

        sidebar = html.Div(
            [brand, html.Div(nav_links), date_filter, collapse_btn],
            id="sidebar",
            style={
                "position": "fixed",
                "top": "0",
                "left": "0",
                "bottom": "0",
                "width": SIDEBAR_WIDTH_EXPANDED,
                "backgroundColor": DARK_SURFACE,
                "display": "flex",
                "flexDirection": "column",
                "overflowX": "hidden",
                "transition": "width 0.3s",
                "zIndex": "1000",
            },
        )

        return sidebar

    # ── Callbacks ────────────────────────────────────────────────────────

    def _register_callbacks(self) -> None:
        """Register all application-level Dash callbacks."""
        self._register_sidebar_toggle()
        self._register_navigation()
        self._register_tab_content()

        for tab in self._tabs.values():
            tab.register_callbacks(self._app)

    def _register_sidebar_toggle(self) -> None:
        """Register sidebar collapse / expand callback."""

        @self._app.callback(
            [
                Output("sidebar", "style"),
                Output("page-content", "style"),
                Output("collapse-icon", "className"),
                Output("sidebar-collapsed", "data"),
            ],
            Input("sidebar-toggle", "n_clicks"),
            State("sidebar-collapsed", "data"),
        )
        def toggle_sidebar(n_clicks: int, collapsed: bool):
            if n_clicks == 0:
                raise dash.exceptions.PreventUpdate

            new_collapsed = not collapsed
            if new_collapsed:
                sidebar_style = {
                    "position": "fixed",
                    "top": "0",
                    "left": "0",
                    "bottom": "0",
                    "width": SIDEBAR_WIDTH_COLLAPSED,
                    "backgroundColor": DARK_SURFACE,
                    "display": "flex",
                    "flexDirection": "column",
                    "overflowX": "hidden",
                    "transition": "width 0.3s",
                    "zIndex": "1000",
                }
                content_style = {
                    "marginLeft": SIDEBAR_WIDTH_COLLAPSED,
                    "padding": "24px 32px",
                    "backgroundColor": BLACK,
                    "minHeight": "100vh",
                    "transition": "margin-left 0.3s",
                }
                icon = "bi bi-chevron-right"
            else:
                sidebar_style = {
                    "position": "fixed",
                    "top": "0",
                    "left": "0",
                    "bottom": "0",
                    "width": SIDEBAR_WIDTH_EXPANDED,
                    "backgroundColor": DARK_SURFACE,
                    "display": "flex",
                    "flexDirection": "column",
                    "overflowX": "hidden",
                    "transition": "width 0.3s",
                    "zIndex": "1000",
                }
                content_style = {
                    "marginLeft": SIDEBAR_WIDTH_EXPANDED,
                    "padding": "24px 32px",
                    "backgroundColor": BLACK,
                    "minHeight": "100vh",
                    "transition": "margin-left 0.3s",
                }
                icon = "bi bi-chevron-left"

            return sidebar_style, content_style, icon, new_collapsed

    def _register_navigation(self) -> None:
        """Register nav-link click → active-tab store callback."""

        nav_inputs = [Input(f"nav-{item['id']}", "n_clicks") for item in NAV_ITEMS]

        @self._app.callback(
            [Output("active-tab", "data")]
            + [Output(f"nav-{item['id']}", "style") for item in NAV_ITEMS],
            nav_inputs,
            State("active-tab", "data"),
        )
        def navigate(*args):
            ctx = dash.callback_context
            if not ctx.triggered:
                raise dash.exceptions.PreventUpdate

            triggered_id = ctx.triggered[0]["prop_id"].split(".")[0]
            active = triggered_id.replace("nav-", "")

            styles = []
            for item in NAV_ITEMS:
                is_active = item["id"] == active
                styles.append(
                    {
                        "display": "flex",
                        "alignItems": "center",
                        "padding": "10px 16px",
                        "cursor": "pointer",
                        "borderRadius": "6px",
                        "margin": "2px 8px",
                        "color": WHITE if is_active else TEXT_SECONDARY,
                        "backgroundColor": CARD_BG if is_active else "transparent",
                        "transition": "background-color 0.2s, color 0.2s",
                    }
                )

            return [active] + styles

    def _register_tab_content(self) -> None:
        """Toggle visibility of pre-rendered tab panels based on active tab.

        All tabs are rendered once in the initial layout; this callback only
        shows/hides them via CSS display property to preserve state (Item 4).
        """
        tab_ids = [item["id"] for item in NAV_ITEMS]

        @self._app.callback(
            [Output(f"tab-panel-{tid}", "style") for tid in tab_ids],
            Input("active-tab", "data"),
        )
        def toggle_tabs(active_tab: str):
            return [
                {"display": "block"} if tid == active_tab else {"display": "none"}
                for tid in tab_ids
            ]

    # ── Public API ───────────────────────────────────────────────────────

    @property
    def server(self):
        """Underlying Flask server (used by WSGI deployments)."""
        return self._app.server

    def run(self, port: int = 8050, debug: bool = False) -> None:
        """Start the Dash development server.

        :param port: Port number to bind
        :param debug: Enable Dash hot-reload and debug mode
        """
        self._app.run(host="0.0.0.0", port=port, debug=debug)
