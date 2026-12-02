"""Dashboard smoke tests using Streamlit's built-in AppTest.

The API is deliberately NOT running (port 9 is closed), so every page must render in
its offline state without raising. Skipped automatically if streamlit or plotly is missing.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")
pytest.importorskip("plotly")

from streamlit.testing.v1 import AppTest  # noqa: E402

DASHBOARD = Path(__file__).resolve().parents[1] / "frontend" / "dashboard.py"
PAGE_KEY = "cyberguard_page"
PAGES = ["Overview", "Live Network", "Traffic Explorer", "Detection Center", "Threat Analysis", "Reports", "Settings"]


@pytest.fixture(autouse=True)
def offline_environment(monkeypatch, dataset_file):
    monkeypatch.setenv("CYBERGUARD_DATASET_PATH", str(dataset_file))
    monkeypatch.setenv("CYBERGUARD_API_URL", "http://127.0.0.1:9")


def open_page(page: str) -> AppTest:
    app = AppTest.from_file(str(DASHBOARD), default_timeout=60)
    app.session_state[PAGE_KEY] = page
    return app.run()


def test_dashboard_starts_on_the_overview_page():
    app = AppTest.from_file(str(DASHBOARD), default_timeout=60).run()
    assert not app.exception, [e.value for e in app.exception]
    assert app.session_state[PAGE_KEY] == "Overview"
    assert [b.key for b in app.sidebar.button][0] == "navactive_0"  # the active row carries the highlight key


def test_navigation_has_exactly_the_seven_requested_pages_in_order():
    app = AppTest.from_file(str(DASHBOARD), default_timeout=60).run()
    assert [b.label for b in app.sidebar.button] == PAGES


@pytest.mark.parametrize("index,page", list(enumerate(PAGES)))
def test_clicking_a_navigation_row_opens_that_page(index, page):
    app = AppTest.from_file(str(DASHBOARD), default_timeout=60).run()
    key = "navactive_0" if index == 0 else f"navitem_{index}"
    app.sidebar.button(key=key).click().run()
    assert not app.exception, [e.value for e in app.exception]
    assert app.session_state[PAGE_KEY] == page
    assert app.sidebar.button(key=f"navactive_{index}")  # and that row is now the highlighted one


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders_without_exceptions(page):
    app = open_page(page)
    assert not app.exception, [e.value for e in app.exception]


def test_an_unknown_page_name_falls_back_to_the_overview():
    app = open_page("Dashboard")  # the v3.0 name, no longer a page
    assert not app.exception, [e.value for e in app.exception]
    assert app.session_state[PAGE_KEY] == "Overview"


def test_detection_center_has_scan_manual_and_evaluation_tabs():
    app = open_page("Detection Center")
    assert [tab.label for tab in app.tabs] == ["Dataset Scan", "Manual Prediction", "Model Evaluation"]


def test_traffic_explorer_has_explore_and_data_model_information_tabs():
    app = open_page("Traffic Explorer")
    assert [tab.label for tab in app.tabs] == ["Explore Traffic", "Data & Model Information"]


def test_the_csv_upload_is_not_in_the_sidebar_any_more():
    app = open_page("Overview")
    assert not list(app.sidebar.get("file_uploader"))


def test_prediction_and_scan_are_disabled_while_the_backend_is_offline():
    app = open_page("Detection Center")
    assert app.button(key="run_scan").disabled
    assert app.button(key="run_eval").disabled


def test_a_missing_dataset_is_reported_instead_of_crashing(monkeypatch, tmp_path):
    monkeypatch.setenv("CYBERGUARD_DATASET_PATH", str(tmp_path / "missing.csv"))
    app = open_page("Overview")
    assert not app.exception, [e.value for e in app.exception]
    assert any("No usable dataset" in str(e.value) for e in app.error), "an explanatory error is expected"
    assert list(app.get("file_uploader")), "an upload must still be possible when the server file is missing"


def test_an_invalid_environment_value_is_reported_instead_of_crashing(monkeypatch):
    monkeypatch.setenv("CYBERGUARD_CONTAMINATION", "9")
    app = open_page("Overview")
    assert not app.exception, [e.value for e in app.exception]
    assert any("CYBERGUARD_CONTAMINATION" in str(e.value) for e in app.error)


def theme_buttons(app: AppTest) -> list[str]:
    return [b.key for b in app.main.button if str(b.key).startswith("theme")]


def stylesheet(app: AppTest) -> str:
    return " ".join(m.value for m in app.markdown if "<style>" in m.value)


def test_the_dark_and_light_switch_is_at_the_top_of_the_page():
    from frontend import palette

    app = AppTest.from_file(str(DASHBOARD), default_timeout=60).run()
    assert not app.exception, [e.value for e in app.exception]
    assert theme_buttons(app) == ["themeactive_dark", "themebtn_light"]  # both modes, the current one highlighted
    assert palette.DARK.bg in stylesheet(app) and palette.LIGHT.bg not in stylesheet(app)
    app.main.button(key="themebtn_light").click().run()
    assert not app.exception, [e.value for e in app.exception]
    assert app.session_state["pref_theme"] == "light"
    assert theme_buttons(app) == ["themebtn_dark", "themeactive_light"]
    assert palette.LIGHT.bg in stylesheet(app)
    app.main.button(key="themebtn_dark").click().run()
    assert app.session_state["pref_theme"] == "dark" and theme_buttons(app) == ["themeactive_dark", "themebtn_light"]


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders_in_light_mode(page):
    app = AppTest.from_file(str(DASHBOARD), default_timeout=60)
    app.session_state[PAGE_KEY] = page
    app.session_state["pref_theme"] = "light"
    app.run()
    assert not app.exception, [e.value for e in app.exception]


def test_the_chosen_mode_survives_changing_page():
    app = AppTest.from_file(str(DASHBOARD), default_timeout=60).run()
    app.main.button(key="themebtn_light").click().run()
    app.sidebar.button(key="navitem_2").click().run()
    assert app.session_state[PAGE_KEY] == "Traffic Explorer" and app.session_state["pref_theme"] == "light"
    assert theme_buttons(app) == ["themebtn_dark", "themeactive_light"]


# ---- dataset from a website ----------------------------------------------------------------------


@pytest.fixture()
def web_server():
    import http.server
    import threading

    rows = "\n".join(f"{80 if i % 3 else 22},{10 + i},{500 + i},{900 + i},{0 if i % 7 else 30},{'normal' if i % 3 else 'attack'}" for i in range(60))
    body = ("port,connections,bytes_sent,bytes_received,failed_connections,label\n" + rows + "\n").encode()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if self.path == "/data.csv" else 404)
            self.send_header("Content-Type", "text/csv")
            self.send_header("Content-Length", str(len(body) if self.path == "/data.csv" else 0))
            self.end_headers()
            if self.path == "/data.csv":
                self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_traffic_explorer_can_load_a_dataset_from_a_website(monkeypatch, web_server):
    monkeypatch.setenv("CYBERGUARD_ALLOW_PRIVATE_URLS", "1")
    app = open_page("Traffic Explorer")
    assert app.button(key="web_fetch_btn").disabled, "nothing to download until an address is typed"
    app.text_input(key="web_url").input(web_server + "/data.csv").run()
    app.button(key="web_fetch_btn").click().run()
    assert not app.exception, [e.value for e in app.exception]
    assert app.button(key="web_use"), "the mapping form appears after a successful download"
    app.button(key="web_use").click().run()
    assert not app.exception, [e.value for e in app.exception]
    assert app.session_state["upload"]["origin"] == "web"


def test_a_private_address_is_refused_unless_it_is_allowed(monkeypatch, web_server):
    monkeypatch.delenv("CYBERGUARD_ALLOW_PRIVATE_URLS", raising=False)
    app = open_page("Traffic Explorer")
    app.text_input(key="web_url").input(web_server + "/data.csv").run()
    app.button(key="web_fetch_btn").click().run()
    assert "blocked" in str(app.session_state["web_fetch"]["error"])
    assert "upload" not in app.session_state
