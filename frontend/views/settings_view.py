"""Settings: application, backend, model, dataset, monitoring and display preferences.

Only options that work are shown. Display and monitoring choices are kept in the session and used by the
Overview clock, the Live Network page and every table."""

from __future__ import annotations

import platform

import pandas as pd
import streamlit as st

from backend import __version__ as BACKEND_VERSION
from backend.config import FEATURE_COLUMNS
from backend.features import PREPROCESSING_MODES

from .. import ui
from ..analysis import format_utc
from ..api_client import ApiRequestError, ApiUnavailable
from ..common import (
    ROWS_PER_PAGE_OPTIONS,
    WEEK_START_OPTIONS,
    Context,
    callout,
    clear_api_caches,
    clear_session_data,
    fetch_health,
    interval_selector,
    log_event,
    page_header,
    panel,
    panel_title,
    pref,
    remove_upload,
    render_html,
    rows_per_page,
    set_pref,
    stored_upload,
)


def _backend_panel(ctx: Context) -> None:
    with panel("settings_backend"):
        panel_title("Backend")
        if ctx.online:
            status = (f"Online, {ctx.health['latency_ms']:.0f} ms", "good")
        else:
            status = ("Offline", "bad")
        render_html(
            ui.status_rows(
                [
                    ("Backend URL", ctx.settings.api_url, "neutral"),
                    ("API connection", *status),
                    ("Model", "Ready" if ctx.model_ready else "Not ready", "good" if ctx.model_ready else "warn"),
                ]
            )
        )
        if not ctx.online:
            st.error(ctx.health.get("error", "The API is not reachable."))
        elif not ctx.model_ready:
            callout("warn", str(ctx.health.get("detail") or "The API is up but the model is not ready."))
        if st.button("Test connection", key="ping", width="stretch"):
            fetch_health.clear()
            health = fetch_health(ctx.settings.api_url)
            if health["online"]:
                st.success(f"API reachable. Round trip {health['latency_ms']:.0f} ms. Model ready: {health['model_ready']}.")
                log_event("Connection test", "Settings", "Connected")
            else:
                st.error(health["error"])
                log_event("Connection test", "Settings", "Unreachable")


def _model_panel(ctx: Context) -> None:
    info = ctx.model or {}
    with panel("settings_model"):
        panel_title("Model")
        if not info.get("ready"):
            st.info("No trained model is reported by the API.")
            return
        st.dataframe(
            pd.DataFrame(
                {
                    "Property": ["Algorithm", "Trained at", "Training rows", "Rows rejected", "Contamination", "Trees",
                                 "Preprocessing", "Random seed", "scikit-learn", "Training file SHA-256"],
                    "Value": ["Isolation Forest", format_utc(str(info["trained_at"])), f"{info['training_rows']:,}", f"{info['rows_rejected']:,}",
                              info["contamination"], info["n_estimators"], info.get("preprocessing") or "none",
                              info["random_state"], info["sklearn_version"], str(info["dataset_sha256"])[:16] + "..."],
                }
            ).astype(str),
            width="stretch",
            hide_index=True,
        )


def _dataset_panel(ctx: Context) -> None:
    path = ctx.settings.dataset_path
    report = ctx.data.report
    with panel("settings_dataset"):
        panel_title("Dataset")
        render_html(
            ui.status_rows(
                [
                    ("Server dataset path", str(path), "neutral"),
                    ("File status", "Found" if path.is_file() else "Not found", "good" if path.is_file() else "bad"),
                    ("Active dataset", ctx.data.label, "neutral"),
                    ("Valid rows", f"{report.rows_valid:,} of {report.rows_in:,}", "good" if not report.rows_rejected else "warn"),
                ]
            )
        )
        if stored_upload() is not None:
            st.button("Switch back to the server dataset", key="settings_use_server", on_click=remove_upload, width="stretch")
        else:
            st.caption("To explore or scan your own CSV, use Data & Model Information in Traffic Explorer.")


def _monitoring_panel() -> None:
    with panel("settings_monitoring"):
        panel_title("Monitoring")
        interval = interval_selector("settings_interval", "Refresh interval (seconds)")
        st.caption(f"Used by Live Network monitoring and by Auto refresh on the Overview. Currently every {interval} s.")
        names = st.toggle("Look up process names for sockets", value=bool(pref("resolve_names", False)), key="settings_names",
                          help="Shows which program owns each socket. Windows may deny access to some processes.")
        set_pref("resolve_names", names)


