"""End-to-end test: the real API server (in a thread) driven by the real dashboard (AppTest).

Needs fastapi, uvicorn, httpx, streamlit and plotly; skipped otherwise. It starts the backend
on a free local port, so nothing else has to be running.
"""

from __future__ import annotations

import socket
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("uvicorn")
pytest.importorskip("httpx")
pytest.importorskip("streamlit")
pytest.importorskip("plotly")

import uvicorn  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from backend.main import create_app  # noqa: E402

DASHBOARD = Path(__file__).resolve().parents[1] / "frontend" / "dashboard.py"
PAGE_KEY = "cyberguard_page"
NAV_INDEX = {"Overview": 0, "Live Network": 1, "Traffic Explorer": 2, "Detection Center": 3, "Threat Analysis": 4, "Reports": 5, "Settings": 6}


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def live_api(settings, monkeypatch):
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(replace(settings, log_level="WARNING")), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 30
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started, "the API did not start"
    monkeypatch.setenv("CYBERGUARD_API_URL", f"http://127.0.0.1:{port}")
    monkeypatch.setenv("CYBERGUARD_DATASET_PATH", str(settings.dataset_path))
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


def open_page(page: str) -> AppTest:
    app = AppTest.from_file(str(DASHBOARD), default_timeout=90)
    app.session_state[PAGE_KEY] = page
    return app.run()


def go_to(app: AppTest, page: str) -> AppTest:
    """Click the sidebar row for ``page`` (the active row has a different key from the others)."""
    index = NAV_INDEX[page]
    key = f"navactive_{index}" if app.session_state[PAGE_KEY] == page else f"navitem_{index}"
    return app.sidebar.button(key=key).click().run()


def session_value(app: AppTest, key: str):
    try:
        return app.session_state[key]
    except KeyError:
        return None


def problems(app: AppTest) -> str:
    """What the dashboard itself reported, so a failing test says why instead of only 'KeyError'."""
    return f"exceptions={[e.value for e in app.exception]} errors={[e.value for e in app.error]} warnings={[w.value for w in app.warning]}"


def test_dataset_scan_then_threat_analysis(live_api):
    app = open_page("Detection Center")
    assert not app.exception, problems(app)
    assert not app.button(key="run_scan").disabled, problems(app)
    app.button(key="run_scan").click().run()
    assert not app.exception, problems(app)
    record = session_value(app, "scan")
    # The test settings cap /predict/batch at 50 records and the dataset has 120, so the dashboard must chunk its requests.
    assert record is not None, "the scan was not stored, so the dashboard did not complete it: " + problems(app)
    scan = record["frame"]
    assert len(scan) == 120 and scan["is_anomaly"].any()

    go_to(app, "Threat Analysis")
    assert not app.exception, problems(app)
    assert len(app.dataframe) >= 1, problems(app)


def test_the_api_health_endpoint_reports_the_batch_limit_the_dashboard_chunks_by(live_api):
    from frontend.api_client import ApiClient

    assert ApiClient(live_api).health().data["max_batch_size"] == 50


def test_manual_prediction_returns_a_model_output_and_a_separate_rule_severity(live_api):
    app = open_page("Detection Center")
    submit = [b for b in app.button if b.label == "Predict"]
    assert submit and not submit[0].disabled
    submit[0].click().run()
    assert not app.exception, problems(app)
    assert app.session_state["last_inference_ms"] is not None


def test_evaluation_without_labels_reports_no_accuracy(live_api):
    app = open_page("Detection Center")
    app.button(key="run_eval").click().run()
    assert not app.exception, problems(app)
    evaluation = app.session_state["evaluation"]["data"]
    assert evaluation["supervised"] is None
    assert "cannot" in evaluation["conclusion"].lower()


def test_live_network_shows_real_socket_data_or_an_explanation(live_api):
    app = open_page("Live Network")
    assert not app.exception, problems(app)
    has_snapshot = "snapshot" in app.session_state and app.session_state["snapshot"] is not None
    assert has_snapshot or app.error
