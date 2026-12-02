"""Streamlit styling: one stylesheet per mode (dark or light) and the shared Plotly look.

Selectors are kept to ones that do not depend on Streamlit's internal markup where possible:
the navigation, the theme switch and the panels are found through the ``st-key-<key>`` class
Streamlit puts on every element that has a ``key``. Colours come from ``palette.py`` only.
"""

from __future__ import annotations

import re

from .palette import (
    ACCENTS,
    CHART_COLORS,
    LIGHT_SWAP,
    PREDICTION_COLORS,
    SEVERITY_COLORS,
    STATE_GROUP_COLORS,
    Theme,
    active,
    chart_color,
    normalize_mode,
    rgba,
    THEMES,
)

__all__ = ["PREDICTION_COLORS", "SEVERITY_COLORS", "STATE_GROUP_COLORS", "build_css", "inject_css", "style_plotly"]

_CSS = """
<style>
:root {
    --bg: __BG__; --sidebar: __SIDEBAR__; --surface: __SURFACE__; --alt: __ALT__; --border: __BORDER__; --divider: __DIVIDER__;
    --text: __TEXT__; --muted: __MUTED__; --faint: __FAINT__;
    --emerald: __EMERALD__; --cyan: __CYAN__; --green: __GREEN__; --amber: __AMBER__; --red: __RED__; --violet: __VIOLET__; --on-accent: __ON_ACCENT__;
    --card: __SURFACE__; --shadow: __SHADOW__;
    --radius: 14px; --ease: cubic-bezier(.22, .8, .3, 1);
}
__ACCENT_VARS__
@property --angle { syntax: "<angle>"; inherits: false; initial-value: 0deg; }
html, body, .stApp, button, input, textarea, select {
    font-family: Inter, "Segoe UI", system-ui, -apple-system, Roboto, "Helvetica Neue", Arial, sans-serif;
}
/* A faint glow at the top corners, like light on water. It is fixed, so it never scrolls or covers content. */
.stApp {
    background: radial-gradient(900px 480px at 92% -160px, ~emerald/__GLOW1__~, transparent 66%), radial-gradient(760px 420px at -6% -80px, ~cyan/__GLOW2__~, transparent 64%), var(--bg);
    background-attachment: fixed; color: var(--text);
}
::selection { background: ~emerald/32~; }
* { scrollbar-width: thin; scrollbar-color: var(--border) transparent; }
*::-webkit-scrollbar { width: 9px; height: 9px; }
*::-webkit-scrollbar-thumb { background: var(--border); border-radius: 8px; border: 2px solid transparent; background-clip: padding-box; }
*::-webkit-scrollbar-thumb:hover { background: var(--faint); background-clip: padding-box; border: 2px solid transparent; }

@keyframes rise { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }
@keyframes pulse { 0% { box-shadow: 0 0 0 0 var(--pulse); } 70% { box-shadow: 0 0 0 7px transparent; } 100% { box-shadow: 0 0 0 0 transparent; } }
@keyframes orbit { to { --angle: 360deg; } }
@keyframes sheen { from { background-position: 0 0, 0 0, 0 0, 0% 25%; } to { background-position: 0 0, 0 0, 0 0, 100% 75%; } }

/* The header is frosted glass: content scrolls beneath it, and the page content starts below it, so headings are never clipped. */
header[data-testid="stHeader"] { background: ~bg/88~; backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px); border-bottom: 1px solid var(--divider); }
[data-testid="stAppDeployButton"], [data-testid="stDecoration"], #MainMenu, footer { display: none !important; }
.block-container, [data-testid="stMainBlockContainer"] { padding: 4.4rem 2rem 3rem; max-width: 1480px; }
div[data-testid="stVerticalBlock"] { gap: .95rem; }
h2, h3, h4 { color: var(--text) !important; font-weight: 600 !important; letter-spacing: -.01em; }
h3 { font-size: 1.1rem !important; }
h4 { font-size: .98rem !important; }
p, li, label, [data-testid="stCaptionContainer"] { color: var(--muted); }
hr { border-color: var(--border) !important; margin: 1rem 0 !important; }
code { color: var(--cyan); background: var(--alt); border-radius: 6px; padding: 1px 6px; }
a { color: var(--cyan); transition: color .16s ease; }
a:hover { color: var(--emerald); }

/* ---------- the theme switch at the top of every page ---------- */
.crumb { display: flex; align-items: center; gap: 9px; min-height: 40px; color: var(--faint); font-size: 13px; letter-spacing: .02em; }
.crumb b { color: var(--text); font-weight: 600; }
.crumb i { width: 6px; height: 6px; border-radius: 50%; background: linear-gradient(135deg, var(--emerald), var(--cyan)); }
div[class*="st-key-themebtn_"] button, div[class*="st-key-themeactive_"] button {
    min-height: 38px; border-radius: 999px; font-weight: 600; font-size: 13.5px; gap: 7px;
    transition: background .2s var(--ease), color .2s var(--ease), border-color .2s var(--ease), box-shadow .2s var(--ease);
}
div[class*="st-key-themebtn_"] button { background: var(--surface); color: var(--muted); border: 1.5px solid var(--border); }
div[class*="st-key-themebtn_"] button:hover { color: var(--text); border-color: var(--cyan); box-shadow: 0 0 18px -6px ~cyan/70~; }
div[class*="st-key-themeactive_"] button, div[class*="st-key-themeactive_"] button:hover {
    background: linear-gradient(135deg, var(--emerald), var(--cyan)) !important; color: var(--on-accent) !important;
    border: 1.5px solid transparent !important; box-shadow: 0 8px 22px -10px ~emerald/85~;
}
div[class*="st-key-themeactive_"] button p, div[class*="st-key-themebtn_"] button p { margin: 0; color: inherit; }

/* ---------- sidebar and navigation ---------- */
section[data-testid="stSidebar"] { background: linear-gradient(180deg, ~emerald/6~, transparent 220px), var(--sidebar); border-right: 1px solid var(--border); }
section[data-testid="stSidebar"] [data-testid="stSidebarContent"] { padding: .4rem .2rem 1rem; }
.brand { display: flex; align-items: center; gap: 12px; padding: 6px 8px 16px; margin-bottom: 8px; border-bottom: 1px solid var(--divider); }
.brand-mark { width: 38px; height: 38px; border-radius: 11px; display: flex; align-items: center; justify-content: center;
    background: linear-gradient(135deg, var(--emerald), var(--cyan)); color: var(--on-accent); box-shadow: 0 8px 20px -10px ~emerald/80~; }
.brand-name { color: var(--text); font-size: 16px; font-weight: 700; line-height: 1.15; letter-spacing: -.01em; }
.brand-sub { color: var(--faint); font-size: 11.5px; line-height: 1.3; }
.nav-caption { color: var(--faint); font-size: 11px; font-weight: 600; letter-spacing: .12em; text-transform: uppercase; margin: 6px 10px 6px; }

/* Navigation: every item is a full-width button, so the whole row is the click target. */
div[class*="st-key-navitem_"], div[class*="st-key-navactive_"] { width: 100%; }
div[class*="st-key-navitem_"] button, div[class*="st-key-navactive_"] button {
    width: 100%; justify-content: flex-start; text-align: left; gap: 12px; min-height: 44px; padding: 0 14px;
    border: 0; border-left: 3px solid transparent; border-radius: 10px; box-shadow: none;
    background: transparent; color: var(--muted); font-size: 14px; font-weight: 500;
    transition: background .2s var(--ease), color .2s var(--ease), border-color .2s var(--ease), padding-left .2s var(--ease);
}
div[class*="st-key-navitem_"] button p, div[class*="st-key-navactive_"] button p { margin: 0; font-size: 14px; color: inherit; }
div[class*="st-key-navitem_"] button:hover { background: var(--alt); color: var(--text); border-left-color: var(--border); padding-left: 17px; }
div[class*="st-key-navactive_"] button, div[class*="st-key-navactive_"] button:hover {
    background: linear-gradient(90deg, ~emerald/20~, ~cyan/4~ 70%, transparent);
    border-left-color: var(--emerald); color: var(--text); font-weight: 600;
}
div[class*="st-key-navactive_"] [data-testid="stIconMaterial"] { color: var(--emerald); }
div[class*="st-key-navitem_"] [data-testid="stIconMaterial"] { color: var(--faint); transition: color .2s var(--ease); }
div[class*="st-key-navitem_"] button:hover [data-testid="stIconMaterial"] { color: var(--cyan); }
.side-meta { color: var(--faint); font-size: 12px; line-height: 1.5; margin-top: 4px; overflow-wrap: anywhere; }
.side-meta b { color: var(--muted); font-weight: 600; }
.side-card .pill { margin: 0 6px 6px 0; }

/* ---------- hero, page header and status bar ---------- */
.hero { position: relative; overflow: hidden; border-radius: 18px; padding: 24px 28px; animation: rise .5s var(--ease) both; }
.hero-rings { position: absolute; right: -90px; top: 50%; width: 400px; height: 400px; transform: translateY(-50%); border-radius: 50%; pointer-events: none;
    background: repeating-radial-gradient(circle, transparent 0 40px, ~emerald/16~ 40px 41px);
    -webkit-mask-image: radial-gradient(circle, black 0 36%, transparent 70%); mask-image: radial-gradient(circle, black 0 36%, transparent 70%); }
.hero-body { position: relative; z-index: 1; max-width: 760px; }
.hero-top { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-bottom: 8px; }
.hero-eyebrow { color: var(--emerald); font-size: 12px; font-weight: 700; letter-spacing: .14em; text-transform: uppercase; }
.hero h1 { margin: 0; padding: 0; color: var(--text); font-size: 2rem; font-weight: 700; letter-spacing: -.025em; line-height: 1.2; }
.hero-text { margin: .55rem 0 0; color: var(--muted); font-size: 1rem; line-height: 1.6; max-width: 66ch; }
.hero-tag { display: inline-flex; align-items: center; gap: 7px; padding: 4px 11px; border-radius: 999px; font-size: 12.5px; font-weight: 600;
    background: ~surface/70~; border: 1px solid var(--border); color: var(--text); }
.hero-tag i { width: 8px; height: 8px; border-radius: 50%; background: var(--cyan); --pulse: ~cyan/45~; animation: pulse 2.6s ease-out infinite; }
.hero-good .hero-tag i { background: var(--green); --pulse: ~green/45~; }
.hero-warn .hero-tag i { background: var(--amber); --pulse: ~amber/45~; }
.hero-bad .hero-tag i { background: var(--red); --pulse: ~red/45~; }
.page-head { position: relative; padding-bottom: .8rem; border-bottom: 1px solid var(--divider); margin-bottom: .2rem; animation: rise .45s var(--ease) both; }
.page-head::after { content: ""; position: absolute; left: 0; bottom: -1px; width: 72px; height: 2px; border-radius: 2px; background: linear-gradient(90deg, var(--emerald), var(--cyan), var(--violet)); }
.page-head h1 { margin: 0; padding: 0; font-size: 1.7rem; font-weight: 700; color: var(--text); letter-spacing: -.025em; line-height: 1.25; }
.page-head p { margin: .35rem 0 0; font-size: .95rem; color: var(--muted); }
.statusbar { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 14px; border-radius: var(--radius); padding: 13px 18px; }
.sb-left { display: flex; align-items: center; gap: 13px; min-width: 0; }
.sb-mark { width: 42px; height: 42px; border-radius: 12px; display: flex; align-items: center; justify-content: center;
    background: linear-gradient(135deg, var(--emerald), var(--cyan)); color: var(--on-accent); flex: 0 0 42px; box-shadow: 0 8px 20px -10px ~emerald/80~; }
.sb-name { color: var(--text); font-size: 18px; font-weight: 700; letter-spacing: -.01em; line-height: 1.2; }
.sb-sub { color: var(--faint); font-size: 12px; }
.sb-right { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 8px; }
.sb-system { display: inline-flex; align-items: center; gap: 8px; padding: 6px 13px; border-radius: 999px; font-size: 13px; font-weight: 600;
    border: 1px solid var(--border); background: var(--alt); color: var(--text); }
.sb-system i { width: 9px; height: 9px; border-radius: 50%; background: var(--faint); }
.sb-good i { background: var(--green); --pulse: ~green/45~; animation: pulse 2.4s ease-out infinite; }
.sb-warn i { background: var(--amber); box-shadow: 0 0 0 3px ~amber/16~; }
.sb-bad i { background: var(--red); box-shadow: 0 0 0 3px ~red/16~; }
.sb-updated { display: flex; align-items: center; gap: 6px; margin-top: 1px; font-variant-numeric: tabular-nums; }
.pill { display: inline-flex; align-items: center; gap: 7px; padding: 5px 11px; border-radius: 999px; font-size: 12.5px;
    border: 1px solid var(--border); background: var(--alt); color: var(--muted); white-space: nowrap; }
.pill b { color: var(--text); font-weight: 600; }
.pill i { width: 8px; height: 8px; border-radius: 50%; background: var(--faint); flex: 0 0 8px; }
.pill-good i { background: var(--green); } .pill-warn i { background: var(--amber); } .pill-bad i { background: var(--red); }

/* ---------- metric cards (each carries its own accent colour) ---------- */
.kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 14px; }
.kpi-grid-n2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.kpi-grid-n3, .kpi-grid-n6 { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.kpi-grid-n4 { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.kpi { position: relative; overflow: hidden; display: flex; align-items: flex-start; gap: 14px; min-width: 0; padding: 16px 17px; border-radius: var(--radius);
    transition: transform .2s var(--ease), box-shadow .25s var(--ease); }
.kpi:hover { transform: translateY(-2px); }
.kpi-icon { flex: 0 0 42px; width: 42px; height: 42px; border-radius: 12px; display: flex; align-items: center; justify-content: center;
    color: var(--a); background: var(--alt); border: 1px solid var(--border); }
@supports (background: color-mix(in srgb, red 10%, transparent)) {
    .kpi-icon { background: color-mix(in srgb, var(--a) 15%, transparent); border-color: color-mix(in srgb, var(--a) 36%, transparent); box-shadow: 0 0 16px -6px var(--a); }
}
.kpi-body { min-width: 0; flex: 1; }
.kpi-label { color: var(--muted); font-size: 13px; font-weight: 500; line-height: 1.3; overflow-wrap: anywhere; }
.kpi-value { color: var(--text); font-size: 26px; font-weight: 700; line-height: 1.25; margin-top: 2px; letter-spacing: -.025em;
    font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.kpi-value.kpi-long { font-size: 18px; line-height: 1.3; overflow-wrap: anywhere; letter-spacing: -.01em; }
.kpi-note { color: var(--faint); font-size: 12.5px; line-height: 1.4; margin-top: 2px; overflow-wrap: anywhere; }

.section-label { display: flex; align-items: center; gap: 10px; color: var(--faint); font-size: 11.5px; font-weight: 600; letter-spacing: .12em; text-transform: uppercase; margin: 6px 0 -2px; }
.section-label::after { content: ""; flex: 1; height: 1px; background: linear-gradient(90deg, var(--divider), transparent); }
.src-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 14px; }
.src { display: flex; gap: 12px; align-items: flex-start; border-radius: 12px; padding: 12px 14px; color: var(--text); font-size: 13px; }
.src-tag { flex: 0 0 26px; height: 26px; border-radius: 8px; background: ~cyan/12~; border: 1px solid ~cyan/45~; color: var(--cyan);
    font-size: 12px; font-weight: 700; display: flex; align-items: center; justify-content: center; }
.src-text { color: var(--muted); font-size: 12.5px; line-height: 1.45; margin-top: 2px; }

/* ---------- panels, notes, lists ---------- */
div[class*="st-key-panel_"] { padding: 16px 18px !important; animation: rise .45s var(--ease) both; }
.panel { padding: 16px 18px; }
.panel-title { display: flex; align-items: center; flex-wrap: wrap; color: var(--text); font-size: 14.5px; font-weight: 600; margin-bottom: 8px; }
.panel-title::before { content: ""; width: 3px; height: 14px; border-radius: 2px; margin-right: 9px; background: linear-gradient(180deg, var(--emerald), var(--cyan)); }
.panel-hint { color: var(--faint); font-size: 12px; font-weight: 400; margin-left: 9px; }
.callout { border: 1px solid var(--border); border-left: 3px solid var(--cyan); background: var(--surface); border-radius: 10px;
    padding: 11px 14px; color: var(--muted); font-size: 13px; line-height: 1.6; box-shadow: 0 0 22px -16px var(--cyan); }
.callout-good { border-left-color: var(--green); box-shadow: 0 0 22px -16px var(--green); } .callout-warn { border-left-color: var(--amber); box-shadow: 0 0 22px -16px var(--amber); }
.callout-bad { border-left-color: var(--red); box-shadow: 0 0 22px -16px var(--red); }
.status-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 9px 0; border-bottom: 1px solid var(--divider); font-size: 13px; }
.status-row:last-child { border-bottom: none; }
.status-label { color: var(--muted); }
.status { display: inline-flex; align-items: center; gap: 8px; color: var(--text); font-weight: 500; text-align: right; overflow-wrap: anywhere; }
.status i { width: 8px; height: 8px; border-radius: 50%; background: var(--faint); display: inline-block; flex: 0 0 8px; }
.status-good i { background: var(--green); box-shadow: 0 0 0 3px ~green/18~; } .status-warn i { background: var(--amber); box-shadow: 0 0 0 3px ~amber/18~; }
.status-bad i { background: var(--red); box-shadow: 0 0 0 3px ~red/18~; }
.chip { display: inline-block; padding: 3px 11px; border-radius: 999px; font-size: 12px; font-weight: 600; border: 1px solid var(--border); color: var(--muted); }
.chip-good { color: var(--green); border-color: ~green/60~; background: ~green/10~; } .chip-warn { color: var(--amber); border-color: ~amber/60~; background: ~amber/10~; }
.chip-bad { color: var(--red); border-color: ~red/60~; background: ~red/10~; }
.events { display: flex; flex-direction: column; gap: 0; max-height: 360px; overflow-y: auto; padding-right: 4px; }
.ev { display: flex; gap: 13px; padding: 0 0 15px; position: relative; }
.ev::before { content: ""; position: absolute; left: 4px; top: 16px; bottom: 0; width: 1px; background: linear-gradient(180deg, var(--border), transparent); }
.ev:last-child::before { display: none; }
.ev i { flex: 0 0 9px; width: 9px; height: 9px; border-radius: 50%; margin-top: 5px; background: var(--cyan); box-shadow: 0 0 0 3px ~cyan/18~, 0 0 10px ~cyan/60~; position: relative; z-index: 1; }
.ev-good i { background: var(--green); box-shadow: 0 0 0 3px ~green/20~, 0 0 10px ~green/60~; } .ev-warn i { background: var(--amber); box-shadow: 0 0 0 3px ~amber/20~, 0 0 10px ~amber/60~; }
.ev-bad i { background: var(--red); box-shadow: 0 0 0 3px ~red/20~, 0 0 10px ~red/60~; }
.ev-title { color: var(--text); font-size: 13px; font-weight: 600; line-height: 1.35; }
.ev-detail { color: var(--muted); font-size: 12.5px; line-height: 1.4; }
.ev-time { color: var(--faint); font-size: 11.5px; margin-top: 1px; font-variant-numeric: tabular-nums; }
.empty { text-align: center; padding: 28px 16px; border: 1.5px dashed ~emerald/45~; border-radius: 12px; background: ~emerald/4~; }
.empty-icon { display: inline-flex; width: 46px; height: 46px; align-items: center; justify-content: center; border-radius: 50%;
    color: var(--cyan); background: ~cyan/12~; box-shadow: 0 0 0 6px ~cyan/6~, 0 0 22px -4px ~cyan/50~; margin-bottom: 10px; }
.empty-title { color: var(--text); font-size: 14px; font-weight: 600; }
.empty-text { color: var(--muted); font-size: 12.5px; line-height: 1.55; margin: 3px auto 0; max-width: 46ch; }
.rc { display: flex; gap: 14px; align-items: flex-start; margin-bottom: 4px; }
.rc-title { color: var(--text); font-size: 15px; font-weight: 600; }
.rc-text { color: var(--muted); font-size: 12.5px; line-height: 1.5; margin-top: 2px; }

/* ---------- lit boxes: a bright gradient edge, an outer glow, light inside the box, and a slow sheen along the border ---------- */
.statusbar, .panel, .src, .side-card, div[class*="st-key-panel_"], details[data-testid="stExpander"], div[data-testid="stDataFrame"] {
    border: 1.5px solid transparent !important; border-radius: var(--radius) !important;
    background:
        radial-gradient(520px 230px at 6% -8%, ~emerald/__INNER1__~, transparent 72%) padding-box,
        radial-gradient(460px 250px at 104% 110%, ~violet/__INNER2__~, transparent 72%) padding-box,
        linear-gradient(var(--card), var(--card)) padding-box,
        linear-gradient(135deg, ~emerald/__EDGE1__~, ~cyan/__EDGE2__~ 34%, ~violet/__EDGE3__~ 68%, ~emerald/__EDGE1__~) border-box !important;
    background-size: auto, auto, auto, 260% 260% !important;
    box-shadow: 0 0 __GLOWSIZE__px -3px ~emerald/__GLOWA__~, 0 0 __GLOW2SIZE__px -8px ~violet/__GLOWB__~,
        inset 0 0 26px -14px ~cyan/__INNER3__~, 0 14px 30px -24px var(--shadow) !important;
    transition: box-shadow .3s var(--ease);
}
.statusbar, .panel, div[class*="st-key-panel_"] { animation: sheen 9s ease-in-out infinite alternate; }
div[class*="st-key-panel_"] { animation: rise .45s var(--ease) both, sheen 9s ease-in-out infinite alternate; }
.side-card { padding: 13px; margin: 18px 8px 4px; border-radius: 12px !important; }
.statusbar:hover, .panel:hover, .src:hover, div[class*="st-key-panel_"]:hover, details[data-testid="stExpander"]:hover {
    box-shadow: 0 0 34px -2px ~cyan/__HOVERA__~, 0 0 16px -4px ~emerald/__HOVERA__~, 0 0 __GLOW2SIZE__px -8px ~violet/__GLOWB__~,
        inset 0 0 30px -12px ~cyan/__INNER3__~, 0 14px 30px -24px var(--shadow) !important;
}
div[data-testid="stDataFrame"] { overflow: hidden; }
/* Charts sit on a soft light that gathers behind the middle of the plot, so a donut seems lit from inside. */
div[data-testid="stPlotlyChart"] { border-radius: 12px; background: radial-gradient(58% 68% at 50% 46%, ~cyan/__CHARTLIGHT__~, ~emerald/__CHARTLIGHT2__~ 46%, transparent 74%); }
/* Control rows: columns that cannot fit side by side wrap onto the next line instead of overlapping each other. */
[data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; row-gap: .8rem; }
[data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { min-width: min(100%, 190px) !important; }
.hero {
    border: 1.5px solid transparent;
    background: linear-gradient(115deg, ~emerald/__HEROA__~, ~cyan/__HEROB__~ 52%, transparent 85%) padding-box, linear-gradient(var(--card), var(--card)) padding-box,
        linear-gradient(120deg, ~emerald/__EDGE1__~, ~cyan/__EDGE2__~ 50%, ~violet/__EDGE3__~) border-box;
    box-shadow: 0 0 34px -14px ~emerald/__GLOWA__~, 0 18px 40px -28px var(--shadow);
}
.kpi {
    border: 1.5px solid transparent;
    --fill: linear-gradient(var(--card), var(--card));
    --edge: linear-gradient(140deg, var(--a), var(--border) 46%, var(--a));
    background: var(--fill) padding-box, var(--edge) border-box;
    box-shadow: 0 0 __GLOWSIZE__px -7px var(--a), 0 14px 30px -26px var(--shadow);
}
@supports (background: color-mix(in srgb, red 10%, transparent)) {
    .kpi {
        --fill: linear-gradient(165deg, color-mix(in srgb, var(--a) 9%, var(--card)), var(--card) 64%);
        --edge: linear-gradient(140deg, var(--a), color-mix(in srgb, var(--a) 18%, var(--border)) 46%, color-mix(in srgb, var(--a) 70%, transparent));
    }
}
.kpi:hover {
    background: var(--fill) padding-box, conic-gradient(from var(--angle), var(--a), transparent 26%, var(--a) 52%, transparent 78%, var(--a)) border-box;
    animation: orbit 3.2s linear infinite; box-shadow: 0 0 34px -6px var(--a), 0 18px 34px -26px var(--shadow);
}
.src-tag, .kpi-icon, .brand-mark, .sb-mark { box-sizing: border-box; }

/* ---------- Streamlit widgets ---------- */
div.stButton > button, div.stDownloadButton > button, div.stFormSubmitButton > button {
    border-radius: 10px; border: 1.5px solid var(--border); background: var(--alt); color: var(--text); font-weight: 500; min-height: 40px;
    transition: border-color .18s var(--ease), background .18s var(--ease), transform .12s var(--ease), box-shadow .18s var(--ease);
}
div.stButton > button:hover, div.stDownloadButton > button:hover, div.stFormSubmitButton > button:hover {
    border-color: var(--emerald); color: var(--text); background: ~emerald/8~; box-shadow: 0 0 20px -8px ~emerald/80~;
}
div.stButton > button:active, div.stDownloadButton > button:active { transform: translateY(1px); }
div.stButton > button:disabled, div.stDownloadButton > button:disabled { opacity: .45; }
div.stButton > button:focus-visible, div.stDownloadButton > button:focus-visible { outline: 2px solid var(--cyan); outline-offset: 2px; }
button[data-testid="stBaseButton-primary"], button[kind="primary"], button[data-testid="stBaseButton-primaryFormSubmit"] {
    background: linear-gradient(135deg, var(--emerald), ~emerald/82~) !important; color: var(--on-accent) !important; border-color: var(--emerald) !important; font-weight: 600 !important;
}
button[data-testid="stBaseButton-primary"]:hover, button[kind="primary"]:hover { filter: brightness(1.08); box-shadow: 0 10px 24px -10px ~emerald/85~; }
div[data-baseweb="input"], div[data-baseweb="textarea"], div[data-baseweb="select"] > div {
    background: var(--alt) !important; border-color: var(--border) !important; border-radius: 10px !important;
    transition: border-color .18s var(--ease), box-shadow .18s var(--ease);
}
div[data-baseweb="input"]:focus-within, div[data-baseweb="textarea"]:focus-within, div[data-baseweb="select"] > div:focus-within {
    border-color: var(--emerald) !important; box-shadow: 0 0 0 3px ~emerald/18~, 0 0 18px -4px ~emerald/60~ !important;
}
div[data-testid="stAlert"] { border-radius: 10px; }
button[data-baseweb="tab"] { padding: 9px 16px; color: var(--muted); border-radius: 8px 8px 0 0; transition: color .18s var(--ease), background .18s var(--ease); }
button[data-baseweb="tab"]:hover { color: var(--text); background: ~emerald/8~; }
button[data-baseweb="tab"][aria-selected="true"] { color: var(--emerald); font-weight: 600; }
div[data-baseweb="tab-highlight"] { background: linear-gradient(90deg, var(--emerald), var(--cyan)) !important; height: 3px !important; border-radius: 3px 3px 0 0; }
div[data-baseweb="tab-border"] { background-color: var(--divider) !important; }
iframe { border: none; }
__LIGHT_OVERRIDES__
@media (max-width: 1280px) { .kpi-grid-n4 { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 1000px) { .kpi-grid-n3 { grid-template-columns: 1fr; } .kpi-grid-n6 { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 640px) { .kpi-grid-n2, .kpi-grid-n4, .kpi-grid-n6 { grid-template-columns: 1fr; } }
@media (max-width: 900px) {
    .block-container, [data-testid="stMainBlockContainer"] { padding: 4.2rem .9rem 2rem; }
    .kpi-value { font-size: 22px; }
    .sb-right { width: 100%; justify-content: flex-start; }
    .hero { padding: 20px 18px; }
    .hero h1 { font-size: 1.55rem; }
    .hero-rings { right: -200px; opacity: .6; }
}
@media (prefers-reduced-motion: reduce) {
    *, *::before, *::after { animation: none !important; transition: none !important; }
}
</style>
"""

