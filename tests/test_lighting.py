"""v3.3.1: readable chart text in both modes, lit boxes, glowing donuts, and controls that wrap instead of overlapping.

The chart tests use small fakes, so they run without Plotly or Streamlit. They check what the code asks Plotly to draw, not how
Plotly draws it: that part has to be looked at in the real app.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from frontend import palette, theme
from frontend.theme import DONUT_SCALE, bar_height, build_css, style_plotly

ROOT = Path(__file__).resolve().parents[1]
MODES = ("dark", "light")


class FakePie:
    type = "pie"

    def __init__(self, raw=None) -> None:
        self.raw = raw if raw is not None else {"type": "pie", "hole": 0.62}
        self.updates: list[dict] = []

    def update(self, *args, **kwargs) -> None:
        self.updates.append(args[0] if args else kwargs)

    def to_plotly_json(self):
        return self.raw


class FakeFigure:
    def __init__(self, traces) -> None:
        self.data = tuple(traces)
        self.calls: list[tuple[str, dict]] = []

    def update_layout(self, *args, **kwargs):
        self.calls.append(("update_layout", kwargs))

    def update_xaxes(self, *args, **kwargs):
        self.calls.append(("update_xaxes", kwargs))

    def update_yaxes(self, *args, **kwargs):
        self.calls.append(("update_yaxes", kwargs))

    def update_traces(self, *args, **kwargs):
        self.calls.append(("update_traces", kwargs))

    def call(self, name: str) -> dict:
        return next(kwargs for n, kwargs in self.calls if n == name)


@pytest.fixture(autouse=True)
def back_to_dark():
    yield
    palette.set_mode("dark")


# ------------------------------------------------------------------------------------ chart text
@pytest.mark.parametrize("mode", MODES)
def test_every_chart_text_colour_is_set_explicitly_and_readable(mode):
    palette.set_mode(mode)
    t = palette.THEMES[mode]
    fig = style_plotly(FakeFigure([FakePie()]), 250)
    for axis_call in ("update_xaxes", "update_yaxes"):
        kwargs = fig.call(axis_call)
        assert kwargs["tickfont"]["color"] == t.muted and kwargs["title_font"]["color"] == t.muted
    legend = next(k["legend"] for n, k in fig.calls if n == "update_layout" and "legend" in k)
    assert legend["font"]["color"] == t.muted
    for surface in (t.surface, t.bg, t.alt):
        assert palette.contrast_ratio(t.muted, surface) >= 4.5, (mode, surface)


def test_the_chart_is_not_repainted_by_streamlits_own_chart_theme():
    source = (ROOT / "frontend" / "common.py").read_text(encoding="utf-8")
    block = source[source.index("def show_chart") :].split("\ndef ", 1)[0]
    assert re.search(r"st\.plotly_chart\([^\n]*theme=None", block), "with Streamlit's chart theme, legends and ticks come out pale on a white card"


def test_the_legend_sits_above_the_plot_with_room_for_it():
    fig = style_plotly(FakeFigure([FakePie()]), 250)
    layout = next(k for n, k in fig.calls if n == "update_layout" and "legend" in k)
    assert layout["legend"]["y"] > 1 and layout["legend"]["yanchor"] == "bottom"
    assert layout["margin"]["t"] >= 36, "a legend that wraps to two lines needs this much room above the plot"


# ------------------------------------------------------------------------------------ donut glow
def _rings(mode: str, raw=None):
    palette.set_mode(mode)
    main = FakePie(raw)
    fig = style_plotly(FakeFigure([main]), 250)
    return main, list(fig.data[:-1]), fig


@pytest.mark.parametrize("mode", MODES)
def test_a_donut_gets_three_rings_outside_and_two_inside_drawn_underneath(mode):
    main, halos, fig = _rings(mode)
    assert len(halos) == 5 and fig.data[-1] is main, "the real donut is drawn last, on top"
    shrink = next(u for u in main.updates if "domain" in u)["domain"]
    assert shrink["x"][0] == pytest.approx(0.5 - DONUT_SCALE / 2, abs=1e-3) and shrink["x"] == shrink["y"]
    for ring in halos:
        update = ring.updates[0]
        assert update["hoverinfo"] == "skip" and update["showlegend"] is False and update["textinfo"] == "none"
        assert 0 < update["opacity"] <= 0.25, "a halo is a faint light, never a second donut"
        assert 0 < update["hole"] < 1 and update["marker"]["line"]["width"] == 0
        assert update["domain"]["x"] == update["domain"]["y"] and 0 <= update["domain"]["x"][0] < 0.5 < update["domain"]["x"][1] <= 1


@pytest.mark.parametrize("mode", MODES)
def test_the_outer_rings_start_exactly_at_the_donuts_edge_and_the_inner_ones_end_at_its_hole(mode):
    _, halos, _ = _rings(mode, {"type": "pie", "hole": 0.6})
    for ring in halos[:3]:  # outside
        update = ring.updates[0]
        scale = update["domain"]["x"][1] - update["domain"]["x"][0]
        assert scale * update["hole"] == pytest.approx(DONUT_SCALE, abs=2e-3), "no gap and no overlap with the donut"
    for ring in halos[3:]:  # inside the hole
        update = ring.updates[0]
        scale = update["domain"]["x"][1] - update["domain"]["x"][0]
        assert scale == pytest.approx(DONUT_SCALE * 0.6, abs=2e-3), "the inner rings end where the hole begins"


def test_the_glow_fades_outwards():
    _, halos, _ = _rings("dark")
    outer = [r.updates[0] for r in halos[:3]]
    widths = [u["domain"]["x"][1] - u["domain"]["x"][0] for u in outer]
    assert widths == sorted(widths, reverse=True), "each ring is narrower than the one before, so the light is strongest at the donut"


def test_a_pie_without_a_hole_gets_only_outer_rings():
    _, halos, _ = _rings("dark", {"type": "pie"})
    assert len(halos) == 3


def test_light_mode_halos_are_a_little_fainter_than_dark_mode_ones():
    dark = max(r.updates[0]["opacity"] for r in _rings("dark")[1])
    light = max(r.updates[0]["opacity"] for r in _rings("light")[1])
    assert 0 < light < dark


def test_charts_without_a_pie_get_no_halos():
    class Bar:
        type = "bar"

        def __init__(self) -> None:
            self.marker = type("M", (), {"color": None})()
            self.x, self.y = ["a", "b"], None

        def update(self, *args, **kwargs) -> None: ...

        def to_plotly_json(self):
            return {"type": "bar"}

    bar = Bar()
    assert style_plotly(FakeFigure([bar]), 250).data == (bar,)


# ------------------------------------------------------------------------------------ bars with many labels
def test_bar_height_gives_every_bar_room_within_limits():
    assert bar_height(0) == 215 and bar_height(3) == 215, "short charts keep the minimum"
    assert bar_height(8) == 8 * 30 + 74
    assert bar_height(40) == 380, "very long lists are capped, the panel scrolls with the page"
    assert bar_height(8, 250, 28) == 8 * 28 + 74 and bar_height(2, 250) == 250


def test_every_horizontal_category_chart_forces_all_its_labels():
    checked = 0
    for view in (ROOT / "frontend" / "views").glob("*.py"):
        for line in view.read_text(encoding="utf-8").splitlines():
            if 'autorange="reversed"' in line and "yaxis=dict(" in line:
                checked += 1
                assert "dtick=1" in line and 'type="category"' in line, f"{view.name}: {line.strip()}"
    assert checked >= 5


# ------------------------------------------------------------------------------------ stylesheet
@pytest.mark.parametrize("mode", MODES)
def test_the_stylesheet_has_inner_light_outer_glow_and_a_sheen_in_both_modes(mode):
    css = build_css(mode)
    assert not re.search(r"__[A-Z0-9_]+__", css), "an unfilled token would break the rule that holds it"
    assert "radial-gradient(520px 230px at 6% -8%" in css and "radial-gradient(460px 250px at 104% 110%" in css, "light inside the boxes"
    assert "inset 0 0 26px -14px" in css, "a glow along the inside of the border"
    assert "@keyframes sheen" in css and css.count("sheen 9s") == 2
    assert "background-size: auto, auto, auto, 260% 260% !important" in css
    assert 'div[data-testid="stPlotlyChart"] { border-radius: 12px; background: radial-gradient(' in css, "light behind the charts"


@pytest.mark.parametrize("mode", MODES)
def test_the_lit_box_background_has_four_layers_so_the_sheen_can_move_only_the_border(mode):
    css = build_css(mode)
    rule = css[css.index("details[data-testid=\"stExpander\"], div[data-testid=\"stDataFrame\"] {") :]
    background = rule[rule.index("background:") : rule.index("background-size")]
    assert background.count("padding-box") == 3 and background.count("border-box") == 1


def test_light_mode_glow_is_strong_enough_to_be_seen_on_white():
    light, dark = theme._LOOK["light"], theme._LOOK["dark"]
    assert set(light) == set(dark), "both modes must define every strength, or a token stays unfilled"
    assert int(light["GLOWA"]) >= 40 and int(light["GLOW2SIZE"]) >= 30 and int(light["INNER3"]) >= 30
    assert int(light["EDGE1"]) >= 90, "the light-mode border was too faint in the first version"


def test_motion_still_stops_when_the_system_asks_for_reduced_motion():
    for mode in MODES:
        css = build_css(mode)
        block = css[css.index("prefers-reduced-motion") :]
        assert "animation: none !important" in block


@pytest.mark.parametrize("mode", MODES)
def test_control_rows_wrap_instead_of_overlapping(mode):
    css = build_css(mode)
    assert '[data-testid="stHorizontalBlock"] { flex-wrap: wrap !important;' in css
    assert 'min-width: min(100%, 190px) !important' in css


def test_the_unselected_radio_dot_is_only_repainted_in_light_mode():
    marker = 'label[data-baseweb="radio"]:not(:has(input:checked))'
    assert marker in build_css("light") and marker not in build_css("dark")


def test_the_new_rules_use_only_palette_colours():
    for mode in MODES:
        css = build_css(mode)
        allowed = palette.all_colors() | {c.lower() for t in palette.THEMES.values() for c in (t.bg, t.sidebar, t.surface, t.alt, t.border, t.divider, t.text, t.muted, t.faint)}
        stray = {c.lower() for c in re.findall(r"#[0-9a-fA-F]{6}\b", css)} - allowed
        assert not stray, stray
