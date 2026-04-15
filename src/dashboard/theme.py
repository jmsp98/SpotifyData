"""Spotify-themed colour palette and shared style constants for the dashboard."""

# ── Primary palette ──────────────────────────────────────────────────────────
BLACK = "#191414"
DARK_SURFACE = "#212121"
CARD_BG = "#282828"
CARD_BORDER = "#333333"
GREEN = "#1DB954"
GREEN_LIGHT = "#1ED760"
PURPLE = "#B026FF"
WHITE = "#FFFFFF"
TEXT_SECONDARY = "#B3B3B3"
TEXT_MUTED = "#727272"

# ── Multi-series chart colours ───────────────────────────────────────────────
# 20 colours ordered for maximum contrast on a dark background.
CHART_COLOURS = [
    GREEN,  # Spotify green
    "#B026FF",  # purple
    "#1E90FF",  # blue
    "#FF6B35",  # warm orange
    "#FF69B4",  # pink
    "#2EC4B6",  # teal
    "#FFD166",  # gold
    "#EF476F",  # coral red
    "#06D6A0",  # mint
    "#118AB2",  # cerulean
    "#E040FB",  # bright magenta
    "#00BCD4",  # cyan
    "#FF9800",  # amber
    "#8BC34A",  # light green
    "#7C4DFF",  # deep purple
    "#F44336",  # red
    "#26C6DA",  # light cyan
    "#FFAB40",  # orange accent
    "#CE93D8",  # lavender
    "#4DD0E1",  # aqua
]

# ── Delta / comparison indicators ────────────────────────────────────────────
POSITIVE_DELTA = "#1DB954"
NEGATIVE_DELTA = "#EF476F"

# ── Plotly layout defaults ───────────────────────────────────────────────────
DEFAULT_MARGIN = dict(l=40, r=20, t=40, b=40)

PLOTLY_LAYOUT = dict(
    paper_bgcolor=DARK_SURFACE,
    plot_bgcolor=DARK_SURFACE,
    font=dict(
        color=WHITE,
        family="Circular, Helvetica, Arial, sans-serif",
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
    gridcolor="#333333",
    zerolinecolor="#444444",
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
    "borderLeft": f"4px solid {GREEN}",
}
