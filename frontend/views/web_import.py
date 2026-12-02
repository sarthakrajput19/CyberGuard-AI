"""Load a dataset from a website: paste an address, check the columns, use it.

The download and column rules live in ``frontend/webdata.py`` (plain Python, unit tested). This file only
draws the controls. The session keeps the downloaded bytes, the column names and a small preview; the full
table is parsed once, when "Use this dataset" is pressed, and only for the columns that were chosen.
"""

from __future__ import annotations

import streamlit as st

from backend.config import FEATURE_COLUMNS

from .. import webdata
from ..common import callout, log_event, store_upload, stored_upload
from ..webdata import FetchError

STATE = "web_fetch"
FIELD_LABELS = {
    "port": "Port",
    "connections": "Connections",
    "bytes_sent": "Bytes sent",
    "bytes_received": "Bytes received",
    "failed_connections": "Failed connections",
    "label": "Label (optional)",
}


def _download(address: str) -> None:
    """Fetch and read the file. The outcome, good or bad, is kept so it survives the next rerun."""
    try:
        with st.spinner("Downloading and reading the file..."):
            file = webdata.fetch(address)
            preview, _cut = webdata.read_table(file.content, max_rows=2000)
            suggestion = webdata.suggest_mapping(list(preview.columns))
    except FetchError as exc:
        st.session_state[STATE] = {"error": str(exc)}
        return
    nonce = int(st.session_state.get("web_nonce", 0)) + 1
    st.session_state["web_nonce"] = nonce
    st.session_state[STATE] = {
        "nonce": nonce,
        "url": file.url,
        "final_url": file.final_url,
        "name": file.name,
        "content": file.content,
        "columns": list(preview.columns),
        "preview": preview.head(5),
        "suggestion": suggestion,
        "size": len(file.content),
    }


def _use(state: dict, chosen: dict[str, str], round_decimals: bool, normal_text: str) -> None:
    mapping = {field: (None if value == webdata.NO_COLUMN else value) for field, value in chosen.items()}
    problem = webdata.mapping_problem(mapping, state["columns"])
    if problem:
        st.error(problem)
        return
    normal = [part for part in str(normal_text).replace(";", ",").split(",") if part.strip()]
    try:
        frame, cut = webdata.read_table(state["content"], columns=[str(v) for v in mapping.values() if v])
        out, notes = webdata.apply_mapping(frame, mapping, round_decimals=round_decimals, normal_values=normal or ("normal", "benign", "0"))
    except (FetchError, ValueError) as exc:
        st.error(str(exc))
        return
    if cut:
        notes.append(f"The file has more than {webdata.MAX_ROWS:,} rows, so only the first {webdata.MAX_ROWS:,} were used.")
    store_upload(state["name"], webdata.to_csv_bytes(out), origin="web", source=state["final_url"])
    st.session_state["web_done"] = {"url": state["final_url"], "notes": notes}
    st.session_state.pop(STATE, None)
    log_event(f"Dataset downloaded ({state['name']})", "Traffic Explorer", "Completed")
    st.rerun()


def _mapping_form(state: dict) -> None:
    nonce = state["nonce"]
    options = [webdata.NO_COLUMN, *state["columns"]]
    suggestion = state["suggestion"]
    matched = all(suggestion.get(f) for f in FEATURE_COLUMNS)
    if matched:
        callout("good", "All five features were found by name. Check the choices below, then press the button.")
    else:
        callout("warn", "Some features could not be matched by name. Choose a column for each one below. Nothing is guessed.")
    left, right = st.columns(2, gap="medium")
    chosen: dict[str, str] = {}
    for index, field in enumerate(webdata.FIELDS):
        guess = suggestion.get(field)
        with left if index % 2 == 0 else right:
            chosen[field] = st.selectbox(FIELD_LABELS[field], options, index=options.index(guess) if guess in options else 0, key=f"web_map_{nonce}_{field}")
    round_decimals = st.checkbox("Round decimal numbers to whole numbers", value=True, key=f"web_round_{nonce}",
                                 help="The model works on whole numbers. Without rounding, rows with decimals are rejected by the validator.")
    normal_text = st.text_input("Label values that mean normal", value="normal, benign, 0", key=f"web_normal_{nonce}",
                                help="Used only when a label column is chosen. Every other value in that column counts as an anomaly (1).")
    if st.button("Use this dataset", key="web_use", type="primary", width="stretch"):
        _use(state, chosen, bool(round_decimals), str(normal_text))


def web_import_controls() -> None:
    address = st.text_input(
        "Web address of a CSV file",
        key="web_url",
        placeholder="https://raw.githubusercontent.com/user/repo/main/traffic.csv",
        help="http or https. GitHub and Hugging Face file pages are converted to download links. Maximum 25 MB, first "
        f"{webdata.MAX_ROWS:,} rows. Pages that need a login are not supported.",
    )
    if st.button("Download and check", key="web_fetch_btn", width="stretch", disabled=not address.strip()):
        _download(address)

    state = st.session_state.get(STATE)
    if state and state.get("error"):
        callout("bad", state["error"])
    elif state:
        st.caption(f"Downloaded {state['size'] / 1024:,.0f} KB from {state['final_url']}. {len(state['columns'])} columns found.")
        st.dataframe(state["preview"], hide_index=True, width="stretch")
        _mapping_form(state)

    done = st.session_state.get("web_done")
    stored = stored_upload()
    if done and stored is not None and stored.origin == "web":
        callout("good", f"Using the dataset downloaded from {done['url']}")
        for note in done["notes"]:
            st.caption(note)
