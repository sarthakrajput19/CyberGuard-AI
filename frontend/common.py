"""Shared Streamlit plumbing for every page: context, cached API calls, dataset and scan state.

Pages import from here and never from each other. Nothing in this module draws a whole page.
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from backend.config import FEATURE_COLUMNS, Settings
from backend.dataset import CHECK_LABELS, DatasetError, ValidationReport, load_labelled_csv

from . import ui
from .analysis import PAGE_SIZES, clock_format, history_entry, scan_chunk_size
from .api_client import ApiClient, ApiRequestError, ApiUnavailable
from .palette import normalize_mode

PLOT_LIMIT = 2_000  # max points drawn in one chart
SCAN_CHUNK = 500  # records per /predict/batch call
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MONITOR_INTERVALS = (2, 5, 10, 30, 60)
DEFAULT_MONITOR_INTERVAL = 5
HISTORY_LIMIT = 200
PAGE_KEY = "cyberguard_page"
SESSION_KEYS = (
    "scan",
    "evaluation",
    "snapshot",
    "previous_snapshot",
    "history_prev",
    "live_history",
    "last_refresh",
    "audit_log",
    "last_inference_ms",
    "monitoring",
)
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"

# ---------------------------------------------------------------------------
# Small rendering helpers
# ---------------------------------------------------------------------------


def render_html(markup: str) -> None:
    st.markdown(markup, unsafe_allow_html=True)


def page_header(title: str, subtitle: str = "") -> None:
    render_html(ui.page_header(title, subtitle))


def kpis(*items: ui.Kpi) -> None:
    render_html(ui.kpi_grid(items))


def callout(kind: str, text: str) -> None:
    render_html(ui.callout(kind, text))


def panel_title(text: str, hint: str = "") -> None:
    render_html(ui.panel_title(text, hint))


def panel(name: str):
    """A real Streamlit container styled as a panel, so widgets can live inside it.

    The border and padding come from the ``st-key-panel_*`` rule in ``theme.py``; Streamlit's own
    border is off so the two never draw a double outline.
    """
    return st.container(key=f"panel_{name}")


def show_chart(fig, key: str) -> None:
    # theme=None: Streamlit's own chart theme would repaint legends, tick labels and axis titles in the app's dark-mode text colour,
    # which is nearly invisible on a white card in light mode. ``style_plotly`` already sets every colour for the active mode.
    st.plotly_chart(fig, key=key, width="stretch", theme=None, config={"displayModeBar": False})


def csv_bytes(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False).encode("utf-8")


def now_text() -> str:
    return datetime.now().strftime(TIME_FORMAT)


def log_event(event: str, source: str, status: str) -> None:
    """Append to the session activity log (newest first, capped)."""
    log = st.session_state.setdefault("audit_log", [])
    log.insert(0, {"Timestamp": now_text(), "Event": event, "Source": source, "Status": status})
    del log[200:]


# ---------------------------------------------------------------------------
# API access (cached so an offline backend does not slow every rerun)
# ---------------------------------------------------------------------------


@st.cache_resource
def get_client(url: str) -> ApiClient:
    return ApiClient(url)


@st.cache_data(ttl=5, show_spinner=False)
def fetch_health(url: str) -> dict:
    try:
        result = get_client(url).health()
    except (ApiUnavailable, ApiRequestError) as exc:
        return {"online": False, "error": str(exc)}
    return {**result.data, "online": True, "latency_ms": result.latency_ms}


@st.cache_data(ttl=10, show_spinner=False)
def fetch_model_info(url: str) -> dict | None:
    try:
        return get_client(url).model_info().data
    except (ApiUnavailable, ApiRequestError):
        return None


@st.cache_data(ttl=20, show_spinner=False)
def _live_summary(url: str) -> dict:
    snapshot = get_client(url).snapshot(limit=1, resolve_processes=False).data
    return {
        "summary": snapshot["summary"],
        "collected_at": snapshot["collected_at"],
        "interface_totals": snapshot.get("interface_totals"),
        "tcp_state_counts": snapshot.get("tcp_state_counts", {}),
        "warnings": snapshot["warnings"],
    }


def fetch_live_summary(url: str, fresh: bool = False) -> dict:
    """Socket counts and interface totals for the Overview, cached for 20 s (``fresh`` skips the cache)."""
    if fresh:
        _live_summary.clear()
    try:
        return {"ok": True, **_live_summary(url)}
    except (ApiUnavailable, ApiRequestError) as exc:
        return {"ok": False, "error": str(exc)}


def record_sample(snapshot: dict) -> None:
    """Add one real reading (socket counts and interface totals) to the session history.

    Used by Live Network and by the Overview. A reading with the same timestamp as the last one is
    skipped, so a cached value is never counted twice.
    """
    previous = st.session_state.get("history_prev")
    if previous and previous["collected_at"] == snapshot["collected_at"]:
        return
    history = st.session_state.setdefault("live_history", [])
    history.append(history_entry(snapshot, previous))
    del history[:-HISTORY_LIMIT]
    st.session_state["history_prev"] = {"collected_at": snapshot["collected_at"], "interface_totals": snapshot.get("interface_totals")}


def go_to(page: str) -> None:
    """Button callback: switch the sidebar navigation to ``page``."""
    st.session_state[PAGE_KEY] = page


def clear_api_caches() -> None:
    fetch_health.clear()
    fetch_model_info.clear()
    _live_summary.clear()


# ---------------------------------------------------------------------------
# Monitoring interval (one value shared by Live Network and Settings)
# ---------------------------------------------------------------------------


def monitor_interval() -> int:
    value = st.session_state.get("monitor_interval", DEFAULT_MONITOR_INTERVAL)
    return value if value in MONITOR_INTERVALS else DEFAULT_MONITOR_INTERVAL


def interval_selector(key: str, label: str = "Refresh every (seconds)") -> int:
    """A selectbox bound to the shared interval.

    Widget keys are dropped when a page is not drawn, so the chosen value is copied to a
    plain session key that survives page changes.
    """
    chosen = st.selectbox(label, MONITOR_INTERVALS, index=MONITOR_INTERVALS.index(monitor_interval()), key=key)
    st.session_state["monitor_interval"] = chosen
    return chosen


# ---------------------------------------------------------------------------
# Display and monitoring preferences (plain session keys, so they survive page changes)
# ---------------------------------------------------------------------------

WEEK_START_OPTIONS = ("Monday", "Sunday")
ROWS_PER_PAGE_OPTIONS = PAGE_SIZES


def pref(name: str, default):
    return st.session_state.get(f"pref_{name}", default)


def set_pref(name: str, value) -> None:
    st.session_state[f"pref_{name}"] = value


def theme_mode() -> str:
    """``"dark"`` or ``"light"``: the choice made with the switch at the top of every page."""
    return normalize_mode(pref("theme", "dark"))


def set_theme(mode: str) -> None:
    set_pref("theme", normalize_mode(mode))


def hour12() -> bool:
    return not bool(pref("clock_24h", False))


def week_start() -> int:
    return 0 if pref("week_start", "Monday") == "Sunday" else 1


def rows_per_page() -> int:
    value = pref("rows", 25)
    return value if value in ROWS_PER_PAGE_OPTIONS else 25


def resolve_names() -> bool:
    return bool(pref("resolve_names", False))


def stamp_text(moment: datetime | None = None) -> str:
    """``27 Nov 2026, 09:05:03 PM`` (or 24 hour), following the display preference."""
    moment = moment or datetime.now()
    return moment.strftime("%d %b %Y, ") + time_text(moment)


def time_text(moment: datetime | None = None) -> str:
    """Clock time of day in the user's 12 or 24 hour preference."""
    return (moment or datetime.now()).strftime(clock_format(not hour12()))


