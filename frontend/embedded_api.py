"""Run the FastAPI backend inside the dashboard process when no API is reachable.

Locally you can still start the API yourself (``uvicorn backend.main:app``). On a
single-process host such as Streamlit Community Cloud there is no second process, so
the dashboard starts the same FastAPI app with uvicorn in a daemon thread and keeps
talking to it over real HTTP on localhost.

Control it with ``CYBERGUARD_EMBED_API``:

* ``auto`` (default): start it only if ``CYBERGUARD_API_URL`` points at this machine
  and nothing answers there yet.
* ``1`` / ``true``: always try to start it (still skipped if the port already answers).
* ``0`` / ``false``: never start it.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from urllib.parse import urlparse

import requests
import streamlit as st

logger = logging.getLogger(__name__)

_LOCAL_HOSTS = {"127.0.0.1", "localhost", "0.0.0.0", "::1"}


def _answers(url: str, timeout: float = 1.0) -> bool:
    try:
        return requests.get(f"{url}/health", timeout=timeout).ok
    except requests.exceptions.RequestException:
        return False


def _mode() -> str:
    value = os.environ.get("CYBERGUARD_EMBED_API", "auto").strip().lower()
    if value in {"0", "false", "no", "off"}:
        return "off"
    if value in {"1", "true", "yes", "on"}:
        return "on"
    return "auto"


@st.cache_resource(show_spinner="Starting the CyberGuard API...")
def ensure_api(url: str, wait_seconds: float = 90.0) -> bool:
    """Start the backend in-process if needed. Returns True when the API answers.

    Cached per process, so the server thread is started at most once.
    """
    mode = _mode()
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if mode == "off" or (mode == "auto" and host not in _LOCAL_HOSTS):
        return _answers(url)
    if _answers(url):
        return True

    import uvicorn  # imported lazily: only needed when embedding

    from backend.main import app

    port = parsed.port or 8000
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="cyberguard-api", daemon=True)
    thread.start()
    logger.info("Embedded CyberGuard API starting on 127.0.0.1:%d", port)

    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        if _answers(url):
            return True
        if not thread.is_alive():
            logger.error("Embedded CyberGuard API thread stopped during startup")
            return False
        time.sleep(0.5)
    return _answers(url)
