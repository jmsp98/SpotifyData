"""Colour palette and shared style constants for the dashboard."""

# ── Primary palette ──────────────────────────────────────────────────────────
BLACK = "#14181F"
DARK_SURFACE = "#1A2029"
CARD_BG = "#1E242E"
CARD_BORDER = "#2D3643"
ACCENT = "#22D3EE"  # cyan
ACCENT_2 = "#F5A524"  # amber
WHITE = "#FFFFFF"
TEXT_SECONDARY = "#B3B3B3"

# ── Multi-series chart colours ───────────────────────────────────────────────
# 20 colours ordered for maximum contrast on a dark background.
CHART_COLOURS = [
    ACCENT,  # cyan
    ACCENT_2,  # amber
    "#3B82F6",  # blue
    "#FF6B35",  # warm orange
    "#2DD4BF",  # teal
    "#FFD166",  # gold
    "#EF476F",  # coral red
    "#818CF8",  # indigo
    "#118AB2",  # cerulean
    "#E11D48",  # crimson
    "#38BDF8",  # sky
    "#FB923C",  # light orange
    "#0EA5E9",  # azure
    "#6366F1",  # deep indigo
    "#F44336",  # red
    "#26C6DA",  # light cyan
    "#FFAB40",  # orange accent
    "#94A3B8",  # slate
    "#4DD0E1",  # aqua
    "#FBBF24",  # yellow
]

# ── Delta / comparison indicators ────────────────────────────────────────────
POSITIVE_DELTA = "#2DD4BF"
NEGATIVE_DELTA = "#EF476F"

# ── Plotly layout defaults ───────────────────────────────────────────────────
DEFAULT_MARGIN = dict(l=40, r=20, t=40, b=40)

PLOTLY_LAYOUT = dict(
    paper_bgcolor=DARK_SURFACE,
    plot_bgcolor=DARK_SURFACE,
    font=dict(
        color=WHITE,
        family="-apple-system, Helvetica Neue, Helvetica, Arial, sans-serif",
        size=11,
    ),
    hoverlabel=dict(
        bgcolor=CARD_BG,
        font_size=13,
        font_color=WHITE,
        bordercolor=CARD_BORDER,
    ),
    colorway=CHART_COLOURS,
)

# ── Shared axis styling ─────────────────────────────────────────────────────
AXIS_STYLE = dict(
    gridcolor="#2D3643",
    zerolinecolor="#3A4555",
    showgrid=True,
    gridwidth=1,
    tickfont=dict(size=11),
)

# ── Sidebar dimensions ──────────────────────────────────────────────────────
SIDEBAR_WIDTH_EXPANDED = "220px"
SIDEBAR_WIDTH_COLLAPSED = "60px"

# ── Stat-card CSS class map (for dbc styling) ───────────────────────────────
STAT_CARD_STYLE = {
    "backgroundColor": CARD_BG,
    "border": f"1px solid {CARD_BORDER}",
    "borderRadius": "8px",
    "padding": "16px 20px",
    "color": WHITE,
}

HIGHLIGHT_CARD_STYLE = {
    **STAT_CARD_STYLE,
    "borderLeft": f"4px solid {ACCENT}",
}
