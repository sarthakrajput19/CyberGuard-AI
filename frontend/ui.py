"""Small HTML builders for the dashboard's cards, bars and lists. Pure functions, no Streamlit.

Everything that comes from data or from the user is escaped. Every function returns a single
line without blank lines, because Markdown ends an HTML block at a blank line.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from html import escape

from .icons import svg
from .palette import ACCENTS

TONES = ("neutral", "good", "warn", "bad")
_TONE_ACCENT = {"neutral": "cyan", "good": "green", "warn": "amber", "bad": "red"}


@dataclass(frozen=True)
class Kpi:
    """One metric card.

    ``tone`` is the meaning (good, warn, bad) and picks the colour. ``accent`` overrides the
    colour for cards that carry no judgement, so a row of metrics is not one flat colour.
    """

    label: str
    value: str
    note: str = ""
    tone: str = "neutral"
    icon: str = ""
    accent: str = ""


def _accent(item: Kpi) -> str:
    if item.accent in ACCENTS:
        return item.accent
    return _TONE_ACCENT.get(item.tone, "cyan")


def kpi_grid(items: Sequence[Kpi]) -> str:
    """A responsive row of metric cards (wraps on narrow screens, never overlaps)."""
    cards = []
    for item in items:
        icon = f"<div class='kpi-icon'>{svg(item.icon, 20)}</div>" if item.icon else ""
        note = f"<div class='kpi-note'>{escape(item.note)}</div>" if item.note else ""
        cards.append(
            f"<div class='kpi acc-{_accent(item)}'>{icon}<div class='kpi-body'>"
            f"<div class='kpi-label'>{escape(item.label)}</div>"
            f"<div class='kpi-value{' kpi-long' if len(item.value) > 14 else ''}'>{escape(item.value)}</div>{note}</div></div>"
        )
    # The card count picks the column layout (4 across, 3 across, 2 by 3 ...), so a row never ends with one orphan card.
    return f"<div class='kpi-grid kpi-grid-n{len(items)}'>{''.join(cards)}</div>"


def hero(eyebrow: str, title: str, text: str, tag: str = "", tone: str = "neutral") -> str:
    """The welcome banner at the top of the Overview: a greeting, one plain sentence and a small status tag."""
    tone = tone if tone in TONES else "neutral"
    badge = f"<span class='hero-tag'><i></i>{escape(tag)}</span>" if tag else ""
    return (
        f"<div class='hero hero-{tone}'><div class='hero-rings'></div><div class='hero-body'>"
        f"<div class='hero-top'><span class='hero-eyebrow'>{escape(eyebrow)}</span>{badge}</div>"
        f"<h1>{escape(title)}</h1><p class='hero-text'>{escape(text)}</p></div></div>"
    )


def page_header(title: str, subtitle: str = "") -> str:
    sub = f"<p>{escape(subtitle)}</p>" if subtitle else ""
    return f"<div class='page-head'><h1>{escape(title)}</h1>{sub}</div>"


def panel_title(text: str, hint: str = "") -> str:
    extra = f"<span class='panel-hint'>{escape(hint)}</span>" if hint else ""
    return f"<div class='panel-title'>{escape(text)}{extra}</div>"


def callout(kind: str, text: str) -> str:
    """A short note with a coloured left edge. ``kind``: info, good, warn or bad."""
    kind = kind if kind in {"info", "good", "warn", "bad"} else "info"
    return f"<div class='callout callout-{kind}'>{escape(text)}</div>"


def status_rows(rows: Iterable[tuple[str, str, str]]) -> str:
    """Rows of ``(label, value, tone)`` with a coloured status dot."""
    parts = []
    for label, value, tone in rows:
        tone = tone if tone in TONES else "neutral"
        parts.append(
            f"<div class='status-row'><span class='status-label'>{escape(label)}</span>"
            f"<span class='status status-{tone}'><i></i>{escape(value)}</span></div>"
        )
    return "".join(parts)


def chip(text: str, tone: str = "neutral") -> str:
    tone = tone if tone in TONES else "neutral"
    return f"<span class='chip chip-{tone}'>{escape(text)}</span>"


def pill(label: str, value: str, tone: str = "neutral") -> str:
    """``Label  value`` with a status dot, for the status bar and the sidebar."""
    tone = tone if tone in TONES else "neutral"
    return f"<span class='pill pill-{tone}'><i></i><span class='pill-label'>{escape(label)}</span><b>{escape(value)}</b></span>"


def section_label(text: str) -> str:
    return f"<div class='section-label'>{escape(text)}</div>"


def source_legend(items: Sequence[tuple[str, str, str]]) -> str:
    """Boxes explaining where each group of numbers comes from: ``(tag, title, text)``."""
    boxes = "".join(
        f"<div class='src'><div class='src-tag'>{escape(tag)}</div><div><b>{escape(title)}</b>"
        f"<div class='src-text'>{escape(text)}</div></div></div>"
        for tag, title, text in items
    )
    return f"<div class='src-grid'>{boxes}</div>"


def status_bar(system: tuple[str, str], pills: Sequence[tuple[str, str, str]], updated: str = "") -> str:
    """The strip at the top of the Overview: brand, overall status, API, model and last refresh.

    ``system`` is ``(text, tone)``; ``pills`` are ``(label, value, tone)``.
    """
    text, tone = system
    tone = tone if tone in TONES else "neutral"
    stamp = f"<div class='sb-sub sb-updated'>{svg('clock', 13)}Last refresh {escape(updated)}</div>" if updated else "<div class='sb-sub'>Network security operations</div>"
    return (
        "<div class='statusbar'><div class='sb-left'>"
        f"<div class='sb-mark'>{svg('shield', 22)}</div>"
        f"<div><div class='sb-name'>CyberGuard AI</div>{stamp}</div></div>"
        f"<div class='sb-right'><span class='sb-system sb-{tone}'><i></i>{escape(text)}</span>"
        f"{''.join(pill(*p) for p in pills)}</div></div>"
    )


def event_list(events: Sequence[Mapping[str, str]]) -> str:
    """A vertical timeline. Each event: ``time``, ``title``, ``detail`` and ``tone``."""
    if not events:
        return empty_state("No events yet", "Events appear here as you scan, evaluate or monitor in this session.", "clock")
    rows = []
    for event in events:
        tone = event.get("tone", "neutral")
        tone = tone if tone in TONES else "neutral"
        detail = f"<div class='ev-detail'>{escape(event.get('detail', ''))}</div>" if event.get("detail") else ""
        rows.append(
            f"<div class='ev ev-{tone}'><i></i><div><div class='ev-title'>{escape(event['title'])}</div>{detail}"
            f"<div class='ev-time'>{escape(event['time'])}</div></div></div>"
        )
    return f"<div class='events'>{''.join(rows)}</div>"


def empty_state(title: str, text: str, icon: str = "layers") -> str:
    """What a chart or table shows when there is nothing real to draw yet (never placeholder data)."""
    return (
        f"<div class='empty'><div class='empty-icon'>{svg(icon, 22)}</div>"
        f"<div class='empty-title'>{escape(title)}</div><div class='empty-text'>{escape(text)}</div></div>"
    )


def report_card(title: str, text: str, icon: str, accent: str) -> str:
    """The heading of a download card on the Reports page."""
    accent = accent if accent in ACCENTS else "cyan"
    return (
        f"<div class='rc acc-{accent}'><div class='kpi-icon'>{svg(icon, 20)}</div>"
        f"<div><div class='rc-title'>{escape(title)}</div><div class='rc-text'>{escape(text)}</div></div></div>"
    )


def monitor_bar(state: tuple[str, str], note: str, pills: Sequence[tuple[str, str, str]]) -> str:
    """The header of Live Network: ``state`` is ``(text, tone)``, ``note`` explains it, ``pills`` are details."""
    text, tone = state
    tone = tone if tone in TONES else "neutral"
    return (
        "<div class='statusbar'><div class='sb-left'>"
        f"<span class='sb-system sb-{tone}'><i></i>{escape(text)}</span>"
        f"<div class='sb-sub'>{escape(note)}</div></div>"
        f"<div class='sb-right'>{''.join(pill(*p) for p in pills)}</div></div>"
    )
