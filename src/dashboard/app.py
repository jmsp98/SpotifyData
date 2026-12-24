"""Main dashboard application — creates the Dash app, sidebar, and tab routing.

Tabs are rendered lazily: only the active tab's layout is built on first visit.
Subsequent visits re-use the cached layout. Each tab's ``register_callbacks``
is called at init time so Dash can resolve callback IDs upfront (required when
``suppress_callback_exceptions=True``).
"""

import base64
import ipaddress
import logging
from decimal import Decimal
from typing import Optional
from uuid import uuid4

import dash
import dash_bootstrap_components as dbc
from dash import ALL, html, dcc, Input, Output, State
from flask import abort, request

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
from src.dashboard.tabs.rediscover import RediscoverTab
from src.dashboard.tabs.returns import ReturnsTab
from src.dashboard.tabs.day import DayTab
from src.dashboard.tabs.sessions import SessionsTab
from src.dashboard.tabs.platform import PlatformTab
from src.dashboard.tabs.library import LibraryTab
from src.dashboard.tabs.skips import SkipsTab
from src.dashboard.components import rank_top_artists
from src.dashboard.history_coverage import history_coverage
from src.dashboard.import_warning import has_identical_files, import_warning
from src.dashboard.period_cache import PeriodCache
from src.artwork import ArtworkService
from src.pipeline.period import get_period_bounds, select_period_records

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
    {"id": "home", "label": "Home", "icon": "bi bi-house-fill", "short": "H"},
    {"id": "overview", "label": "Overview", "icon": "bi bi-house-fill", "short": "O"},
    {
        "id": "music_in_full",
        "label": "Your Music in Full",
        "icon": "bi bi-gift-fill",
        "short": "MF",
    },
    {"id": "artists", "label": "Artists", "icon": "bi bi-person-fill", "short": "Ar"},
    {"id": "songs", "label": "Songs", "icon": "bi bi-music-note-beamed", "short": "S"},
    {"id": "day", "label": "Day timeline", "icon": "bi bi-calendar-day", "short": "D"},
    {"id": "sessions", "label": "Sessions", "icon": "bi bi-clock", "short": "Se"},
    {"id": "skips", "label": "Skips", "icon": "bi bi-skip-end", "short": "Sk"},
    {
        "id": "platform",
        "label": "Platform and shuffle",
        "icon": "bi bi-speaker",
        "short": "P",
    },
    {
        "id": "rediscover",
        "label": "Rediscover",
        "icon": "bi bi-arrow-counterclockwise",
        "short": "R",
    },
    {
        "id": "returns",
        "label": "Observed returns",
        "icon": "bi bi-arrow-return-left",
        "short": "Rt",
    },
    {"id": "albums", "label": "Albums", "icon": "bi bi-disc-fill", "short": "Al"},
    {"id": "library", "label": "Library", "icon": "bi bi-search", "short": "Li"},
    {"id": "genres", "label": "Genres", "icon": "bi bi-collection-fill", "short": "G"},
    {"id": "lookup", "label": "Lookup", "icon": "bi bi-search", "short": "L"},
]