#: Extra rules for light mode only. Streamlit's own widgets are drawn for a dark base theme, so their text, popups and
#: canvases are recoloured here. ``!important`` is needed because Streamlit sets these colours with its own classes.
_LIGHT_OVERRIDES = """
.stApp, [data-testid="stApp"], [data-testid="stAppViewContainer"] { color: var(--text) !important; }
[data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li, [data-testid="stWidgetLabel"] p, label p,
[data-testid="stCaptionContainer"], [data-testid="stRadio"] label, [data-testid="stToggle"] label, [data-testid="stCheckbox"] label { color: var(--muted) !important; }
h1, h2, h3, h4, h5, [data-testid="stHeading"] { color: var(--text) !important; }
[data-testid="stHeader"], header[data-testid="stHeader"] { color: var(--text); }
[data-testid="stToolbar"] button, [data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapseButton"] button { color: var(--muted) !important; }
div[data-baseweb="input"] input, div[data-baseweb="textarea"] textarea, div[data-baseweb="select"] div, div[data-baseweb="select"] input, div[data-baseweb="select"] span { color: var(--text) !important; }
div[data-baseweb="input"] button, div[data-baseweb="select"] svg { color: var(--muted) !important; fill: var(--muted); }
div[data-baseweb="popover"], div[data-baseweb="popover"] > div, ul[role="listbox"], div[data-baseweb="menu"] { background: var(--surface) !important; color: var(--text) !important; }
ul[role="listbox"] li, li[role="option"] { background: var(--surface) !important; color: var(--text) !important; }
li[role="option"]:hover, li[role="option"][aria-selected="true"] { background: var(--alt) !important; }
details[data-testid="stExpander"] summary, details[data-testid="stExpander"] summary p, details[data-testid="stExpander"] summary span { color: var(--text) !important; }
div[data-testid="stAlert"] { background: ~amber/12~ !important; border: 1px solid ~amber/35~ !important; }
div[data-testid="stAlert"] *, div[data-testid="stAlert"] p { color: var(--text) !important; }
div[data-testid="stFileUploaderDropzone"] { background: var(--alt) !important; border: 1.5px dashed var(--border) !important; }
div[data-testid="stFileUploaderDropzone"] *, div[data-testid="stFileUploaderDropzone"] small { color: var(--muted) !important; }
[data-testid="stRadio"] label[data-baseweb="radio"]:not(:has(input:checked)) > div:first-child { background-color: var(--surface) !important; border-color: var(--faint) !important; }
div[data-testid="stDataFrame"] canvas { filter: invert(.92) hue-rotate(180deg) saturate(.9); }
[data-testid="stJson"] { filter: invert(.9) hue-rotate(180deg); border-radius: 10px; }
div[data-testid="stProgress"] > div > div { background: var(--alt) !important; }
div[data-baseweb="tab-list"] button p { color: inherit !important; }
button[data-baseweb="tab"][aria-selected="true"] p { color: var(--emerald) !important; }
div[data-testid="stSpinner"] * { color: var(--muted) !important; }
div[data-baseweb="slider"] div[role="slider"] { box-shadow: 0 0 0 3px ~emerald/25~; }
code { background: var(--alt) !important; color: var(--cyan) !important; }
.stApp { background-attachment: fixed; }
"""


