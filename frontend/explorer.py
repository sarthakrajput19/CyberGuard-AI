"""A searchable, filterable, sortable, paginated table. One helper used by every explorer on the dashboard.

The filtering, sorting and paging maths lives in ``analysis.py`` (pure functions, unit tested).
This module only draws the controls and keeps the page number in session state.
Call it at the top level of a page or panel, not inside ``st.form`` or a column that is already nested.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import pandas as pd
import streamlit as st

from .analysis import PAGE_SIZES, page_bounds, search_frame, sort_frame
from .common import rows_per_page


def _goto(key: str, delta: int, pages: int) -> None:
    current = int(st.session_state.get(f"{key}_page", 1))
    st.session_state[f"{key}_page"] = min(max(1, current + delta), pages)


def _sorted_values(series: pd.Series) -> list:
    values = series.dropna().unique().tolist()
    try:
        return sorted(values)
    except TypeError:  # mixed types
        return sorted(values, key=str)


def explorer(
    frame: pd.DataFrame,
    key: str,
    *,
    search_columns: Sequence[str] | None = None,
    search_label: str = "Search",
    search_hint: str = "Type to filter rows",
    filters: Mapping[str, str] | None = None,
    sort_columns: Sequence[str] | None = None,
    default_sort: str | None = None,
    default_descending: bool = True,
    column_config: Mapping | None = None,
    display: pd.DataFrame | None = None,
    empty_message: str = "No rows match the current filters.",
) -> pd.DataFrame:
    """Draw the controls and the current page of ``frame``. Returns the filtered, sorted frame (all pages).

    ``filters`` maps a column name to the label of a multiselect built from that column's values.
    ``display`` may be a same-length, same-index frame of already formatted columns to show in place
    of ``frame`` (the raw frame is still what is searched, sorted and returned).
    """
    total_rows = len(frame)
    options = list(sort_columns or frame.columns)
    sort_default = options.index(default_sort) if default_sort in options else 0

    top = st.columns([3, 2, 1.4, 1.2], gap="small")
    query = top[0].text_input(search_label, key=f"{key}_q", placeholder=search_hint)
    sort_by = top[1].selectbox("Sort by", options, index=sort_default, key=f"{key}_sort") if options else None
    order = top[2].selectbox("Order", ("Descending", "Ascending"), index=0 if default_descending else 1, key=f"{key}_order")
    size_default = rows_per_page()
    size = top[3].selectbox("Rows per page", PAGE_SIZES, index=PAGE_SIZES.index(size_default), key=f"{key}_size")

    chosen: dict[str, list] = {}
    if filters:
        bar = st.columns(max(1, len(filters)), gap="small")
        for slot, (column, label) in zip(bar, filters.items(), strict=False):
            values = _sorted_values(frame[column]) if column in frame.columns else []
            chosen[column] = slot.multiselect(label, values, key=f"{key}_f_{column}")

    view = search_frame(frame, query, list(search_columns) if search_columns else None)
    for column, values in chosen.items():
        if values:
            view = view[view[column].isin(values)]
    view = sort_frame(view, sort_by, descending=order == "Descending")

    signature = (query, sort_by, order, size, tuple((c, tuple(v)) for c, v in chosen.items()), len(view))
    if st.session_state.get(f"{key}_sig") != signature:
        st.session_state[f"{key}_sig"] = signature
        st.session_state[f"{key}_page"] = 1  # any change to the filters returns to the first page

    start, end, pages, page = page_bounds(len(view), size, int(st.session_state.get(f"{key}_page", 1)))
    st.session_state[f"{key}_page"] = page

    if view.empty:
        st.caption(empty_message)
        return view

    shown = (display.loc[view.index] if display is not None else view).iloc[start:end]
    st.dataframe(shown, width="stretch", hide_index=True, column_config=dict(column_config) if column_config else None)

    nav = st.columns([1, 1, 1.4, 4], gap="small")
    nav[0].button("Previous", key=f"{key}_prev", on_click=_goto, args=(key, -1, pages), disabled=page <= 1, width="stretch")
    nav[1].button("Next", key=f"{key}_next", on_click=_goto, args=(key, 1, pages), disabled=page >= pages, width="stretch")
    if pages > 1:  # a number input needs a real range, so a single page has no page box
        nav[2].number_input("Page", min_value=1, max_value=pages, step=1, key=f"{key}_page", label_visibility="collapsed")
    suffix = f", filtered from {total_rows:,}" if len(view) != total_rows else ""
    nav[3].caption(f"Rows {start + 1:,} to {end:,} of {len(view):,}{suffix}. Page {page} of {pages}.")
    return view