# ---------------------------------------------------------------------------
# Dataset handling (server file or uploaded CSV, same validator for both)
# ---------------------------------------------------------------------------


@dataclass
class ActiveDataset:
    frame: pd.DataFrame
    labels: pd.Series | None
    report: ValidationReport
    label: str
    key: str  # identity used to match scan results to the dataset they came from
    is_server_dataset: bool


@st.cache_data(show_spinner=False)
def read_server_csv(path: str, mtime_ns: int) -> tuple[pd.DataFrame, pd.Series | None, ValidationReport]:
    return load_labelled_csv(Path(path))


@st.cache_data(show_spinner=False)
def read_uploaded_csv(content: bytes) -> tuple[pd.DataFrame, pd.Series | None, ValidationReport]:
    return load_labelled_csv(io.BytesIO(content))


def describe_problem(report: ValidationReport) -> str:
    if report.missing_columns:
        return (
            "Missing required column(s): " + ", ".join(report.missing_columns)
            + ". Expected: " + ", ".join(FEATURE_COLUMNS) + "."
        )
    return f"None of the {report.rows_in:,} row(s) passed validation."


def resolve_dataset(uploaded, settings: Settings) -> tuple[ActiveDataset | None, list[tuple[str, str]]]:
    """Pick the active dataset. Returns ``(dataset_or_None, [(level, message), ...])``."""
    notices: list[tuple[str, str]] = []
    if uploaded is not None:
        content = uploaded.getvalue()
        if len(content) > MAX_UPLOAD_BYTES:
            notices.append(("error", "Upload rejected: file is larger than 25 MB."))
        else:
            try:
                frame, labels, report = read_uploaded_csv(content)
            except DatasetError as exc:
                notices.append(("error", f"Upload rejected: {exc}"))
            else:
                if report.is_usable:
                    digest = hashlib.sha256(content).hexdigest()[:12]
                    from_web = getattr(uploaded, "origin", "file") == "web"
                    notices.append(("success", f"Using {'the downloaded dataset' if from_web else 'upload'}: {report.rows_valid:,} valid of {report.rows_in:,} rows."))
                    label = f"{'Website' if from_web else 'Upload'}: {uploaded.name}"
                    return ActiveDataset(frame, labels, report, label, f"upload:{digest}", False), notices
                notices.append(("error", "Upload rejected. " + describe_problem(report)))
        notices.append(("info", "Falling back to the server dataset."))

    path = settings.dataset_path
    try:
        mtime = path.stat().st_mtime_ns
        frame, labels, report = read_server_csv(str(path), mtime)
    except (DatasetError, OSError) as exc:
        notices.append(("error", f"Server dataset unavailable: {exc}"))
        return None, notices
    if not report.is_usable:
        notices.append(("error", "Server dataset unusable. " + describe_problem(report)))
        return None, notices
    return ActiveDataset(frame, labels, report, f"Server: {path.name}", f"server:{mtime}", True), notices