#: Per-mode strengths for the background glow, the border gradient, the glow around boxes and the hover light.
_LOOK = {
    "dark": {"GLOW1": "9", "GLOW2": "7", "EDGE1": "85", "EDGE2": "60", "EDGE3": "72", "GLOWSIZE": "24", "GLOWA": "55", "HOVERA": "62",
             "GLOW2SIZE": "42", "GLOWB": "34", "INNER1": "11", "INNER2": "9", "INNER3": "46", "CHARTLIGHT": "9", "CHARTLIGHT2": "4",
             "HEROA": "15", "HEROB": "6", "SHADOW": "rgba(0,0,0,.75)"},
    "light": {"GLOW1": "11", "GLOW2": "9", "EDGE1": "92", "EDGE2": "68", "EDGE3": "78", "GLOWSIZE": "22", "GLOWA": "42", "HOVERA": "50",
              "GLOW2SIZE": "38", "GLOWB": "28", "INNER1": "10", "INNER2": "8", "INNER3": "34", "CHARTLIGHT": "11", "CHARTLIGHT2": "5",
              "HEROA": "14", "HEROB": "7", "SHADOW": "rgba(15,50,45,.30)"},
}


def _vivid(theme: Theme, name: str) -> str:
    """The accent used for glows and fills: the bright colour in dark mode, the deeper chart colour in light mode."""
    value = getattr(theme, name)
    return LIGHT_SWAP.get(getattr(THEMES["dark"], name), value) if theme.name == "light" else value