def _display_panel() -> None:
    with panel("settings_display"):
        panel_title("Display preferences")
        clock = st.radio("Clock format", ("12-hour (AM/PM)", "24-hour"), index=1 if pref("clock_24h", False) else 0, horizontal=True, key="settings_clock")
        set_pref("clock_24h", clock == "24-hour")
        start = st.radio("Calendar week starts on", WEEK_START_OPTIONS, index=WEEK_START_OPTIONS.index(pref("week_start", "Monday")), horizontal=True, key="settings_week")
        set_pref("week_start", start)
        rows = st.selectbox("Rows per page in tables", ROWS_PER_PAGE_OPTIONS, index=ROWS_PER_PAGE_OPTIONS.index(rows_per_page()), key="settings_rows")
        set_pref("rows", rows)
        st.caption("These apply to the Overview clock and calendar, time stamps on Live Network, and every table's page size.")


def _application_panel() -> None:
    with panel("settings_app"):
        panel_title("Application")
        render_html(
            ui.status_rows(
                [
                    ("CyberGuard AI", BACKEND_VERSION, "neutral"),
                    ("Python", platform.python_version(), "neutral"),
                    ("Streamlit", str(getattr(st, "__version__", "unknown")), "neutral"),
                    ("Model features", ", ".join(FEATURE_COLUMNS), "neutral"),
                ]
            )
        )


def _retrain(ctx: Context) -> None:
    info = ctx.model or {}
    default_c = min(max(float(info.get("contamination") or ctx.settings.contamination), 0.01), 0.5)
    default_n = min(max(int(info.get("n_estimators") or ctx.settings.n_estimators), 10), 1000)
    current_mode = str(info.get("preprocessing") or ctx.settings.preprocessing)
    with st.expander("Retrain the model (advanced)"):
        st.caption("Retraining uses the dataset configured on the server, not an uploaded file. Scan results are cleared afterwards.")
        contamination = st.slider("Contamination", 0.01, 0.50, default_c, 0.01, key="train_c",
                                  help="Expected share of anomalies. It sets the score threshold, it does not measure accuracy.")
        n_estimators = st.slider("Trees", 10, 1000, default_n, 10, key="train_n")
        mode = st.selectbox("Preprocessing", PREPROCESSING_MODES, index=PREPROCESSING_MODES.index(current_mode) if current_mode in PREPROCESSING_MODES else 0,
                            key="train_pre", help="none keeps the raw values. log1p compresses large counts and bytes.")
        if st.button("Retrain on the server dataset", key="retrain", width="stretch", disabled=not ctx.online):
            try:
                with st.spinner("Training Isolation Forest..."):
                    result = ctx.client.train(contamination=contamination, n_estimators=n_estimators, preprocessing=mode)
            except (ApiUnavailable, ApiRequestError) as exc:
                st.error(f"Training failed: {exc}")
                log_event("Retrain model", "Settings", "Failed")
            else:
                clear_api_caches()
                st.session_state.pop("scan", None)
                st.session_state.pop("evaluation", None)
                trained = result.data
                st.success(
                    f"Model retrained on {trained['training_rows']:,} rows (contamination {trained['contamination']}, "
                    f"{trained['n_estimators']} trees). Earlier scan results were cleared."
                )
                log_event("Retrain model", "Settings", "Completed")


def _session() -> None:
    with st.expander("Session activity"):
        audit = st.session_state.get("audit_log", [])
        if audit:
            st.dataframe(pd.DataFrame(audit), width="stretch", hide_index=True)
        else:
            st.caption("No activity yet in this session.")
        st.button("Clear session data", key="clear_session", on_click=clear_session_data, width="stretch")
        st.caption("Clears the scan, evaluation, snapshots and this log. Files and the trained model are not touched.")


def render(ctx: Context) -> None:
    page_header("Settings", "Application, backend, model, dataset, monitoring and display. Only options that work are shown.")
    left, right = st.columns(2, gap="medium")
    with left:
        _application_panel()
        _backend_panel(ctx)
        _monitoring_panel()
    with right:
        _model_panel(ctx)
        _dataset_panel(ctx)
        _display_panel()
    _retrain(ctx)
    _session()