class DashboardApp:
    """Listening History Dashboard.

    Composes a Dash application with a collapsible sidebar and six content
    tabs.  Tab layouts are built lazily on first visit to minimise startup
    time and reduce the initial payload sent to the browser.

    :param data: Dictionary of pipeline outputs (DataFrames and objects)
    :param artwork_service: Optional consent-aware artwork service
    :param requests_pathname_prefix: Browser-facing path prefix for a mounted app
    """

    def __init__(
        self,
        data: dict,
        artwork_service: ArtworkService | None = None,
        *,
        requests_pathname_prefix: str = "/",
    ) -> None:
        self._data = data
        self._artwork = artwork_service
        # Flask's default test client uses portless localhost before run().
        self._authorities = {"localhost", "localhost:8050", f"{LOOPBACK_HOST}:8050"}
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
            requests_pathname_prefix=requests_pathname_prefix,
        )
        self._app.title = "Listening History Dashboard"

        @self._app.server.before_request
        def validate_authority():
            host = request.headers.get("Host", "").lower()
            if host not in self._authorities:
                abort(403)
            origin = request.headers.get("Origin")
            if origin is not None and origin.lower() != f"http://{host}":
                abort(403)
            if request.headers.get("Sec-Fetch-Site", "same-origin") not in {
                "same-origin",
                "none",
            }:
                abort(403)

        @self._app.server.after_request
        def prevent_embedding(response):
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
            return response

        # Instantiate tab objects (lightweight — no chart building yet)
        lookup = LookupTab(data)
        self._period_cache = PeriodCache(data)
        self._tabs = {
            "overview": OverviewTab(data, period_provider=self._period_cache.select),
            "music_in_full": YourMusicInFullTab(data),
            "artists": ArtistsTab(data, period_provider=self._period_cache.select),
            "songs": SongsTab(data, period_provider=self._period_cache.select),
            "albums": AlbumsTab(data, period_provider=self._period_cache.select),
            "genres": GenresTab(data),
            "lookup": lookup,
            "rediscover": RediscoverTab(data, lookup),
            "returns": ReturnsTab(data, lookup),
            "day": DayTab(data),
            "sessions": SessionsTab(data),
            "platform": PlatformTab(data),
            "library": LibraryTab(data),
            "skips": SkipsTab(data),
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
                dcc.Store(id="rediscover-lookup", storage_type="memory"),
                dcc.Store(id="ranking-focus-request", storage_type="memory"),
                dcc.Store(id="ranking-focus-complete", storage_type="memory"),
                dcc.Store(id="returns-lookup", storage_type="memory"),
                dcc.Store(id="album-profile-handoff", storage_type="memory"),
                # Home is already rendered
                dcc.Store(id="rendered-tabs", data=["home"]),
                dcc.Location(id="url", refresh=False),
                html.Div(
                    [
                        self._build_sidebar(),
                        html.Div(
                            [self._artwork_controls()]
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
                                        html.Div(
                                            [
                                                html.Button(
                                                    "Preview artists for period artwork",
                                                    id="period-artwork-preview-toggle",
                                                    type="button",
                                                    n_clicks=0,
                                                    **{
                                                        "aria-expanded": "false",
                                                        "aria-controls": "period-artwork-preview",
                                                    },
                                                ),
                                                html.Div(
                                                    id="period-artwork-preview",
                                                    role="status",
                                                    **{"aria-live": "polite"},
                                                ),
                                            ],
                                            id="period-artwork-preview-section",
                                            style={"display": "none"},
                                        ),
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
                html.Span(
                    "LH",
                    style={
                        "fontSize": "16px",
                        "fontWeight": "700",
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
                html.Button(
                    [
                        html.Span(
                            item["short"],
                            className="sidebar-indicator",
                            **{"aria-hidden": "true"},
                        ),
                        html.Span(
                            item["label"],
                            className="sidebar-label",
                            style={"marginLeft": "12px", "fontSize": "14px"},
                        ),
                    ],
                    id=f"nav-{item['id']}",
                    className="sidebar-nav-button",
                    type="button",
                    title=item["label"],
                    **{
                        "aria-label": item["label"],
                        "aria-current": "page" if item["id"] == "home" else "false",
                    },
                    n_clicks=0,
                    style={
                        "display": "flex",
                        "alignItems": "center",
                        "padding": "10px",
                        "cursor": "pointer",
                        "borderRadius": "6px",
                        "margin": "2px 8px",
                        "color": TEXT_SECONDARY,
                        "transition": "background-color 0.2s, color 0.2s",
                    },
                )
            )

        collapse_btn = html.Button(
            html.Span(
                "<",
                className="sidebar-collapse-icon",
                id="collapse-icon",
                **{"aria-hidden": "true"},
            ),
            id="sidebar-toggle",
            type="button",
            **{
                "aria-label": "Collapse sidebar",
                "aria-expanded": "true",
                "aria-controls": "sidebar-navigation",
            },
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
            [
                brand,
                html.Nav(
                    nav_links,
                    id="sidebar-navigation",
                    **{"aria-label": "Main navigation"},
                ),
                collapse_btn,
            ],
            id="sidebar",
            className="sidebar",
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

    def _artwork_controls(self) -> html.Div:
        """Explain and control the optional artwork feature."""
        return html.Div(
            [
                html.Button(
                    "Optional artist artwork",
                    id="artwork-toggle",
                    n_clicks=0,
                    **{"aria-expanded": "false", "aria-controls": "artwork-controls"},
                ),
                html.Div(
                    [
                        html.P(
                            "Only with your permission, the all-time top 10 artist names "
                            "are sent to TheAudioDB over the internet when you open Artists "
                            "and this section. TheAudioDB can see your IP address. "
                            "Permission is remembered; images and lookup results are stored "
                            "locally for a limited time. Turning artwork off deletes the cache. "
                            "While artwork is off, no new requests are scheduled. "
                            "A request already authorised may still start or finish; "
                            "an in-flight request cannot be recalled. Images already sent "
                            "to your browser may remain visible until a later update."
                        ),
                        html.Button(
                            "Allow artist artwork", id="artwork-enable", n_clicks=0
                        ),
                        html.Button(
                            "Turn off and delete artwork",
                            id="artwork-disable",
                            n_clicks=0,
                        ),
                        html.Div(id="artwork-gallery"),
                    ],
                    id="artwork-controls",
                    style={"display": "none"},
                ),
                html.P(id="artwork-status", role="status"),
                dcc.Interval(id="artwork-poll", interval=3000, n_intervals=0),
            ],
            style={"color": TEXT_SECONDARY, "marginBottom": "16px"},
        )

    def _register_artwork(self) -> None:
        """Register consent and nonblocking artist artwork updates."""

        @self._app.callback(
            Output("artwork-controls", "style"),
            Output("artwork-toggle", "aria-expanded"),
            Input("artwork-toggle", "n_clicks"),
        )
        def toggle_artwork(clicks):
            is_open = bool((clicks or 0) % 2)
            return {"display": "block" if is_open else "none"}, str(is_open).lower()

        @self._app.callback(
            Output("artwork-status", "children"),
            Output("artwork-gallery", "children"),
            Input("artwork-enable", "n_clicks"),
            Input("artwork-disable", "n_clicks"),
            Input("artwork-poll", "n_intervals"),
            Input("active-tab", "data"),
            Input("artwork-toggle", "n_clicks"),
        )
        def artwork_update(_enable, _disable, _poll, active, toggle_clicks):
            if (
                request.headers.get("Origin", "").lower()
                != f"http://{request.headers.get('Host', '').lower()}"
                or request.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
            ):
                abort(403)
            service = self._artwork
            if service is None:
                return (
                    "Artwork is unavailable. Permission may still be enabled from an "
                    "earlier session. Close other artwork processes or fix storage, "
                    "restart and retry turning it off.",
                    [],
                )
            try:
                triggered = dash.ctx.triggered_id
                if triggered == "artwork-disable":
                    service.set_consent(False)
                elif (
                    triggered == "artwork-enable"
                    and not service.consent_recovery_required
                ):
                    service.set_consent(True)
                if service.consent_recovery_required:
                    return (
                        "Artwork is off. Recovery is required: fix any storage problem "
                        "and retry Turn off and delete artwork before enabling it. "
                        "Permission or cache deletion may not have been saved.",
                        [],
                    )
                if not service.consent:
                    return (
                        "Artwork is off. No new requests are scheduled while it is off. "
                        "An already authorised request may still start or finish; "
                        "an in-flight request cannot be recalled. Images already sent "
                        "to your browser may remain visible until a later update.",
                        [],
                    )
                if service.cache_failed:
                    return (
                        "Artwork storage failed. Fix the storage problem and restart "
                        "the dashboard; artwork requests have stopped.",
                        [],
                    )
                if active != "artists" or not (toggle_clicks or 0) % 2:
                    return (
                        "Artwork is on for the all-time top artists. Open Artists and expand this section to see it.",
                        [],
                    )
                names = rank_top_artists(self._data["expanded_valid_plays"], n=10)[
                    "artistName"
                ]
                cards = []
                for name in names:
                    future = service.fetch_artist(name)
                    image = None
                    if future.done() and not future.cancelled():
                        try:
                            image = future.result()
                        except Exception:
                            pass
                    visual = html.Div(
                        "Artwork placeholder",
                        style={
                            "backgroundColor": CARD_BG,
                            "padding": "16px",
                            "minHeight": "80px",
                        },
                    )
                    if image is not None and image.content_type in {
                        "image/jpeg",
                        "image/png",
                        "image/webp",
                    }:
                        encoded = base64.b64encode(image.data).decode("ascii")
                        visual = html.Img(
                            src=f"data:{image.content_type};base64,{encoded}",
                            alt=f"Artwork for {name}",
                            style={
                                "width": "100px",
                                "height": "100px",
                                "objectFit": "cover",
                            },
                        )
                    cards.append(
                        html.Div([visual, html.Div(name)], style={"width": "130px"})
                    )
                gallery = [
                    html.P(
                        "All-time top artists. Artwork may be loading or unavailable, including when offline."
                    ),
                    html.Div(
                        cards,
                        style={"display": "flex", "flexWrap": "wrap", "gap": "12px"},
                    ),
                    html.A(
                        "Artwork from TheAudioDB",
                        href="https://www.theaudiodb.com/",
                        target="_blank",
                        rel="noopener noreferrer",
                    ),
                ]
                return "Artwork is on. Turn it off above at any time.", gallery
            except Exception:
                logger.exception("Artwork operation failed")
                return (
                    "Artwork operation failed. Permission or cache deletion may not "
                    "have been saved. Fix storage and retry turning artwork off.",
                    [],
                )

    def _register_callbacks(self) -> None:
        """Register all application-level Dash callbacks."""
        self._register_sidebar_toggle()
        self._register_navigation()
        self._register_tab_visibility()
        self._register_lazy_rendering()
        self._register_rediscover_navigation()
        self._register_ranking_navigation()
        self._register_ranking_navigation("library-lookup")
        self._register_library_album_navigation()
        self._register_returns_navigation()
        self._register_album_profile_navigation()
        self._register_artwork()
        self._register_period_artwork_preview()

        # Let each tab register its own callbacks (e.g. Your Music in Full year picker,
        # Lookup search). This must happen at init so Dash knows the IDs.
        for tab in self._tabs.values():
            tab.register_callbacks(self._app)

        self._register_landing_tiles()

    def _register_period_artwork_preview(self) -> None:
        """Show a local-only, non-authorising preview on Overview."""

        @self._app.callback(
            Output("period-artwork-preview-section", "style"),
            Output("period-artwork-preview-toggle", "aria-expanded"),
            Output("period-artwork-preview", "children"),
            Input("active-tab", "data"),
            Input("period-artwork-preview-toggle", "n_clicks"),
            Input("genres-period", "value"),
            Input("genres-year", "value"),
            Input("genres-dates", "start_date"),
            Input("genres-dates", "end_date"),
        )
        def preview_artists(active, clicks, period, year, start, end):
            visible = active == "overview"
            is_open = visible and bool((clicks or 0) % 2)
            style = {
                "display": "block" if visible else "none",
                "color": TEXT_SECONDARY,
                "marginTop": "16px",
            }
            if not is_open:
                return style, "false", None
            disclosure = html.P(
                "Local preview only: no artwork is loaded or requested here, "
                "and no permission is changed. Artwork for selected periods "
                "is not available yet."
            )
            if period not in ("year", "custom"):
                return (
                    style,
                    "true",
                    [
                        disclosure,
                        "Choose a year or custom dates to preview artists.",
                    ],
                )
            try:
                bounds = get_period_bounds(
                    period, year=year, start_date=start, end_date=end
                )
                selected = select_period_records(
                    self._data["expanded_valid_plays"],
                    period,
                    year=year,
                    start_date=start,
                    end_date=end,
                )
            except ValueError:
                return style, "true", [disclosure, "Choose a valid year or date range."]
            start_bound, end_bound = bounds
            names = (
                rank_top_artists(selected, n=10)["artistName"].tolist()
                if not selected.empty
                else []
            )
            return (
                style,
                "true",
                [
                    disclosure,
                    html.P(
                        f"UTC record-end dates: {start_bound.date().isoformat()} to "
                        f"{end_bound.date().isoformat()} (inclusive). "
                        "Up to 10 top artists by plays, including credited artists. "
                        "Ties are ordered by artist name (case-sensitive); "
                        "artists tied at the cutoff may be omitted."
                    ),
                    (
                        html.Ol(
                            [html.Li(name) for name in names],
                            style={"overflowWrap": "anywhere"},
                        )
                        if names
                        else html.P("No qualifying artist plays in this period.")
                    ),
                ],
            )

    def _register_sidebar_toggle(self) -> None:
        """Register sidebar collapse / expand callback."""

        @self._app.callback(
            [
                Output("sidebar", "style"),
                Output("sidebar", "className"),
                Output("page-content", "style"),
                Output("sidebar-collapsed", "data"),
                Output("collapse-icon", "children"),
                Output("sidebar-toggle", "aria-label"),
                Output("sidebar-toggle", "aria-expanded"),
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
                sidebar_class = "sidebar sidebar--collapsed"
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
                sidebar_class = "sidebar"

            return (
                sidebar_style,
                sidebar_class,
                content_style,
                new_collapsed,
                ">" if new_collapsed else "<",
                "Expand sidebar" if new_collapsed else "Collapse sidebar",
                "false" if new_collapsed else "true",
            )

    def _register_navigation(self) -> None:
        """Register nav-link click -> active-tab store callback."""

        nav_inputs = [Input(f"nav-{item['id']}", "n_clicks") for item in NAV_ITEMS]

        @self._app.callback(
            Output("active-tab", "data"),
            nav_inputs,
        )
        def navigate(*args):
            ctx = dash.callback_context
            if not ctx.triggered:
                raise dash.exceptions.PreventUpdate

            triggered_id = ctx.triggered[0]["prop_id"].split(".")[0]
            return triggered_id.replace("nav-", "")

        @self._app.callback(
            [Output(f"nav-{item['id']}", "style") for item in NAV_ITEMS],
            Input("active-tab", "data"),
        )
        def highlight_navigation(active):

            styles = []
            for item in NAV_ITEMS:
                is_active = item["id"] == active
                styles.append(
                    {
                        "display": "flex",
                        "alignItems": "center",
                        "padding": "10px",
                        "cursor": "pointer",
                        "borderRadius": "6px",
                        "margin": "2px 8px",
                        "color": WHITE if is_active else TEXT_SECONDARY,
                        "backgroundColor": CARD_BG if is_active else "transparent",
                        "transition": "background-color 0.2s, color 0.2s",
                    }
                )

            return styles

        @self._app.callback(
            [Output(f"nav-{item['id']}", "aria-current") for item in NAV_ITEMS],
            Input("active-tab", "data"),
        )
        def mark_current_navigation(active):
            return ["page" if item["id"] == active else "false" for item in NAV_ITEMS]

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
                "display": (
                    "block"
                    if active_tab
                    in (
                        "overview",
                        "artists",
                        "songs",
                        "albums",
                        "genres",
                        "lookup",
                        "sessions",
                        "platform",
                        "library",
                        "skips",
                    )
                    else "none"
                ),
                "marginBottom": "24px",
            }

        @self._app.callback(
            Output("shared-period-title", "children"), Input("active-tab", "data")
        )
        def title_period(active_tab: str):
            return {
                "overview": "Overview",
                "artists": "Artists",
                "songs": "Songs",
                "albums": "Albums",
                "genres": "Genres",
                "lookup": "Lookup",
                "sessions": "Sessions",
                "platform": "Platform and shuffle",
                "library": "Library",
                "skips": "Skips",
            }.get(active_tab, "")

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
                outputs[idx] = (
                    self._tabs[active_tab].get_shell()
                    if active_tab in ("overview", "songs")
                    else self._tabs[active_tab].get_layout()
                )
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

    def _register_rediscover_navigation(self) -> None:
        """Open a browser-local Rediscover request in a fully initialised Lookup."""

        @self._app.callback(
            Output("active-tab", "data", allow_duplicate=True),
            Output("tab-panel-lookup", "children", allow_duplicate=True),
            Output("rendered-tabs", "data", allow_duplicate=True),
            Output("genres-period", "value"),
            Input("rediscover-lookup", "data"),
            State("rendered-tabs", "data"),
            prevent_initial_call=True,
        )
        def open_rediscovered_song(identity, rendered):
            if not isinstance(identity, dict):
                raise dash.exceptions.PreventUpdate
            option = self._tabs["lookup"].song_option(
                identity.get("artist"), identity.get("track")
            )
            if option is None:
                raise dash.exceptions.PreventUpdate
            rendered = list(rendered or [])
            if "lookup" not in rendered:
                rendered.append("lookup")
            return "lookup", self._tabs["lookup"].get_layout(option), rendered, "all"

    def _register_ranking_navigation(self, button_type: str = "ranking-lookup") -> None:
        """Open a ranked identity in Lookup without changing the shared period."""
        pattern = {"type": button_type, "kind": ALL, "artist": ALL, "track": ALL}

        @self._app.callback(
            Output("active-tab", "data", allow_duplicate=True),
            Output("tab-panel-lookup", "children", allow_duplicate=True),
            Output("rendered-tabs", "data", allow_duplicate=True),
            Output(
                "ranking-focus-request",
                "data",
                allow_duplicate=button_type != "ranking-lookup",
            ),
            Input(pattern, "n_clicks"),
            State(pattern, "id"),
            State("rendered-tabs", "data"),
            State("genres-period", "value"),
            State("genres-year", "value"),
            State("genres-dates", "start_date"),
            State("genres-dates", "end_date"),
            prevent_initial_call=True,
        )
        def open_ranked_profile(clicks, ids, rendered, period, year, start, end):
            identity = dash.ctx.triggered_id
            if not isinstance(identity, dict) or not any(
                item == identity and count
                for item, count in zip(ids or [], clicks or [])
            ):
                raise dash.exceptions.PreventUpdate
            kind = identity.get("kind")
            lookup = self._tabs["lookup"]
            option = lookup.period_option(
                kind,
                identity.get("artist"),
                identity.get("track"),
                period,
                year,
                start,
                end,
            )
            if option is None:
                raise dash.exceptions.PreventUpdate
            rendered = list(rendered or [])
            if "lookup" not in rendered:
                rendered.append("lookup")
            profile = (
                lookup.get_layout(option)
                if kind == "song"
                else lookup.get_layout(artist=option)
            )
            event = uuid4().hex
            layout = html.Div(
                [
                    html.H3(
                        f"Lookup profile: {option['label']}",
                        id="ranking-lookup-heading",
                        tabIndex=-1,
                        **{"data-focus-event": event},
                    ),
                    profile,
                ]
            )
            return "lookup", layout, rendered, event

        if button_type != "ranking-lookup":
            return

        self._app.clientside_callback(
            """
            function(event, style, children, completed) {
                if (!event || event === completed || !style || style.display !== 'block') {
                    return window.dash_clientside.no_update;
                }
                return new Promise(resolve => requestAnimationFrame(() => {
                    const heading = document.getElementById('ranking-lookup-heading');
                    const panel = document.getElementById('tab-panel-lookup');
                    const active = document.activeElement;
                    if (!heading || !panel || panel.offsetParent === null ||
                        heading.dataset.focusEvent !== event) {
                        resolve(window.dash_clientside.no_update);
                        return;
                    }
                    if (active === document.body ||
                        (active && active.classList.contains('ranking-lookup-button'))) {
                        heading.focus();
                    }
                    resolve(event);
                }));
            }
            """,
            Output("ranking-focus-complete", "data"),
            Input("ranking-focus-request", "data"),
            Input("tab-panel-lookup", "style"),
            Input("tab-panel-lookup", "children"),
            State("ranking-focus-complete", "data"),
            prevent_initial_call=True,
        )

    def _register_library_album_navigation(self) -> None:
        """Request an exact observed album without changing the shared period."""
        pattern = {"type": "library-album-open", "album": ALL, "artist": ALL}

        @self._app.callback(
            Output("album-profile-handoff", "data"),
            Input(pattern, "n_clicks"),
            State(pattern, "id"),
            prevent_initial_call=True,
        )
        def open_album(clicks, ids):
            identity = dash.ctx.triggered_id
            if not isinstance(identity, dict) or not any(
                item == identity and count
                for item, count in zip(ids or [], clicks or [])
            ):
                raise dash.exceptions.PreventUpdate
            return {
                "albumName": identity.get("album"),
                "artistName": identity.get("artist"),
                "event": uuid4().hex,
            }

    def _register_album_profile_navigation(self) -> None:
        """Open a validated cross-tab album request without changing the period."""

        @self._app.callback(
            Output("active-tab", "data", allow_duplicate=True),
            Output("tab-panel-albums", "children", allow_duplicate=True),
            Output("rendered-tabs", "data", allow_duplicate=True),
            Input("album-profile-handoff", "data"),
            State("rendered-tabs", "data"),
            prevent_initial_call=True,
        )
        def open_album_profile(request_data, rendered):
            if (
                not isinstance(request_data, dict)
                or not isinstance(request_data.get("event"), str)
                or not request_data["event"]
            ):
                raise dash.exceptions.PreventUpdate
            tab = self._tabs["albums"]
            option = tab.album_option(
                request_data.get("albumName"), request_data.get("artistName")
            )
            if option is None:
                raise dash.exceptions.PreventUpdate
            rendered = list(rendered or [])
            if "albums" not in rendered:
                rendered.append("albums")
            focus = {"value": option["value"], "event": uuid4().hex}
            return "albums", tab.get_layout(option, focus), rendered

    def _register_returns_navigation(self) -> None:
        """Open a validated browser-local return in the all-time song profile."""

        @self._app.callback(
            Output("active-tab", "data", allow_duplicate=True),
            Output("tab-panel-lookup", "children", allow_duplicate=True),
            Output("rendered-tabs", "data", allow_duplicate=True),
            Output("genres-period", "value", allow_duplicate=True),
            Input("returns-lookup", "data"),
            State("rendered-tabs", "data"),
            prevent_initial_call=True,
        )
        def open_returned_song(identity, rendered):
            if not isinstance(identity, dict):
                raise dash.exceptions.PreventUpdate
            option = self._tabs["lookup"].song_option(
                identity.get("artist"), identity.get("track")
            )
            if option is None:
                raise dash.exceptions.PreventUpdate
            rendered = list(rendered or [])
            if "lookup" not in rendered:
                rendered.append("lookup")
            return "lookup", self._tabs["lookup"].get_layout(option), rendered, "all"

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

        identical_notice = (
            html.P(
                "Some imported files are identical. Check Imported history below "
                "before changing files; nothing has been removed.",
                id="identical-files-notice",
                style={"color": WHITE, "margin": "24px 0 0"},
            )
            if has_identical_files(self._data.get("import_overlap"))
            else None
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
                        identical_notice,
                        html.Details(
                            [
                                html.Summary("Imported history"),
                                history_coverage(self._data),
                                review,
                                import_warning(self._data.get("import_overlap")),
                            ],
                            id="imported-history",
                            style={
                                "color": TEXT_SECONDARY,
                                "textAlign": "left",
                                "marginTop": "24px",
                                "overflowWrap": "anywhere",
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
        :param debug: Enable Dash debug mode without the reloader
        :param host: Specific numeric IP or localhost; remote binding is unauthenticated
        """
        if (
            not isinstance(port, int)
            or isinstance(port, bool)
            or not 1 <= port <= 65535
        ):
            raise ValueError("Port must be between 1 and 65535")
        if not isinstance(host, str):
            raise ValueError("Host must be localhost or a numeric IP address")
        try:
            address = ipaddress.ip_address(
                LOOPBACK_HOST if host == "localhost" else host
            )
        except ValueError as error:
            raise ValueError(
                "Host must be localhost or a numeric IP address"
            ) from error
        if address.version == 6 and address.scope_id is not None:
            raise ValueError("IPv6 scope identifiers are not supported")
        if address.is_unspecified or (
            address.version == 6
            and address.ipv4_mapped is not None
            and address.ipv4_mapped.is_unspecified
        ):
            raise ValueError("Wildcard host addresses are not supported")
        authority_host = f"[{address}]" if address.version == 6 else str(address)
        hosts = {authority_host}
        if address == ipaddress.ip_address(LOOPBACK_HOST):
            hosts.add("localhost")
        self._authorities = {f"{name}:{port}" for name in hosts}
        if port == 80:
            self._authorities.update(hosts)
        options = {"use_reloader": False} if debug else {}
        self._app.run(
            host=LOOPBACK_HOST if host == "localhost" else host,
            port=port,
            debug=debug,
            **options,
        )
