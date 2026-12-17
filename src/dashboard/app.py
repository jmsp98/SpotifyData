"""Main dashboard application — creates the Dash app, sidebar, and tab routing.

Tabs are rendered lazily: only the active tab's layout is built on first visit.
Subsequent visits re-use the cached layout. Each tab's ``register_callbacks``
is called at init time so Dash can resolve callback IDs upfront (required when
``suppress_callback_exceptions=True``).
"""

import logging
from decimal import Decimal
from typing import Optional

import dash
import dash_bootstrap_components as dbc
from dash import html, dcc, Input, Output, State

from src.dashboard.theme import (
    BLACK,
    CARD_BG,
    CARD_BORDER,
    DARK_SURFACE,
    ACCENT,
    SIDEBAR_WIDTH_COLLAPSED,
    SIDEBAR_WIDTH_EXPANDED,
    TEXT_SECONDARY,
    WHITE,
)
from src.dashboard.tabs.overview import OverviewTab
from src.dashboard.tabs.music_in_full import YourMusicInFullTab
from src.dashboard.tabs.artists import ArtistsTab
from src.dashboard.tabs.songs import SongsTab
from src.dashboard.tabs.albums import AlbumsTab
from src.dashboard.tabs.genres import GenresTab
from src.dashboard.tabs.lookup import LookupTab

logger = logging.getLogger(__name__)


def _format_review_duration(milliseconds: float) -> str:
    """Format the reported duration without losing fractional seconds.

    :param milliseconds: Validated duration in milliseconds
    :return: Human-readable duration
    """
    hours, remainder = divmod(Decimal(str(milliseconds)), 3600000)
    minutes, remainder = divmod(remainder, 60000)
    seconds = format(remainder / 1000, "f")
    if "." in seconds:
        seconds = seconds.rstrip("0").rstrip(".")
    return (
        f"{hours:,.0f} {'hour' if hours == 1 else 'hours'} "
        f"{minutes:.0f} {'minute' if minutes == 1 else 'minutes'} "
        f"{seconds} {'second' if seconds == '1' else 'seconds'}"
    )


# Only this machine can reach the dashboard unless a caller opts out explicitly.
LOOPBACK_HOST = "127.0.0.1"

# ── Navigation items ─────────────────────────────────────────────────────────
NAV_ITEMS = [
    {"id": "home", "label": "Home", "icon": "bi bi-house-fill"},
    {"id": "overview", "label": "Overview", "icon": "bi bi-house-fill"},
    {"id": "music_in_full", "label": "Your Music in Full", "icon": "bi bi-gift-fill"},
    {"id": "artists", "label": "Artists", "icon": "bi bi-person-fill"},
    {"id": "songs", "label": "Songs", "icon": "bi bi-music-note-beamed"},
    {"id": "albums", "label": "Albums", "icon": "bi bi-disc-fill"},
    {"id": "genres", "label": "Genres", "icon": "bi bi-collection-fill"},
    {"id": "lookup", "label": "Lookup", "icon": "bi bi-search"},
]