class StoredUpload:
    """An uploaded CSV kept in the session, so every page (and every rerun) sees the same file."""

    def __init__(self, name: str, content: bytes, origin: str = "file", source: str = "") -> None:
        self.name = name
        self._content = content
        self.origin = origin  # "file" (uploaded by hand) or "web" (downloaded from a web address)
        self.source = source  # the web address, for origin "web"

    def getvalue(self) -> bytes:
        return self._content


def stored_upload() -> StoredUpload | None:
    entry = st.session_state.get("upload")
    return StoredUpload(entry["name"], entry["content"], entry.get("origin", "file"), entry.get("source", "")) if entry else None


def store_upload(name: str, content: bytes, origin: str = "file", source: str = "") -> None:
    st.session_state["upload"] = {"name": name, "content": content, "origin": origin, "source": source}


def remove_upload() -> None:
    st.session_state.pop("upload", None)
    st.session_state["upload_nonce"] = st.session_state.get("upload_nonce", 0) + 1


def active_dataset(settings: Settings) -> tuple[ActiveDataset | None, list[tuple[str, str]]]:
    """The dataset every page works on: the session upload if there is a usable one, else the server file."""
    return resolve_dataset(stored_upload(), settings)


def render_validation_report(report: ValidationReport) -> None:
    """Row counts, the data-quality checks, rejected-row reasons and warnings."""
    kpis(
        ui.Kpi("Rows read", f"{report.rows_in:,}"),
        ui.Kpi("Valid rows", f"{report.rows_valid:,}", tone="good" if report.rows_valid else "bad"),
        ui.Kpi("Rejected rows", f"{report.rows_rejected:,}", tone="warn" if report.rows_rejected else "neutral"),
    )
    if report.checks:
        st.dataframe(
            pd.DataFrame({"Check": [CHECK_LABELS.get(k, k) for k in report.checks], "Count": list(report.checks.values())}),
            width="stretch",
            hide_index=True,
        )
    if report.rejected:
        st.dataframe(
            pd.DataFrame({"Rejection reason": list(report.rejected), "Rows": list(report.rejected.values())}),
            width="stretch",
            hide_index=True,
        )
    if report.label_column:
        callout(
            "info",
            f"Label column '{report.label_column}' found. It is used only to evaluate the model, never to train it.",
        )
    for warning in report.warnings:
        callout("warn", warning)
    if not report.rejected and not report.warnings:
        callout("good", "Every row passed validation.")


