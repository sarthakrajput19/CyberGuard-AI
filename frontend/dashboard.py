"""CyberGuard AI: SOC dashboard (Streamlit entry point).

Start the API first (or let the dashboard start it in-process, see
``frontend/embedded_api.py``), then from the project root run::

    streamlit run frontend/dashboard.py

This file only wires things together: page setup, the sidebar, dataset selection and
routing. Each page lives in ``frontend/views/``. The dashboard talks to the API over HTTP
(``frontend/api_client.py``) and shares two things with the backend by importing them:
the feature list (``backend.config``) and the CSV validator (``backend.dataset``).
"""

from __future__ import annotations

import sys
from html import escape
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st  # noqa: E402

from backend import __version__  # noqa: E402
from backend.config import Settings  # noqa: E402
from frontend import ui  # noqa: E402
from frontend.icons import svg  # noqa: E402
from frontend.embedded_api import ensure_api  # noqa: E402
from frontend.common import (  # noqa: E402
    PAGE_KEY,
    Context,
    active_dataset,
    fetch_health,
    fetch_model_info,
    get_client,
    go_to,
    render_html,
    set_theme,
    theme_mode,
)
from frontend.palette import set_mode  # noqa: E402
from frontend.theme import inject_css  # noqa: E402
from frontend.views import detection, live, overview, reports, settings_view, threats, traffic  # noqa: E402

st.set_page_config(
    page_title="CyberGuard AI",
    page_icon=":material/shield:",
    layout="wide",
    initial_sidebar_state="expanded",
)

DEFAULT_PAGE = "Overview"

#: Navigation order and names are fixed by the product spec.
PAGE_RENDERERS = {
    "Overview": overview.render,
    "Live Network": live.render,
    "Traffic Explorer": traffic.render,
    "Detection Center": detection.render,
    "Threat Analysis": threats.render,
    "Reports": reports.render,
    "Settings": settings_view.render,
}

NAV_ICONS = {
    "Overview": ":material/dashboard:",
    "Live Network": ":material/lan:",
    "Traffic Explorer": ":material/table_chart:",
    "Detection Center": ":material/shield:",
    "Threat Analysis": ":material/warning:",
    "Reports": ":material/description:",
    "Settings": ":material/settings:",
}

BRAND = (
    "<div class='brand'><div class='brand-mark'>"
    + svg("shield", 20)
    + "</div><div><div class='brand-name'>CyberGuard AI</div>"
    "<div class='brand-sub'>Network security operations</div></div></div>"
)


def load_settings() -> Settings | None:
    try:
        return Settings.from_env()
    except ValueError as exc:
        st.error(f"Invalid CYBERGUARD_* environment variable: {exc}")
        return None


def current_page() -> str:
    page = st.session_state.get(PAGE_KEY, DEFAULT_PAGE)
    if page not in PAGE_RENDERERS:
        page = DEFAULT_PAGE
    st.session_state[PAGE_KEY] = page
    return page


def navigation(page: str) -> None:
    """Seven full-width rows. The active row uses a different key so the stylesheet can highlight it."""
    for index, name in enumerate(PAGE_RENDERERS):
        prefix = "navactive" if name == page else "navitem"
        st.button(name, key=f"{prefix}_{index}", icon=NAV_ICONS[name], on_click=go_to, args=(name,), width="stretch")


def top_bar(page: str) -> None:
    """The strip at the top of every page: where you are, and the Dark / Light switch."""
    mode = theme_mode()
    crumb, dark, light = st.columns([7, 1.3, 1.3], gap="small")
    crumb.markdown(f"<div class='crumb'><i></i>CyberGuard AI<span>/</span><b>{escape(page)}</b></div>", unsafe_allow_html=True)
    for column, name, icon in ((dark, "dark", ":material/dark_mode:"), (light, "light", ":material/light_mode:")):
        prefix = "themeactive" if mode == name else "themebtn"
        column.button(name.title(), key=f"{prefix}_{name}", icon=icon, on_click=set_theme, args=(name,), width="stretch", help=f"Switch to {name} mode")


def sidebar_card(health: dict, model: dict | None, dataset_label: str) -> str:
    if health.get("online"):
        api = ui.pill("API", "Online", "good")
    else:
        api = ui.pill("API", "Offline", "bad")
    ready = bool(health.get("online") and health.get("model_ready"))
    model_pill = ui.pill("Model", "Ready" if ready else "Not ready", "good" if ready else "warn")
    return (
        f"<div class='side-card'>{api}{model_pill}"
        f"<div class='side-meta'><b>Data</b> {escape(dataset_label)}</div>"
        f"<div class='side-meta'><b>Version</b> {__version__}</div></div>"
    )


def main() -> None:
    settings = load_settings()
    if settings is None:
        st.stop()
        return

    mode = set_mode(theme_mode())
    inject_css(mode)
    ensure_api(settings.api_url)
    health = fetch_health(settings.api_url)
    model = fetch_model_info(settings.api_url) if health.get("online") else None
    dataset, notices = active_dataset(settings)
    page = current_page()

    with st.sidebar:
        render_html(BRAND)
        render_html("<div class='nav-caption'>Navigation</div>")
        navigation(page)
        render_html(sidebar_card(health, model, dataset.label if dataset else "No dataset"))

    top_bar(page)
    if dataset is None:
        traffic.render_no_dataset(settings, notices)
        st.stop()
        return

    ctx = Context(client=get_client(settings.api_url), settings=settings, health=health, model=model, data=dataset, notices=notices)
    PAGE_RENDERERS[page](ctx)


main()
