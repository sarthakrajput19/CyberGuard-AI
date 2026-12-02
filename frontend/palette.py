"""The colour system. Pure data, no Streamlit.

Deep teal-tinted graphite surfaces (like dark water or a forest at dusk), soft white text,
emerald as the brand colour and cyan as the second accent. Amber means "look at this", red is kept for anomalies and High severity only.
Two modes exist: dark (the constants below) and light (the ``LIGHT_*`` constants). ``THEMES`` holds both
and ``set_mode`` / ``active`` choose the one the charts and the clock use. Every text colour of both
modes is checked against every surface by ``tests/test_frontend_logic.py`` (WCAG contrast of at least 4.5).
"""

from __future__ import annotations

from dataclasses import dataclass

# Surfaces
BG = "#0c1416"  # page background, deep teal graphite
SIDEBAR_BG = "#081012"  # slightly darker than the page
SURFACE = "#121b1e"  # cards and panels
SURFACE_ALT = "#192529"  # hover, active and input backgrounds
BORDER = "#26363a"
DIVIDER = "#1c2a2e"

# Text
TEXT = "#e8f0ee"  # soft white with a hint of green
TEXT_MUTED = "#a5b8b8"
TEXT_FAINT = "#869b9c"

# Accents
EMERALD = "#34d399"  # brand, primary actions, active navigation
CYAN = "#22d3ee"  # secondary accent, information
GREEN = "#6bc58f"  # normal and healthy status (a calmer green than the brand colour)
AMBER = "#fbbf24"  # warning and Medium severity
RED = "#f87171"  # controlled red: anomalies and High severity only
VIOLET = "#a78bfa"
BLUE = "#60a5fa"
TEAL = "#2dd4bf"
SLATE = "#94a3b8"  # neutral data series
PINK = "#f472b6"
LIME = "#a3e635"
ORANGE = "#fb923c"
INDIGO = "#818cf8"
ON_ACCENT = "#06231b"  # text on an emerald or cyan fill

SEVERITY_COLORS = {"High": RED, "Medium": AMBER, "Low": CYAN}
PREDICTION_COLORS = {"Anomaly Detected": RED, "Normal Traffic": EMERALD}
STATE_GROUP_COLORS = {"Active": EMERALD, "Listening": CYAN, "Transitional": AMBER, "UDP": VIOLET}
PROTOCOL_COLORS = {"TCP": CYAN, "UDP": VIOLET}

#: Categorical series for charts that need several distinguishable colours.
CHART_COLORS = [CYAN, EMERALD, VIOLET, AMBER, PINK, BLUE, LIME, ORANGE, TEAL, INDIGO]

#: Accent names accepted by ``ui.Kpi(accent=...)`` mapped to colours.
ACCENTS = {
    "emerald": EMERALD,
    "cyan": CYAN,
    "green": GREEN,
    "amber": AMBER,
    "red": RED,
    "violet": VIOLET,
    "blue": BLUE,
    "teal": TEAL,
    "slate": SLATE,
    "pink": PINK,
    "lime": LIME,
    "orange": ORANGE,
    "indigo": INDIGO,
}

# ---------------------------------------------------------------------------
# Light mode ("white mode"): airy white surfaces, deep readable accents
# ---------------------------------------------------------------------------
LIGHT_BG = "#f2f7f6"
LIGHT_SIDEBAR_BG = "#ffffff"
LIGHT_SURFACE = "#ffffff"
LIGHT_SURFACE_ALT = "#ebf3f1"
LIGHT_BORDER = "#cfe0dc"
LIGHT_DIVIDER = "#e0ebe8"
LIGHT_TEXT = "#0e1e1c"
LIGHT_TEXT_MUTED = "#3f5456"
LIGHT_TEXT_FAINT = "#566c6e"
LIGHT_EMERALD = "#047857"
LIGHT_CYAN = "#0e7490"
LIGHT_GREEN = "#166534"
LIGHT_AMBER = "#955a05"
LIGHT_RED = "#b91c1c"
LIGHT_VIOLET = "#6d28d9"
LIGHT_BLUE = "#1d4ed8"
LIGHT_ON_ACCENT = "#ffffff"

#: Dark accent -> the deeper colour used in light mode (charts and text), so nothing washes out on white.
LIGHT_SWAP = {
    EMERALD: "#059669", CYAN: "#0891b2", GREEN: "#16a34a", AMBER: "#d97706", RED: "#dc2626", VIOLET: "#7c3aed",
    BLUE: "#2563eb", TEAL: "#0d9488", SLATE: "#64748b", PINK: "#db2777", LIME: "#65a30d", ORANGE: "#ea580c",
    INDIGO: "#4f46e5", TEXT: LIGHT_TEXT, TEXT_MUTED: LIGHT_TEXT_MUTED,
}