def _accent_vars(theme: Theme) -> str:
    return "\n".join(f".acc-{name} {{ --a: {chart_color(value, theme.name)}; }}" for name, value in ACCENTS.items())


#: ``~name/NN~`` in the stylesheet means "this colour at NN percent opacity".
_TINT = re.compile(r"~([a-z_]+)/(\d{1,3})~")


def build_css(mode: str = "dark") -> str:
    """Return the stylesheet for ``mode`` with the palette filled in (no blank lines: Markdown would end the block)."""
    mode = normalize_mode(mode)
    theme = THEMES[mode]
    look = _LOOK[mode]
    tints = {
        "bg": theme.bg, "surface": theme.surface, "emerald": _vivid(theme, "emerald"), "cyan": _vivid(theme, "cyan"),
        "green": _vivid(theme, "green"), "amber": _vivid(theme, "amber"), "red": _vivid(theme, "red"), "violet": _vivid(theme, "violet"),
    }
    css = _CSS.replace("__LIGHT_OVERRIDES__", _LIGHT_OVERRIDES if mode == "light" else "")
    replacements = {
        "__ACCENT_VARS__": _accent_vars(theme),
        "__SIDEBAR__": theme.sidebar, "__SURFACE__": theme.surface, "__ALT__": theme.alt, "__BORDER__": theme.border,
        "__DIVIDER__": theme.divider, "__MUTED__": theme.muted, "__FAINT__": theme.faint, "__TEXT__": theme.text, "__BG__": theme.bg,
        "__EMERALD__": theme.emerald, "__CYAN__": theme.cyan, "__GREEN__": theme.green, "__AMBER__": theme.amber, "__RED__": theme.red,
        "__VIOLET__": theme.violet, "__ON_ACCENT__": theme.on_accent,
        **{f"__{key}__": value for key, value in look.items()},
    }
    for token, value in replacements.items():
        css = css.replace(token, value)
    css = _TINT.sub(lambda m: rgba(tints[m.group(1)], int(m.group(2)) / 100), css)
    return "\n".join(line for line in css.splitlines() if line.strip())