class DashboardApp:
    """Listening History Dashboard.

    Composes a Dash application with a collapsible sidebar and six content
    tabs.  Tab layouts are built lazily on first visit to minimise startup
    time and reduce the initial payload sent to the browser.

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
        self._app.title = "Listening History Dashboard"

        # Instantiate tab objects (lightweight — no chart building yet)
        self._tabs = {
            "overview": OverviewTab(data),
            "music_in_full": YourMusicInFullTab(data),
            "artists": ArtistsTab(data),
            "songs": SongsTab(data),
            "albums": AlbumsTab(data),
            "genres": GenresTab(data),
            "lookup": LookupTab(data),
        }

        self._setup_layout()
        self._register_callbacks()

    # ── Layout ───────────────────────────────────────────────────────────

    def _setup_layout(self) -> None:
        """Build the top-level Dash layout with empty tab containers.

        Tab panels start as empty divs. The ``_register_lazy_rendering``
        callback populates them on first visit.
        """
        tab_panels = []
        for tab_id in [item["id"] for item in NAV_ITEMS]:
            # Pre-render home tab so it's visible immediately on load
            children = self._build_landing_page() if tab_id == "home" else None
            tab_panels.append(
                html.Div(
                    children,
                    id=f"tab-panel-{tab_id}",
                    style={"display": "block" if tab_id == "home" else "none"},
                )
            )

        self._app.layout = html.Div(
            [
                dcc.Store(id="sidebar-collapsed", data=False),
                dcc.Store(id="active-tab", data="home"),
                # Home is already rendered
                dcc.Store(id="rendered-tabs", data=["home"]),
                dcc.Location(id="url", refresh=False),
                html.Div(
                    [
                        self._build_sidebar(),
                        html.Div(
                            (
                                [
                                    dbc.Alert(
                                        self._data["discogs_warning"],
                                        color="warning",
                                        id="discogs-warning",
                                    )
                                ]
                                if self._data.get("discogs_warning")
                                else []
                            )
                            + [
                                html.Div(
                                    [
                                        html.H2(
                                            id="shared-period-title",
                                            style={
                                                "color": WHITE,
                                                "marginBottom": "20px",
                                                "fontWeight": "700",
                                            },
                                        ),
                                        self._tabs["genres"].get_period_layout(),
                                    ],
                                    id="shared-period-control",
                                    style={"display": "none"},
                                )
                            ]
                            + tab_panels,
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
        """Build the collapsible sidebar with navigation links.

        :return: Sidebar Div component
        """
        brand = html.Div(
            [
                html.I(
                    className="bi bi-headphones",
                    style={
                        "fontSize": "28px",
                        "color": ACCENT,
                        "marginRight": "10px",
                    },
                    id="sidebar-logo",
                ),
                html.Span(
                    "Listening History Dashboard",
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

        sidebar = html.Div(
            [brand, html.Div(nav_links), collapse_btn],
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
        self._register_tab_visibility()
        self._register_lazy_rendering()

        # Let each tab register its own callbacks (e.g. Your Music in Full year picker,
        # Lookup search). This must happen at init so Dash knows the IDs.
        for tab in self._tabs.values():
            tab.register_callbacks(self._app)

        self._register_landing_tiles()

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
        """Register nav-link click -> active-tab store callback."""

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

    def _register_tab_visibility(self) -> None:
        """Toggle visibility of tab panels based on active tab."""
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

        @self._app.callback(
            Output("shared-period-control", "style"), Input("active-tab", "data")
        )
        def toggle_period(active_tab: str):
            return {
                "display": "block" if active_tab in ("genres", "lookup") else "none",
                "marginBottom": "24px",
            }

        @self._app.callback(
            Output("shared-period-title", "children"), Input("active-tab", "data")
        )
        def title_period(active_tab: str):
            return {"genres": "Genres", "lookup": "Lookup"}.get(active_tab, "")

    def _register_lazy_rendering(self) -> None:
        """Render tab content lazily on first visit.

        When a tab becomes active for the first time, its ``get_layout()``
        is called and the result is placed into the tab's panel div.
        On subsequent visits ``dash.no_update`` is returned for all tabs
        to avoid serialising large existing layouts over the wire (which
        caused 1s+ lag on every tab switch).
        """
        tab_ids = [item["id"] for item in NAV_ITEMS]

        @self._app.callback(
            [Output(f"tab-panel-{tid}", "children") for tid in tab_ids]
            + [Output("rendered-tabs", "data")],
            Input("active-tab", "data"),
            State("rendered-tabs", "data"),
        )
        def render_active_tab(active_tab, rendered):
            rendered = list(rendered or [])

            if active_tab in rendered:
                # Already rendered — skip all updates (no serialisation cost)
                return [dash.no_update] * len(tab_ids) + [dash.no_update]

            # First visit — build only this tab's layout
            logger.info("Lazy-rendering tab: %s", active_tab)
            outputs = [dash.no_update] * len(tab_ids)
            idx = tab_ids.index(active_tab)
            if active_tab == "home":
                outputs[idx] = self._build_landing_page()
            else:
                outputs[idx] = self._tabs[active_tab].get_layout()
            rendered.append(active_tab)

            return outputs + [rendered]

    def _register_landing_tiles(self) -> None:
        """Register landing page tile clicks to navigate to the target tab."""
        tile_items = [item for item in NAV_ITEMS if item["id"] != "home"]

        @self._app.callback(
            Output("active-tab", "data", allow_duplicate=True),
            [Input(f"landing-tile-{item['id']}", "n_clicks") for item in tile_items],
            prevent_initial_call=True,
        )
        def tile_navigate(*n_clicks_list):
            ctx = dash.callback_context
            if not ctx.triggered:
                raise dash.exceptions.PreventUpdate
            triggered_id = ctx.triggered[0]["prop_id"].split(".")[0]
            tab_id = triggered_id.replace("landing-tile-", "")
            return tab_id

    # ── Landing page ───────────────────────────────────────────────────────

    def _build_landing_page(self) -> html.Div:
        """Build the minimalistic landing page with hero section and nav tiles.

        :return: Landing page Div component
        """
        # Quick-nav tile data (exclude home)
        tiles = [item for item in NAV_ITEMS if item["id"] != "home"]

        tile_elements = []
        for tile in tiles:
            tile_elements.append(
                html.Div(
                    [
                        html.I(
                            className=tile["icon"],
                            style={
                                "fontSize": "24px",
                                "color": ACCENT,
                                "marginBottom": "8px",
                            },
                        ),
                        html.Span(
                            tile["label"],
                            style={
                                "fontSize": "13px",
                                "fontWeight": "600",
                                "color": WHITE,
                            },
                        ),
                    ],
                    id=f"landing-tile-{tile['id']}",
                    n_clicks=0,
                    style={
                        "display": "flex",
                        "flexDirection": "column",
                        "alignItems": "center",
                        "justifyContent": "center",
                        "width": "110px",
                        "height": "90px",
                        "backgroundColor": CARD_BG,
                        "border": f"1px solid {CARD_BORDER}",
                        "borderRadius": "10px",
                        "cursor": "pointer",
                        "transition": "border-color 0.2s, transform 0.2s",
                    },
                    className="landing-tile",
                )
            )

        excluded = self._data["overlong_records"]
        review = None
        if not excluded.empty:
            fields = {
                "timestamp": "Ended (UTC)",
                "trackName": "Song",
                "artistName": "Artist",
                "albumName": "Album",
                "msPlayed": "Duration",
            }
            available = [field for field in fields if field in excluded.columns]
            rows = (
                excluded[available]
                .astype(object)
                .where(excluded[available].notna(), "")
            )
            if "timestamp" in rows:
                rows["timestamp"] = rows["timestamp"].astype(str)
            rows["msPlayed"] = rows["msPlayed"].map(_format_review_duration)
            count = len(excluded)
            review = html.Details(
                [
                    html.Summary(
                        f"{count:,} {'record' if count == 1 else 'records'} longer than one hour "
                        "excluded from listening statistics. Select to review."
                    ),
                    html.Div(
                        html.Table(
                            [
                                html.Thead(
                                    html.Tr(
                                        [html.Th(fields[field]) for field in available]
                                    )
                                ),
                                html.Tbody(
                                    [
                                        html.Tr([html.Td(str(value)) for value in row])
                                        for row in rows.itertuples(
                                            index=False, name=None
                                        )
                                    ]
                                ),
                            ],
                            className="table table-dark table-striped",
                        ),
                        style={
                            "overflow": "auto",
                            "maxHeight": "400px",
                            "marginTop": "12px",
                        },
                    ),
                ],
                style={
                    "color": TEXT_SECONDARY,
                    "textAlign": "left",
                    "marginBottom": "24px",
                },
            )

        return html.Div(
            [
                # Glow effect
                html.Div(
                    style={
                        "position": "absolute",
                        "top": "15%",
                        "left": "50%",
                        "transform": "translateX(-50%)",
                        "width": "500px",
                        "height": "500px",
                        "borderRadius": "50%",
                        "background": f"radial-gradient(circle, {ACCENT}15 0%, transparent 70%)",
                        "pointerEvents": "none",
                        "zIndex": "0",
                    }
                ),
                # Hero content
                html.Div(
                    [
                        html.H1(
                            [
                                "Your Music ",
                                html.Span("in Full", style={"color": ACCENT}),
                            ],
                            style={
                                "fontSize": "clamp(32px, 5vw, 56px)",
                                "fontWeight": "800",
                                "color": WHITE,
                                "lineHeight": "1.15",
                                "marginBottom": "16px",
                                "letterSpacing": "-0.02em",
                            },
                        ),
                        html.P(
                            "Your listening history, laid bare — no waiting until December.",
                            style={
                                "fontSize": "clamp(15px, 2vw, 19px)",
                                "color": TEXT_SECONDARY,
                                "marginBottom": "48px",
                                "maxWidth": "520px",
                            },
                        ),
                        html.P(
                            "Podcast and audiobook records without a song, and video, "
                            "are excluded from this dashboard.",
                            style={"color": TEXT_SECONDARY, "fontSize": "14px"},
                        ),
                        review,
                        # Nav tiles
                        html.Div(
                            tile_elements,
                            style={
                                "display": "flex",
                                "flexWrap": "wrap",
                                "gap": "12px",
                                "justifyContent": "center",
                            },
                        ),
                        # Footer
                        html.P(
                            "Built from your Spotify Extended Streaming History. Not affiliated with Spotify.",
                            style={
                                "fontSize": "12px",
                                "color": CARD_BORDER,
                                "marginTop": "64px",
                            },
                        ),
                    ],
                    style={
                        "position": "relative",
                        "zIndex": "1",
                        "textAlign": "center",
                        "maxWidth": "720px",
                    },
                ),
            ],
            style={
                "position": "relative",
                "display": "flex",
                "flexDirection": "column",
                "alignItems": "center",
                "justifyContent": "center",
                "minHeight": "calc(100vh - 48px)",
                "overflow": "hidden",
            },
        )

    # ── Public API ───────────────────────────────────────────────────────

    @property
    def server(self):
        """Underlying Flask server (used by WSGI deployments)."""
        return self._app.server

    def run(
        self, port: int = 8050, debug: bool = False, host: str = LOOPBACK_HOST
    ) -> None:
        """Start the Dash development server.

        :param port: Port number to bind
        :param debug: Enable Dash hot-reload and debug mode
        :param host: Interface to bind; loopback keeps the dashboard private
        """
        self._app.run(host=host, port=port, debug=debug)