@dataclass(frozen=True)
class Theme:
    """Everything that differs between dark and light mode."""

    name: str
    bg: str
    sidebar: str
    surface: str
    alt: str
    border: str
    divider: str
    text: str
    muted: str
    faint: str
    emerald: str
    cyan: str
    green: str
    amber: str
    red: str
    violet: str
    blue: str
    on_accent: str
    plotly_template: str


DARK = Theme("dark", BG, SIDEBAR_BG, SURFACE, SURFACE_ALT, BORDER, DIVIDER, TEXT, TEXT_MUTED, TEXT_FAINT,
             EMERALD, CYAN, GREEN, AMBER, RED, VIOLET, BLUE, ON_ACCENT, "plotly_dark")
LIGHT = Theme("light", LIGHT_BG, LIGHT_SIDEBAR_BG, LIGHT_SURFACE, LIGHT_SURFACE_ALT, LIGHT_BORDER, LIGHT_DIVIDER, LIGHT_TEXT,
              LIGHT_TEXT_MUTED, LIGHT_TEXT_FAINT, LIGHT_EMERALD, LIGHT_CYAN, LIGHT_GREEN, LIGHT_AMBER, LIGHT_RED, LIGHT_VIOLET,
              LIGHT_BLUE, LIGHT_ON_ACCENT, "plotly_white")
THEMES = {"dark": DARK, "light": LIGHT}
DEFAULT_MODE = "dark"
_state = {"mode": DEFAULT_MODE}


def normalize_mode(value: object) -> str:
    """``"dark"`` or ``"light"``; anything else becomes the default."""
    return value if isinstance(value, str) and value in THEMES else DEFAULT_MODE


def set_mode(mode: object) -> str:
    """Choose the mode the charts and the clock draw in. Returns the mode that was set."""
    _state["mode"] = normalize_mode(mode)
    return _state["mode"]


def active() -> Theme:
    return THEMES[_state["mode"]]


def chart_color(color: str, mode: str | None = None) -> str:
    """A dark-mode palette colour as it should appear in the given (or the active) mode."""
    mode = normalize_mode(mode) if mode else _state["mode"]
    return LIGHT_SWAP.get(color.lower(), color) if mode == "light" else color


#: Text colour / background pairs the dashboard actually uses (checked by the tests).
TEXT_PAIRS: tuple[tuple[str, str], ...] = tuple(
    (fg, bg)
    for fg in (TEXT, TEXT_MUTED, TEXT_FAINT, EMERALD, CYAN, GREEN, AMBER, RED, VIOLET, BLUE)
    for bg in (BG, SURFACE, SURFACE_ALT, SIDEBAR_BG)
) + ((ON_ACCENT, EMERALD), (ON_ACCENT, CYAN))

#: The same pairs for light mode.
LIGHT_TEXT_PAIRS: tuple[tuple[str, str], ...] = tuple(
    (fg, bg)
    for fg in (LIGHT_TEXT, LIGHT_TEXT_MUTED, LIGHT_TEXT_FAINT, LIGHT_EMERALD, LIGHT_CYAN, LIGHT_GREEN, LIGHT_AMBER, LIGHT_RED, LIGHT_VIOLET, LIGHT_BLUE)
    for bg in (LIGHT_BG, LIGHT_SURFACE, LIGHT_SURFACE_ALT, LIGHT_SIDEBAR_BG)
) + ((LIGHT_ON_ACCENT, LIGHT_EMERALD), (LIGHT_ON_ACCENT, LIGHT_CYAN))


def all_colors() -> set[str]:
    """Every ``#rrggbb`` colour the palette defines, light mode and chart swaps included (lower case)."""
    found = {v.lower() for v in globals().values() if isinstance(v, str) and len(v) == 7 and v.startswith("#")}
    return found | {v.lower() for v in LIGHT_SWAP.values()}


def rgb(color: str) -> tuple[int, int, int]:
    """``#rrggbb`` to ``(r, g, b)``."""
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def rgba(color: str, alpha: float) -> str:
    """A palette colour with transparency, for soft glows, fills and tints (``alpha`` from 0 to 1)."""
    if not 0 <= alpha <= 1:
        raise ValueError("alpha must be between 0 and 1")
    r, g, b = rgb(color)
    return f"rgba({r},{g},{b},{alpha:g})"


def _linear(channel: int) -> float:
    c = channel / 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(color: str) -> float:
    r, g, b = (int(color.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _linear(r) + 0.7152 * _linear(g) + 0.0722 * _linear(b)


def contrast_ratio(foreground: str, background: str) -> float:
    """WCAG contrast ratio between two ``#rrggbb`` colours (4.5 is the AA minimum for body text)."""
    a, b = relative_luminance(foreground), relative_luminance(background)
    lighter, darker = max(a, b), min(a, b)
    return (lighter + 0.05) / (darker + 0.05)