def inject_css(mode: str = "dark") -> None:
    import streamlit as st  # imported here so build_css() and style_plotly() work (and are testable) without Streamlit

    st.markdown(build_css(mode), unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------

_HEX = re.compile(r"#[0-9a-fA-F]{6}")
_RECOLOR_PATHS = (("marker", "color"), ("marker", "colors"), ("line", "color"))


def _swap(value):
    """A dark-mode colour (or a list of them) as it should look in light mode."""
    if isinstance(value, str):
        return LIGHT_SWAP.get(value.lower(), value)
    if isinstance(value, (list, tuple)):
        return [_swap(item) for item in value]
    return value


def _recolor_for_light(fig) -> None:
    """Charts are built with the dark palette; in light mode every known colour becomes its deeper twin."""
    for trace in getattr(fig, "data", ()):
        raw = trace.to_plotly_json()
        changes: dict[str, dict] = {}
        for group, prop in _RECOLOR_PATHS:
            current = (raw.get(group) or {}).get(prop)
            swapped = _swap(current) if current is not None else None
            if swapped is not None and swapped != current:
                changes.setdefault(group, {})[prop] = swapped
        if changes:
            trace.update(changes)


def _glow_lines(fig, line_traces, theme: Theme) -> None:
    """Draw a wide, faint copy of each line underneath it, so the line seems to give off light."""
    add_trace = getattr(fig, "add_trace", None)
    if not callable(add_trace):
        return
    originals = list(fig.data)
    glows = []
    for trace in line_traces:
        color = getattr(getattr(trace, "line", None), "color", None)
        if not (isinstance(color, str) and _HEX.fullmatch(color)):
            continue
        glow = type(trace)(trace.to_plotly_json())
        glow.update(line=dict(width=11, color=rgba(color, 0.16 if theme.name == "dark" else 0.14), shape="spline", smoothing=0.85),
                    marker=dict(size=1, color=rgba(color, 0)), fill="none", hoverinfo="skip", showlegend=False, name=None)
        glows.append(glow)
    if glows:
        fig.data = tuple(glows) + tuple(originals)


#: Share of the plot a donut fills once its halo rings are added around it.
DONUT_SCALE = 0.84


def _centered(scale: float) -> dict:
    """A pie ``domain`` that is a square of ``scale`` times the plot, centred. A pie's radius follows the smaller side."""
    low, high = round(0.5 - scale / 2, 4), round(0.5 + scale / 2, 4)
    return dict(x=[low, high], y=[low, high])


def _glow_pies(fig, pie_traces, theme: Theme) -> None:
    """Draw soft rings of the slice colours around (and, for a donut, inside) every pie, so it seems to give off light.

    The rings are extra pies drawn underneath: same values, order and colours, low opacity, no labels, no hover and no legend entry.
    The real pie is shrunk to ``DONUT_SCALE`` so there is room for the outer rings.
    """
    originals = list(fig.data)
    halos = []
    strength = 1.0 if theme.name == "dark" else 0.85
    for trace in pie_traces:
        raw = trace.to_plotly_json()
        hole = float(raw.get("hole") or 0)
        trace.update(domain=_centered(DONUT_SCALE))

        def ring(scale: float, inner: float, alpha: float):
            piece = type(trace)(raw)
            piece.update(domain=_centered(scale), hole=round(inner, 4), opacity=round(alpha * strength, 3), textinfo="none", hoverinfo="skip",
                         showlegend=False, pull=0, marker=dict(line=dict(width=0)))
            return piece

        # outside, brightest next to the donut and fading outwards (each ring covers from the donut's edge to its own edge)
        for scale, alpha in ((1.0, 0.16), (0.93, 0.16), (0.88, 0.18)):
            halos.append(ring(scale, DONUT_SCALE / scale, alpha))
        # inside the hole, brightest next to the donut's inner edge
        if hole >= 0.3:
            inner_scale = DONUT_SCALE * hole
            for inner, alpha in ((0.8, 0.2), (0.9, 0.2)):
                halos.append(ring(inner_scale, inner, alpha))
    if halos:
        fig.data = tuple(halos) + tuple(originals)


def bar_height(rows: int, minimum: int = 215, per_row: int = 30, cap: int = 380) -> int:
    """Chart height for a horizontal bar chart with ``rows`` bars, so every bar keeps room for its own label."""
    return max(minimum, min(cap, per_row * max(rows, 0) + 74))


def _polish(fig, theme: Theme) -> None:
    """Make charts feel lit and colourful: glowing smooth lines, multi-colour rounded bars, separated donut slices.

    Purely cosmetic, so it is kept apart from the layout code and is never allowed to break a page.
    """
    traces = list(getattr(fig, "data", ()))
    kinds = {getattr(t, "type", "") for t in traces}
    line_traces = [t for t in traces if getattr(t, "type", "") == "scatter" and "lines" in str(getattr(t, "mode", "") or "")]
    for trace in line_traces:
        color = getattr(getattr(trace, "line", None), "color", None)
        trace.update(line=dict(shape="spline", smoothing=0.85, width=2.8), marker=dict(size=7, line=dict(width=2, color=theme.surface)))
        if isinstance(color, str) and _HEX.fullmatch(color):
            trace.update(fill="tozeroy", fillcolor=rgba(color, 0.10))
    if line_traces and len(line_traces) == len(traces):
        fig.update_layout(hovermode="x unified")
        fig.update_xaxes(showgrid=False)
    if "bar" in kinds:
        fig.update_traces(marker_cornerradius=7, selector=dict(type="bar"))
        bars = [t for t in traces if getattr(t, "type", "") == "bar"]
        if len(bars) == 1:
            colors = getattr(getattr(bars[0], "marker", None), "color", None)
            values = getattr(bars[0], "x", None)
            if values is None:
                values = getattr(bars[0], "y", None)
            points = len(values) if values is not None else 0
            if (colors is None or isinstance(colors, str)) and points >= 2:
                palette_cycle = [chart_color(c, theme.name) for c in CHART_COLORS]
                bars[0].update(marker=dict(color=[palette_cycle[i % len(palette_cycle)] for i in range(points)]))
        fig.update_traces(marker_line_width=1.2, marker_line_color=rgba(theme.text, 0.22), selector=dict(type="bar"))
    if "pie" in kinds:
        fig.update_traces(marker=dict(line=dict(color=theme.surface, width=3)), rotation=90, selector=dict(type="pie"))
    if line_traces:
        _glow_lines(fig, line_traces, theme)
    pies = [t for t in traces if getattr(t, "type", "") == "pie"]
    if pies:
        _glow_pies(fig, pies, theme)


def style_plotly(fig, height: int = 300):
    """Apply the shared look in the active mode: transparent background, quiet grid, palette colours, readable hover."""
    theme = active()
    if theme.name == "light":
        try:
            _recolor_for_light(fig)
        except (ValueError, TypeError, AttributeError, KeyError):
            pass  # a figure that cannot be recoloured keeps its dark-mode colours
    fig.update_layout(
        template=theme.plotly_template,
        height=height,
        autosize=True,
        title=None,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        colorway=[chart_color(c, theme.name) for c in CHART_COLORS],
        font=dict(color=theme.muted, size=12.5, family='Inter, "Segoe UI", system-ui, sans-serif'),
        margin=dict(l=6, r=6, t=40, b=6),
        legend=dict(orientation="h", yanchor="bottom", y=1.03, xanchor="left", x=0, bgcolor="rgba(0,0,0,0)", title_text="",
                    font=dict(color=theme.muted, size=12.5), itemsizing="constant", tracegroupgap=4),
        hoverlabel=dict(bgcolor=theme.alt, bordercolor=theme.border, font=dict(color=theme.text, size=12.5)),
    )
    # Tick labels and axis titles are set one by one: a chart drawn with Streamlit's own theme would otherwise paint them in the
    # dark-mode text colour, which is nearly invisible on a white card.
    axis_text = dict(tickfont=dict(color=theme.muted, size=12), title_font=dict(color=theme.muted, size=12.5))
    fig.update_xaxes(gridcolor=theme.divider, zerolinecolor=theme.border, linecolor=theme.border, automargin=True, **axis_text)
    fig.update_yaxes(gridcolor=theme.divider, zerolinecolor=theme.border, linecolor=theme.border, automargin=True, **axis_text)
    try:
        _polish(fig, theme)
    except (ValueError, TypeError, AttributeError, KeyError):
        pass  # an older Plotly without one of these options: the chart simply keeps the base look
    return fig