# ---------------------------------------------------------------------------
# Page context, scan and evaluation state
# ---------------------------------------------------------------------------


@dataclass
class Context:
    client: ApiClient
    settings: Settings
    health: dict
    model: dict | None
    data: ActiveDataset
    notices: list[tuple[str, str]] = field(default_factory=list)  # what happened when the dataset was chosen

    @property
    def online(self) -> bool:
        return bool(self.health.get("online"))

    @property
    def model_ready(self) -> bool:
        return self.online and bool(self.health.get("model_ready"))


def get_scan_record(ctx: Context) -> dict | None:
    """The latest scan entry, but only if it belongs to the active dataset."""
    scan = st.session_state.get("scan")
    if scan and scan["dataset_key"] == ctx.data.key and not scan["frame"].empty:
        return scan
    return None


def get_scan(ctx: Context) -> pd.DataFrame | None:
    record = get_scan_record(ctx)
    return record["frame"] if record else None


def get_evaluation(ctx: Context) -> dict | None:
    """The latest evaluation, but only if it belongs to the active dataset."""
    entry = st.session_state.get("evaluation")
    if entry and entry["dataset_key"] == ctx.data.key:
        return entry
    return None


def flatten_result(item: dict) -> dict:
    detection, rule = item["detection"], item["rule_based"]
    return {
        **item["record"],
        "prediction": detection["prediction"],
        "is_anomaly": detection["is_anomaly"],
        "anomaly_score": detection["anomaly_score"],
        "rule_severity": rule["level"],
        "rule_reason": rule["reason"],
    }


def run_scan(ctx: Context) -> None:
    """Score the active dataset in chunks through /predict/batch and keep the result."""
    frame = ctx.data.frame
    rows: list[dict] = []
    size = scan_chunk_size(ctx.health.get("max_batch_size"), SCAN_CHUNK)  # never above the server's own limit
    progress = st.progress(0.0, text="Scoring records with the model...")
    try:
        for start in range(0, len(frame), size):
            chunk = frame.iloc[start : start + size]
            records = [{c: int(row[c]) for c in FEATURE_COLUMNS} for row in chunk.to_dict("records")]
            result = ctx.client.predict_batch(records)
            st.session_state["last_inference_ms"] = result.latency_ms
            rows.extend(flatten_result(item) for item in result.data["results"])
            progress.progress(min((start + size) / len(frame), 1.0), text=f"Scored {len(rows):,} of {len(frame):,}")
    finally:
        progress.empty()
    st.session_state["scan"] = {
        "frame": pd.DataFrame(rows),
        "dataset_key": ctx.data.key,
        "dataset_label": ctx.data.label,
        "scanned_at": now_text(),
    }


def run_evaluation(ctx: Context) -> None:
    """Ask the API to evaluate the model on the active dataset and keep the answer."""
    if ctx.data.is_server_dataset:
        result = ctx.client.evaluate()
    else:
        records = [{c: int(v) for c, v in row.items()} for row in ctx.data.frame.to_dict("records")]
        labels = None
        if ctx.data.labels is not None:
            labels = [None if pd.isna(v) else int(v) for v in ctx.data.labels]
        result = ctx.client.evaluate(records, labels)
    st.session_state["evaluation"] = {
        "data": result.data,
        "dataset_key": ctx.data.key,
        "evaluated_at": now_text(),
    }


def clear_session_data() -> None:
    """Button callback: forget scan, evaluation, snapshots and the activity log."""
    for key in SESSION_KEYS:
        st.session_state.pop(key, None)
    clear_api_caches()
    log_event("Session data cleared", "Settings", "Success")
