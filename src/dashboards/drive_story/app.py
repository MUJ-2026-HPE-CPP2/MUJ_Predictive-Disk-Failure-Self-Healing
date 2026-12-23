"""Single-Drive 90-Day MAPE-K Story (`make demo-drive-app`).

A Performa-inspired dark telemetry dashboard optimized for WQHD (2560x1440) full-screen
browsers, playing back a curated hard disk's 92-day Q3 2026 journey—SMART counters,
model `p_fail`, isometric pod migration simulation, MAPE-K evaluation, and guardrails.
"""

from __future__ import annotations

import datetime as dt
import html
import math
from dataclasses import dataclass
from typing import Any

import altair as alt
import polars as pl
import streamlit as st

from src.dashboards.drive_story import story_data as sd
from src.resource_limits import apply_memory_limit_from_config

apply_memory_limit_from_config()

st.set_page_config(
    page_title="Drive Story · 90-Day MAPE-K Telemetry",
    page_icon=":material/hard_drive:",
    layout="wide",
    initial_sidebar_state="collapsed",
)

SPEEDS = {"1×": 1.0, "2×": 0.5, "4×": 0.25}
THEME_KEY = "drive_story_theme"


@dataclass(frozen=True)
class Palette:
    """Colour tokens for the drive story dashboard (dark and light themes)."""

    name: str
    surface: str
    panel: str
    panel_alt: str
    panel_hover: str
    border: str
    border_soft: str
    track: str
    track_border: str
    text: str
    text_2: str
    text_muted: str
    text_soft: str
    shadow: str
    protected: str
    good: str
    warn: str
    review: str
    serious: str
    critical: str
    nominal: str
    idle: str
    muted: str
    hdd_left: str
    hdd_left_stroke: str
    hdd_top: str
    hdd_top_stroke: str
    hdd_front: str
    hdd_front_stroke: str
    hdd_platter: str
    hdd_platter_stroke: str
    hdd_spindle: str
    hdd_arm: str
    progress_gradient: str
    area_stop_0: str
    chart_bg: str
    axis_grid: str
    cursor: str


DARK = Palette(
    name="dark",
    surface="#111418",
    panel="#181c22",
    panel_alt="#13171d",
    panel_hover="#21262d",
    border="#2d333b",
    border_soft="#262c34",
    track="#21262d",
    track_border="#30363d",
    text="#e6edf3",
    text_2="#9aa4af",
    text_muted="#8b949e",
    text_soft="#c9d1d9",
    shadow="rgba(0,0,0,0.45)",
    protected="#338ced",
    good="#0aac23",
    warn="#d29922",
    review="#9887ef",
    serious="#f18a59",
    critical="#dc3c3d",
    nominal="#2ea043",
    idle="#30363d",
    muted="#5b6573",
    hdd_left="#1b222c",
    hdd_left_stroke="#2d3643",
    hdd_top="#2b3544",
    hdd_top_stroke="#374354",
    hdd_front="#202834",
    hdd_front_stroke="#334155",
    hdd_platter="#2b3647",
    hdd_platter_stroke="#3c4a60",
    hdd_spindle="#181f29",
    hdd_arm="#94a3b8",
    progress_gradient="linear-gradient(90deg, #2ea043, #338ced)",
    area_stop_0="#111418",
    chart_bg="#181c22",
    axis_grid="#262c34",
    cursor="#e6edf3",
)

LIGHT = Palette(
    name="light",
    surface="#f6f8fa",
    panel="#ffffff",
    panel_alt="#f0f3f6",
    panel_hover="#e6ebf1",
    border="#d0d7de",
    border_soft="#dce2e8",
    track="#e2e8f0",
    track_border="#cbd5e1",
    text="#1f2328",
    text_2="#59636e",
    text_muted="#656d76",
    text_soft="#24292f",
    shadow="rgba(31,35,40,0.12)",
    protected="#0969da",
    good="#1a7f37",
    warn="#b77900",
    review="#6f42c1",
    serious="#d96b27",
    critical="#cf222e",
    nominal="#1a7f37",
    idle="#afb8c1",
    muted="#6e7781",
    hdd_left="#cbd5e1",
    hdd_left_stroke="#94a3b8",
    hdd_top="#f1f5f9",
    hdd_top_stroke="#cbd5e1",
    hdd_front="#e2e8f0",
    hdd_front_stroke="#94a3b8",
    hdd_platter="#cbd5e1",
    hdd_platter_stroke="#94a3b8",
    hdd_spindle="#475569",
    hdd_arm="#475569",
    progress_gradient="linear-gradient(90deg, #1a7f37, #0969da)",
    area_stop_0="#ffffff",
    chart_bg="#ffffff",
    axis_grid="#d8dee4",
    cursor="#1f2328",
)

THEMES: dict[str, Palette] = {"dark": DARK, "light": LIGHT}

_LIGHT_ACCENT_MAP: dict[str, str] = {
    DARK.protected: LIGHT.protected,
    DARK.good: LIGHT.good,
    DARK.warn: LIGHT.warn,
    DARK.review: LIGHT.review,
    DARK.serious: LIGHT.serious,
    DARK.critical: LIGHT.critical,
    DARK.nominal: LIGHT.nominal,
    DARK.text_muted: LIGHT.text_muted,
    DARK.muted: LIGHT.muted,
    DARK.idle: LIGHT.idle,
}


def get_palette(theme: str | Palette | None = None) -> Palette:
    if isinstance(theme, Palette):
        return theme
    return THEMES.get(theme or "dark", DARK)


def _accent(color: str, theme: str | Palette = "dark") -> str:
    """Remap `story_data` dark accent hexes to light-mode equivalents when needed."""
    p = get_palette(theme)
    if p.name == "light":
        return _LIGHT_ACCENT_MAP.get(color.lower(), color)
    return color


def status_colors(theme: str | Palette = "dark") -> dict[str, str]:
    p = get_palette(theme)
    return {
        "idle": p.idle,
        "active": p.protected,
        "warn": p.warn,
        "blocked": p.review,
        "protected": p.protected,
        "prevented": p.good,
        "warned_failure": p.serious,
    }


STATUS_COLORS = status_colors(DARK)


def current_theme() -> str:
    """The active UI theme ('dark' or 'light'), kept in session state."""
    value = st.session_state.setdefault(THEME_KEY, "dark")
    return "light" if value == "light" else "dark"


def toggle_theme() -> None:
    st.session_state[THEME_KEY] = "light" if current_theme() == "dark" else "dark"


def theme_toggle(slot: Any = None, *, width: str = "content") -> None:
    """A button that switches the drive story app between dark and light modes."""
    target = st if slot is None else slot
    is_dark = current_theme() == "dark"
    target.button(
        "Light mode" if is_dark else "Dark mode",
        icon=":material/light_mode:" if is_dark else ":material/dark_mode:",
        on_click=toggle_theme,
        key="drive_theme_toggle",
        help="Switch to light mode" if is_dark else "Switch to dark mode",
        width=width,
    )


def css_for(theme: str | Palette = "dark") -> str:
    p = get_palette(theme)
    is_light = p.name == "light"
    color_scheme = "light" if is_light else "dark"

    # Light mode needs explicit overrides for Streamlit's React/Emotion widgets because
    # `.streamlit/config.toml` sets `base = "dark"` by default.
    # Selectors match Streamlit 1.64+ (React Aria / Floating UI).
    sec_btn = (
        '[data-testid="stButton"] button'
        ':not([data-testid="stBaseButton-primary"])'
        ':not([data-testid="stBaseButton-tertiary"])'
    )
    streamlit_overrides = ""
    if is_light:
        streamlit_overrides = f"""
:root, html, body, .stApp, [data-testid="stApp"] {{
  color-scheme: light !important;
  background-color: {p.surface} !important;
  color: {p.text} !important;
  --background-color: {p.surface};
  --secondary-background-color: {p.panel_alt};
  --text-color: {p.text};
  --primary-color: {p.protected};
}}
[data-testid="stAppViewContainer"],
[data-testid="stAppViewContainer"] > .main,
[data-testid="stMain"],
[data-testid="stMainBlockContainer"] {{
  background-color: {p.surface} !important;
  color: {p.text} !important;
}}
header[data-testid="stHeader"] {{
  background: transparent !important;
}}
[data-testid="stHeader"] a,
[data-testid="stHeader"] button,
[data-testid="stHeader"] svg,
[data-testid="stExpandSidebarButton"] svg,
[data-testid="stSidebarCollapseButton"] svg {{
  color: {p.text} !important;
  fill: {p.text} !important;
}}
[data-testid="stSidebar"],
[data-testid="stSidebarContent"],
[data-testid="stSidebarUserContent"],
[data-testid="stSidebarHeader"] {{
  background-color: {p.panel_alt} !important;
  color: {p.text} !important;
}}
[data-testid="stSidebar"] {{
  border-right: 1px solid {p.border} !important;
}}
[data-testid="stWidgetLabel"],
[data-testid="stWidgetLabel"] p,
[data-testid="stWidgetLabel"] span,
[data-testid="stMarkdownContainer"] p,
[data-testid="stMarkdownContainer"] strong {{
  color: {p.text};
}}
[data-testid="stCaptionContainer"],
[data-testid="stCaptionContainer"] * {{
  color: {p.text_2} !important;
}}
/* buttons */
[data-testid="stBaseButton-secondary"],
{sec_btn} {{
  background-color: {p.panel} !important;
  color: {p.text} !important;
  border: 1px solid {p.border} !important;
  box-shadow: 0 1px 2px rgba(31, 35, 40, 0.05);
}}
[data-testid="stBaseButton-secondary"]:hover:not(:disabled),
{sec_btn}:hover:not(:disabled) {{
  background-color: {p.panel_hover} !important;
  border-color: #afb8c1 !important;
  color: {p.text} !important;
}}
[data-testid="stBaseButton-secondary"]:disabled,
[data-testid="stButton"] button:disabled {{
  background-color: {p.panel_alt} !important;
  color: #8c959f !important;
  border-color: {p.border} !important;
  opacity: 0.75 !important;
}}
[data-testid="stBaseButton-secondary"] *,
[data-testid="stBaseButton-tertiary"] * {{
  color: inherit !important;
  fill: currentColor !important;
}}
[data-testid="stBaseButton-primary"] {{
  background-color: {p.protected} !important;
  color: #ffffff !important;
  border: 1px solid {p.protected} !important;
}}
[data-testid="stBaseButton-primary"]:hover:not(:disabled) {{
  background-color: #0550ae !important;
  border-color: #0550ae !important;
  color: #ffffff !important;
}}
[data-testid="stBaseButton-primary"] * {{
  color: #ffffff !important;
  fill: #ffffff !important;
}}
/* selectbox & dropdown (React Aria + Floating UI) */
[data-testid="stSelectbox"] [data-focus-within],
[data-testid="stSelectbox"] [role="group"],
[data-testid="stSelectbox"] > div > div {{
  background-color: {p.panel} !important;
  color: {p.text} !important;
  border-color: {p.border} !important;
}}
[data-testid="stSelectbox"] input {{
  background-color: transparent !important;
  color: {p.text} !important;
}}
[data-testid="stSelectbox"] button,
[data-testid="stSelectbox"] svg {{
  color: {p.text_2} !important;
  fill: {p.text_2} !important;
  background-color: transparent !important;
}}
[data-testid="stSelectboxVirtualDropdown"],
[data-testid="stSelectboxVirtualDropdown"] [role="listbox"] {{
  background-color: {p.panel} !important;
  color: {p.text} !important;
  border: 1px solid {p.border} !important;
  box-shadow: 0 8px 24px {p.shadow} !important;
}}
[data-testid="stSelectboxVirtualDropdown"] [role="option"] {{
  background-color: transparent !important;
  color: {p.text} !important;
}}
[data-testid="stSelectboxVirtualDropdown"] [role="option"][data-focused="true"],
[data-testid="stSelectboxVirtualDropdown"] [role="option"][data-hovered="true"],
[data-testid="stSelectboxVirtualDropdown"] [role="option"][aria-selected="true"],
[data-testid="stSelectboxVirtualDropdown"] [role="option"]:hover {{
  background-color: {p.panel_hover} !important;
  color: {p.text} !important;
}}
/* slider */
[data-testid="stSlider"] [data-testid="stSliderThumbValue"],
[data-testid="stSlider"] [data-testid="stSliderThumbValue"] * {{
  color: {p.protected} !important;
}}
[data-testid="stSlider"] [data-testid="stSliderTickBar"],
[data-testid="stSlider"] [data-testid="stSliderTickBar"] * {{
  color: {p.text_2} !important;
}}
[data-testid="stSlider"] [role="slider"] {{
  background-color: {p.protected} !important;
  border: 2px solid {p.panel} !important;
  box-shadow: 0 1px 4px {p.shadow} !important;
}}
/* tooltips, chart toolbars & Vega actions */
[data-testid="stTooltipContent"],
[data-testid="stTooltipErrorContent"],
#vg-tooltip-element,
#vg-tooltip-element.vg-tooltip {{
  background-color: {p.panel} !important;
  color: {p.text} !important;
  border: 1px solid {p.border} !important;
  box-shadow: 0 6px 20px {p.shadow} !important;
}}
[data-testid="stTooltipContent"] *,
[data-testid="stTooltipErrorContent"] *,
#vg-tooltip-element table td,
#vg-tooltip-element table td.key,
#vg-tooltip-element table td.value {{
  color: {p.text} !important;
}}
#vg-tooltip-element table td.key {{
  color: {p.text_2} !important;
}}
[data-testid="stElementToolbar"],
[data-testid="stElementToolbar"] > div {{
  background-color: {p.panel} !important;
  border: 1px solid {p.border} !important;
  box-shadow: 0 2px 8px {p.shadow} !important;
}}
[data-testid="stElementToolbarButton"],
[data-testid="stElementToolbar"] button,
[data-testid="stElementToolbar"] svg {{
  color: {p.text_2} !important;
  fill: {p.text_2} !important;
}}
.vega-embed summary {{
  color: {p.text_2} !important;
}}
.vega-embed .vega-actions {{
  background-color: {p.panel} !important;
  border: 1px solid {p.border} !important;
  box-shadow: 0 4px 14px {p.shadow} !important;
}}
.vega-embed .vega-actions a {{
  color: {p.text} !important;
}}
.vega-embed .vega-actions a:hover {{
  background-color: {p.panel_hover} !important;
}}
/* scrollbars */
::-webkit-scrollbar {{ width: 8px; height: 8px; }}
::-webkit-scrollbar-track {{ background: {p.surface}; }}
::-webkit-scrollbar-thumb {{ background: #c1c8d0; border-radius: 4px; }}
::-webkit-scrollbar-thumb:hover {{ background: #9aa4af; }}
"""

    return f"""
<style>
:root {{ color-scheme: {color_scheme}; }}
.stApp {{ background-color: {p.surface}; color: {p.text}; }}
header[data-testid="stHeader"] {{ background: transparent; height: 2.2rem; }}
.block-container {{
  padding-top: 2.35rem; padding-bottom: 0.6rem; padding-left: 1.5rem; padding-right: 1.5rem;
  max-width: 2440px;
}}
div[data-testid="stVerticalBlock"] {{ gap: 0.55rem; }}
.topbar {{
  display: flex; align-items: center; justify-content: space-between;
  padding: 0.45rem 0.9rem;
  background: {p.panel}; border: 1px solid {p.border}; border-radius: 8px;
}}
.brand {{ font-size: 1.12rem; font-weight: 700; color: {p.text}; }}
.brand span {{ color: {p.protected}; font-weight: 600; }}
.range-pill {{
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.82rem; color: {p.text_2}; background: {p.surface};
  border: 1px solid {p.border}; border-radius: 6px; padding: 0.18rem 0.6rem;
}}
.panel {{
  background: {p.panel}; border: 1px solid {p.border}; border-radius: 8px;
  padding: 0.65rem 0.85rem; height: 100%;
}}
.panel-title {{
  font-size: 0.74rem; font-weight: 700; text-transform: uppercase;
  letter-spacing: 0.06em; color: {p.text_muted}; margin-bottom: 0.45rem;
}}
.info-grid {{
  display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.4rem 0.9rem;
}}
.kv-label {{ font-size: 0.7rem; color: {p.text_muted}; line-height: 1.15; }}
.kv-val {{
  font-size: 0.86rem; font-weight: 600; color: {p.text}; line-height: 1.25;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}}
.state-pill {{
  display: inline-block; padding: 0.1rem 0.5rem; border-radius: 999px;
  font-size: 0.76rem; font-weight: 600; border: 1px solid currentColor;
}}
.gauges-row {{
  display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.55rem; align-items: center; text-align: center;
}}
.gauge-card {{
  background: {p.panel_alt}; border: 1px solid {p.border_soft}; border-radius: 7px;
  padding: 0.45rem 0.3rem;
}}
.gauge-title {{
  font-size: 0.74rem; font-weight: 600; color: {p.text_soft}; margin-bottom: 0.15rem;
}}
.gauge-sub {{ font-size: 0.69rem; color: {p.text_muted}; margin-top: 0.1rem; line-height: 1.2; }}
.sim-wrap {{
  background: {p.panel_alt}; border: 1px solid {p.border_soft}; border-radius: 7px;
  padding: 0.45rem 0.6rem; text-align: center;
}}
.sim-bar-track {{
  height: 9px; background: {p.track}; border-radius: 999px; overflow: hidden;
  border: 1px solid {p.track_border}; margin: 0.25rem 0 0.2rem;
}}
.sim-bar-fill {{
  height: 100%; border-radius: 999px; transition: width 0.25s ease;
}}
.sim-caption {{ font-size: 0.73rem; color: {p.text_2}; }}
.decision-box {{
  background: {p.panel_alt}; border: 1px solid {p.border_soft}; border-left-width: 3px;
  border-radius: 6px; padding: 0.45rem 0.6rem; margin-bottom: 0.4rem;
}}
.decision-head {{ font-size: 0.86rem; font-weight: 700; color: {p.text}; }}
.decision-sub {{ font-size: 0.75rem; color: {p.text_2}; margin-top: 0.12rem; line-height: 1.25; }}
.event-row {{
  display: flex; gap: 0.5rem; align-items: baseline; color: {p.text};
  padding: 0.22rem 0; border-bottom: 1px solid {p.panel_hover}; font-size: 0.76rem;
}}
.event-date {{
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  color: {p.text_muted}; min-width: 50px; font-size: 0.72rem;
}}
.mapek-grid {{
  display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 0.55rem;
}}
.mapek-card {{
  background: {p.panel_alt}; border: 1px solid {p.border}; border-top-width: 3px;
  border-radius: 7px; padding: 0.48rem 0.65rem;
}}
.mapek-stage {{
  font-size: 0.7rem; font-weight: 700; color: {p.text_muted}; text-transform: uppercase;
}}
.mapek-head {{ font-size: 0.84rem; font-weight: 700; color: {p.text}; margin: 0.14rem 0 0.08rem; }}
.mapek-detail {{ font-size: 0.72rem; color: {p.text_2}; line-height: 1.25; }}
.progress-wrap {{
  background: {p.panel}; border: 1px solid {p.border}; border-radius: 8px;
  padding: 0.42rem 0.9rem;
}}
.progress-head {{
  display: flex; justify-content: space-between; align-items: center;
  font-size: 0.82rem; color: {p.text}; margin-bottom: 0.28rem;
}}
.progress-track {{
  position: relative; height: 7px; background: {p.border_soft}; border-radius: 999px;
}}
.progress-fill {{
  height: 100%; border-radius: 999px;
  background: {p.progress_gradient};
}}
.milestone-dot {{
  position: absolute; top: -3px; width: 13px; height: 13px; margin-left: -6.5px;
  border-radius: 50%; border: 2px solid {p.panel};
}}
{streamlit_overrides}
</style>
"""


CSS = css_for(DARK)


@st.cache_resource(show_spinner="Loading drive story bundle…")
def get_bundle() -> sd.StoryBundle:
    return sd.load_story_bundle()


def _donut_svg(ratio: float, display: str, color: str, theme: str | Palette = "dark") -> str:
    p = get_palette(theme)
    c_val = _accent(color, p)
    r = 34
    c = 2 * math.pi * r
    clamped = max(0.0, min(1.0, ratio))
    dash = clamped * c
    gap = c - dash
    return (
        f'<svg width="88" height="88" viewBox="0 0 88 88">'
        f'<circle cx="44" cy="44" r="{r}" fill="none" stroke="{p.border_soft}" stroke-width="9"/>'
        f'<circle cx="44" cy="44" r="{r}" fill="none" stroke="{c_val}" stroke-width="9" '
        f'stroke-dasharray="{dash:.2f} {gap:.2f}" stroke-linecap="round" '
        f'transform="rotate(-90 44 44)"/>'
        f'<text x="44" y="49" text-anchor="middle" fill="{p.text}" '
        f'font-size="13.5" font-weight="700" font-family="ui-monospace, monospace">'
        f"{html.escape(display)}</text></svg>"
    )


def _isometric_hdd_svg(
    x: int,
    y: int,
    led_color: str,
    *,
    glow: bool = False,
    dim: bool = False,
    palette: Palette = DARK,
) -> str:
    """Render one isometric 3D hard disk drive at `(x, y)`."""
    opacity = "0.48" if dim else "1.0"
    filter_attr = ' filter="url(#targetGlow)"' if glow else ""
    stroke_c = led_color if glow else palette.hdd_front_stroke
    stroke_w = "1.8" if glow else "1.1"
    return (
        f'<g transform="translate({x},{y})" opacity="{opacity}"{filter_attr}>'
        f'<polygon points="0,14 10,8 10,82 0,88" fill="{palette.hdd_left}" '
        f'stroke="{palette.hdd_left_stroke}" stroke-width="1"/>'
        f'<polygon points="0,14 48,0 58,4 10,18" fill="{palette.hdd_top}" '
        f'stroke="{palette.hdd_top_stroke}" stroke-width="1"/>'
        f'<polygon points="10,18 58,4 58,78 10,92" fill="{palette.hdd_front}" '
        f'stroke="{stroke_c}" stroke-width="{stroke_w}"/>'
        f'<ellipse cx="34" cy="46" rx="15" ry="19" fill="{palette.hdd_platter}" '
        f'stroke="{palette.hdd_platter_stroke}" stroke-width="1"/>'
        f'<ellipse cx="34" cy="46" rx="5" ry="6.5" fill="{palette.hdd_spindle}"/>'
        f'<line x1="22" y1="68" x2="33" y2="48" stroke="{palette.hdd_arm}" '
        f'stroke-width="2.2" stroke-linecap="round"/>'
        f'<polygon points="14,68 25,65 27,76 16,80" fill="{led_color}"/>'
        f"</g>"
    )


def _isometric_pod_svg(sim: dict[str, Any], theme: str | Palette = "dark") -> str:
    """Render a 5-drive isometric pod array with the target drive in the center bay."""
    p = get_palette(theme)
    state = sim["state"]
    c = _accent(sim["color"], p)
    dim_center = state == "prevented"
    glow_center = state != "healthy"

    badge_map = {
        "warned": ("!", p.warn),
        "review": ("✋", p.review),
        "cordon": ("🔒", p.protected),
        "migrate": ("⇄", p.protected),
        "drain": ("⏏", p.critical),
        "prevented": ("✓", p.good),
        "warned_failure": ("!", p.critical),
    }
    badge_txt, badge_bg = badge_map.get(state, ("", ""))

    drives_svg = [
        _isometric_hdd_svg(12, 24, p.good, palette=p),
        _isometric_hdd_svg(82, 24, p.good, palette=p),
        _isometric_hdd_svg(152, 20, c, glow=glow_center, dim=dim_center, palette=p),
        _isometric_hdd_svg(222, 24, p.good, palette=p),
        _isometric_hdd_svg(292, 24, p.good, palette=p),
    ]

    badge_svg = ""
    if badge_txt:
        badge_svg = (
            f'<circle cx="186" cy="14" r="11" fill="{badge_bg}" '
            f'stroke="{p.panel_alt}" stroke-width="2"/>'
            f'<text x="186" y="18.5" text-anchor="middle" fill="#ffffff" '
            f'font-size="12" font-weight="800">{html.escape(badge_txt)}</text>'
        )

    flow_svg = ""
    if sim["flow_active"]:
        flow_svg = (
            f'<path d="M150,62 Q125,44 106,58" fill="none" stroke="{p.protected}" stroke-width="2" '
            'stroke-dasharray="4 3"/>'
            f'<path d="M214,62 Q238,44 256,58" fill="none" stroke="{p.protected}" stroke-width="2" '
            'stroke-dasharray="4 3"/>'
        )

    glow_opacity = "0.55" if p.name == "light" else "0.85"
    return (
        '<svg viewBox="0 0 364 122" width="100%" style="max-height:118px;">'
        "<defs>"
        '<filter id="targetGlow" x="-30%" y="-30%" width="160%" height="160%">'
        '<feDropShadow dx="0" dy="0" stdDeviation="4.5" '
        f'flood-color="{c}" flood-opacity="{glow_opacity}"/>'
        "</filter>"
        "</defs>"
        f"{''.join(drives_svg)}"
        f"{flow_svg}"
        f"{badge_svg}"
        "</svg>"
    )


def _area_chart(
    df: pl.DataFrame,
    y_col: str,
    title: str,
    color: str,
    day: dt.date,
    window: tuple[dt.date, dt.date],
    *,
    y_domain: tuple[float, float] | None = None,
    thresholds: dict[str, float] | None = None,
    events: pl.DataFrame | None = None,
    theme: str | Palette = "dark",
) -> alt.LayerChart:
    p = get_palette(theme)
    c_val = _accent(color, p)
    sliced = df.filter((pl.col("date") >= window[0]) & (pl.col("date") <= window[1]))
    if sliced.is_empty():
        sliced = df
    pdf = sliced.select("date", pl.col(y_col).fill_null(0.0).alias("val")).to_pandas()

    y_enc = (
        alt.Y("val:Q", title=None, scale=alt.Scale(domain=list(y_domain)))
        if y_domain
        else alt.Y("val:Q", title=None, scale=alt.Scale(zero=True))
    )
    x_enc = alt.X(
        "date:T",
        title=None,
        scale=alt.Scale(domain=[window[0].isoformat(), window[1].isoformat()]),
        axis=alt.Axis(format="%b %d", grid=False, labelColor=p.text_muted, labelFontSize=11),
    )

    area = (
        alt.Chart(pdf)
        .mark_area(
            line={"color": c_val, "width": 2.2},
            color=alt.Gradient(
                gradient="linear",
                stops=[
                    alt.GradientStop(color=p.area_stop_0, offset=0),
                    alt.GradientStop(color=c_val, offset=1),
                ],
                x1=1,
                x2=1,
                y1=1,
                y2=0,
            ),
            opacity=0.35 if p.name == "light" else 0.45,
        )
        .encode(
            x=x_enc,
            y=y_enc,
            tooltip=[
                alt.Tooltip("date:T", title="Date", format="%b %d, %Y"),
                alt.Tooltip("val:Q", title=title, format=",.4f" if y_domain else ",.0f"),
            ],
        )
    )

    layers: list[alt.Chart] = [area]

    if thresholds:
        t_rows = [{"tier": k.upper(), "y": v} for k, v in thresholds.items()]
        t_df = pl.DataFrame(t_rows).to_pandas()
        layers.append(
            alt.Chart(t_df)
            .mark_rule(strokeDash=[4, 4], strokeWidth=1.1, opacity=0.75)
            .encode(
                y="y:Q",
                color=alt.Color(
                    "tier:N",
                    scale=alt.Scale(
                        domain=["WARN", "CORDON", "MIGRATE", "DRAIN"],
                        range=[p.warn, p.protected, p.serious, p.critical],
                    ),
                    legend=None,
                ),
            )
        )

    if events is not None and not events.is_empty():
        ev_pdf = (
            events.filter((pl.col("date") >= window[0]) & (pl.col("date") <= window[1]))
            .select("date", "kind")
            .to_pandas()
        )
        if not ev_pdf.empty:
            layers.append(
                alt.Chart(ev_pdf)
                .mark_rule(strokeDash=[2, 2], strokeWidth=1.4, color=p.review, opacity=0.8)
                .encode(x="date:T", tooltip=["date:T", "kind:N"])
            )

    cursor_df = pl.DataFrame({"date": [day]}).to_pandas()
    layers.append(
        alt.Chart(cursor_df)
        .mark_rule(color=p.cursor, strokeWidth=2.0, opacity=0.95)
        .encode(x="date:T")
    )

    return (
        alt.layer(*layers)
        .properties(
            height=240,
            title=alt.Title(title, color=p.text, fontSize=13, anchor="start"),
        )
        .configure(background="transparent")
        .configure_view(strokeWidth=0, fill=p.chart_bg)
        .configure_axis(gridColor=p.axis_grid, tickColor=p.axis_grid, labelColor=p.text_muted)
    )


def _window_for_mode(
    mode: str, dates: list[dt.date], day: dt.date, decisions: list[dt.date]
) -> tuple[dt.date, dt.date]:
    if mode == "Up to Current Day":
        return (dates[0], max(day, dates[1]))
    if mode == "±14d Around Decision" and decisions:
        anchor = next((d for d in decisions if d >= day), decisions[-1])
        return (
            max(dates[0], anchor - dt.timedelta(days=14)),
            min(dates[-1], anchor + dt.timedelta(days=14)),
        )
    return (dates[0], dates[-1])


def _failure_decision_summary(
    st_day: dict[str, Any], info: dict[str, Any], theme: str | Palette = "dark"
) -> tuple[str, str, str]:
    """Summarize the agent's decision relative to the drive's failure."""
    p = get_palette(theme)
    fail_date = info.get("failure_date")
    fail_str = f"{fail_date:%b %d}" if isinstance(fail_date, dt.date) else "No failure in Q3"
    state = st_day["state"]
    tier = st_day["last_action_tier"]
    act_date = st_day["last_action_date"]
    lead = st_day["lead_days"]

    if state == "prevented":
        return (
            f"PREVENTED via {str(tier).upper()} ({lead}d early)",
            f"Acted {act_date:%b %d} before failure on {fail_str} — data moved safely.",
            p.good,
        )
    if state == "warned_failure":
        return (
            "WARNED ONLY — Failed Without Escalation",
            f"Failed {fail_str}; score stayed in warn tier without cordon/migrate/drain.",
            p.serious,
        )
    if state == "false_alarm":
        return (
            f"FALSE ALARM — {str(tier).upper()} on {act_date:%b %d}",
            "No failure occurred within the 30-day label horizon.",
            p.text_muted,
        )
    if state == "review":
        return (
            f"GUARDRAIL STOP — {st_day['blocked_rule']}",
            f"Proposed drain paused for operator approval (failure: {fail_str}).",
            p.review,
        )
    if tier in ("cordon", "migrate", "drain"):
        return (
            f"PROTECTED ({str(tier).upper()} on {act_date:%b %d})",
            f"Drive isolated ahead of expected failure ({fail_str}).",
            p.protected,
        )
    if state == "warned":
        return (
            "ON WATCH (WARN Tier)",
            f"Monitoring closely; dataset failure date: {fail_str}.",
            p.warn,
        )
    return (
        "MONITORING (Nominal)",
        f"Below warn cutoff · dataset failure date: {fail_str}.",
        p.nominal,
    )


theme_name = current_theme()
palette = get_palette(theme_name)
st.markdown(css_for(palette), unsafe_allow_html=True)
bundle = get_bundle()
dates = bundle.dates
n_days = len(dates)

ss = st.session_state
ss.setdefault("drive_id", bundle.curated_drives[0]["drive_id"])
ss.setdefault("day_idx", 0)
ss.setdefault("playing", False)
ss.setdefault("speed", "2×")
ss.setdefault("time_scale", "Full 90 Days")

# Top brand header
st.markdown(
    f'<div class="topbar">'
    f'<div class="brand">DiskGuard · <span>Single-Drive 90-Day MAPE-K Telemetry</span></div>'
    f'<div class="range-pill">{dates[0]:%b %d} – {dates[-1]:%b %d, %Y} · {n_days} days · '
    f'Scorer: {html.escape(bundle.meta["scorer"])}</div></div>',
    unsafe_allow_html=True,
)

# Compact single-row controls bar
drive_options = {
    f"{d['tier_badge']} · {d['drive_id']} — {d['headline']}": d["drive_id"]
    for d in bundle.curated_drives
}

c_drv, c_scale, c_spd, c_play, c_prev, c_next, c_jump, c_scrub, c_theme = st.columns(
    [2.4, 1.1, 0.62, 0.78, 0.42, 0.42, 0.98, 1.55, 0.95], vertical_alignment="bottom"
)
chosen_label = c_drv.selectbox(
    "Hard Disk",
    list(drive_options.keys()),
    index=list(drive_options.values()).index(ss.drive_id)
    if ss.drive_id in drive_options.values()
    else 0,
)
new_drive_id = drive_options[chosen_label]
if new_drive_id != ss.drive_id:
    ss.drive_id = new_drive_id
    ss.day_idx = 0
    ss.playing = False

ss.time_scale = c_scale.selectbox(
    "Window",
    ["Full 90 Days", "Up to Current Day", "±14d Around Decision"],
    index=["Full 90 Days", "Up to Current Day", "±14d Around Decision"].index(ss.time_scale),
)
ss.speed = c_spd.selectbox(
    "Speed", list(SPEEDS.keys()), index=list(SPEEDS.keys()).index(ss.speed)
)

if c_play.button("⏸ Pause" if ss.playing else "▶ Play", type="primary", width="stretch"):
    ss.playing = not ss.playing
    if ss.playing and ss.day_idx >= n_days - 1:
        ss.day_idx = 0
    st.rerun()

if c_prev.button("◀", help="Previous day", width="stretch", disabled=ss.day_idx <= 0):
    ss.playing = False
    ss.day_idx = max(0, ss.day_idx - 1)
    st.rerun()

if c_next.button("▶", help="Next day", width="stretch", disabled=ss.day_idx >= n_days - 1):
    ss.playing = False
    ss.day_idx = min(n_days - 1, ss.day_idx + 1)
    st.rerun()

decisions = sd.key_decision_days(ss.drive_id, bundle)
if c_jump.button("⏭ Decision", width="stretch", disabled=not decisions):
    ss.playing = False
    cur_day = dates[ss.day_idx]
    nxt = next((d for d in decisions if d > cur_day), decisions[0])
    ss.day_idx = dates.index(nxt)
    st.rerun()

day_slider = c_scrub.slider(
    "Day",
    min_value=1,
    max_value=n_days,
    value=ss.day_idx + 1,
    format="Day %d",
)
if day_slider - 1 != ss.day_idx:
    ss.day_idx = day_slider - 1
    ss.playing = False

theme_toggle(c_theme, width="stretch")


@st.fragment(run_every=SPEEDS[ss.speed] if ss.playing else None)
def render_stage() -> None:
    if ss.playing:
        if ss.day_idx < n_days - 1:
            ss.day_idx += 1
        else:
            ss.playing = False

    active_theme = current_theme()
    p = get_palette(active_theme)
    day = dates[ss.day_idx]
    drive_id = ss.drive_id
    info = sd.drive_info(drive_id, bundle)
    st_day = sd.drive_daily_state(drive_id, bundle, day)
    gauges = sd.drive_gauges(drive_id, bundle, day)
    sim = sd.pod_simulation_state(drive_id, bundle, day)
    trace = sd.mapek_trace(drive_id, bundle, day)
    series = sd.drive_series(drive_id, bundle)
    events = sd.drive_events(drive_id, bundle)
    decs = sd.key_decision_days(drive_id, bundle)
    curated_meta = next((d for d in bundle.curated_drives if d["drive_id"] == drive_id), {})

    # Day-basis progress bar with decision milestone dots
    pct = st_day["progress_ratio"] * 100
    dots_html = "".join(
        f'<div class="milestone-dot" title="{d.isoformat()}" '
        f'style="left:{((dates.index(d) + 1) / n_days) * 100:.2f}%;background:{p.review};"></div>'
        for d in decs
        if d in dates
    )
    st.markdown(
        f'<div class="progress-wrap">'
        f'<div class="progress-head">'
        f'<span><strong>Day {st_day["day_number"]} of {n_days}</strong> · {day:%a %b %d, %Y}</span>'
        f'<span style="color:{p.text_muted};">{pct:.0f}% of Q3 · '
        f'{len(decs)} decision milestones</span></div>'
        f'<div class="progress-track">'
        f'<div class="progress-fill" style="width:{pct:.2f}%;"></div>{dots_html}</div></div>',
        unsafe_allow_html=True,
    )

    # Row 1 (WQHD 4 columns): Drive Info | 3 Donut Gauges | Isometric Pod Sim | Decision vs Failure
    row = st_day["today_row"] or st_day["latest_row"] or {}
    poh = row.get("power_on_hours")
    poh_txt = f"{poh:,.0f}h" if poh is not None else "—"
    dc, vault, pod = info.get("datacenter", "—"), info.get("vault", "—"), info.get("pod", "—")
    loc_txt = f"{dc} / {vault} / p{pod}"
    cap_txt = f"{info.get('capacity_gb', 0):,.0f} GB" if info.get("capacity_gb") else "—"

    col_info, col_gauges, col_sim, col_dec = st.columns(
        [0.95, 1.15, 1.15, 1.05], vertical_alignment="top"
    )
    badge_esc = html.escape(curated_meta.get("tier_badge", ""))
    model_esc = html.escape(str(info.get("drive_model", "—")))
    state_color = _accent(st_day["state_color"], p)
    with col_info:
        st.markdown(
            f'<div class="panel">'
            f'<div class="panel-title">Drive Info · {badge_esc}</div>'
            f'<div class="info-grid">'
            f'<div><div class="kv-label">Serial</div>'
            f'<div class="kv-val">{html.escape(drive_id)}</div></div>'
            f'<div><div class="kv-label">Model</div>'
            f'<div class="kv-val">{model_esc}</div></div>'
            f'<div><div class="kv-label">Location</div>'
            f'<div class="kv-val">{html.escape(loc_txt)}</div></div>'
            f'<div><div class="kv-label">Capacity · Age</div>'
            f'<div class="kv-val">{cap_txt} · {poh_txt}</div></div>'
            f'<div><div class="kv-label">State</div><div class="kv-val">'
            f'<span class="state-pill" style="color:{state_color};">'
            f'{html.escape(st_day["state_label"])}</span></div></div>'
            f'<div><div class="kv-label">Lead Time</div>'
            f'<div class="kv-val">{st_day["lead_days"] or "—"} d</div></div>'
            f'</div></div>',
            unsafe_allow_html=True,
        )

    with col_gauges:
        g_cards = []
        for key in ("risk", "guardrails", "trust"):
            g = gauges[key]
            svg = _donut_svg(g["ratio"], g["display"], g["color"], theme=p)
            g_cards.append(
                f'<div class="gauge-card">'
                f'<div class="gauge-title">{html.escape(g["title"])}</div>'
                f"{svg}"
                f'<div class="gauge-sub">{html.escape(g["sub"])}</div></div>'
            )
        st.markdown(
            f'<div class="panel">'
            f'<div class="panel-title">Live Evaluation Gauges ({day:%b %d})</div>'
            f'<div class="gauges-row">{"".join(g_cards)}</div></div>',
            unsafe_allow_html=True,
        )

    with col_sim:
        pod_svg = _isometric_pod_svg(sim, theme=p)
        sim_color = _accent(sim["color"], p)
        bar_pct = sim["progress"] * 100
        st.markdown(
            f'<div class="panel">'
            f'<div class="panel-title">Pod Simulation · 5-Drive Replication Group</div>'
            f'<div class="sim-wrap">{pod_svg}'
            f'<div class="sim-bar-track">'
            f'<div class="sim-bar-fill" '
            f'style="width:{bar_pct:.0f}%;background:{sim_color};"></div>'
            f"</div>"
            f'<div class="sim-caption">{html.escape(sim["label"])}</div>'
            f'</div></div>',
            unsafe_allow_html=True,
        )

    dec_head, dec_sub, dec_color = _failure_decision_summary(st_day, info, theme=p)
    ev_upto = st_day["events_upto"]
    if ev_upto.is_empty():
        ev_html = (
            f'<div style="color:{p.text_muted};font-size:0.75rem;">'
            "No actions triggered yet.</div>"
        )
    else:
        ev_html = "".join(
            f'<div class="event-row">'
            f'<span class="event-date">{e["date"]:%b %d}</span>'
            f'<span><strong>{html.escape(e["kind"].upper())}</strong> · '
            f'{html.escape(e["detail"])}</span></div>'
            for e in ev_upto.tail(3).iter_rows(named=True)
        )
    with col_dec:
        st.markdown(
            f'<div class="panel">'
            f'<div class="panel-title">Agent Decision vs. Failure Outcome</div>'
            f'<div class="decision-box" style="border-left-color:{dec_color};">'
            f'<div class="decision-head">{html.escape(dec_head)}</div>'
            f'<div class="decision-sub">{html.escape(dec_sub)}</div></div>'
            f"{ev_html}</div>",
            unsafe_allow_html=True,
        )

    # Row 2: MAPE-K 6-Stage Pipeline Stepper
    sc_map = status_colors(p)
    cards_html = []
    for step in trace:
        border_c = sc_map.get(step["status"], p.idle)
        cards_html.append(
            f'<div class="mapek-card" style="border-top-color:{border_c};">'
            f'<div class="mapek-stage">{html.escape(step["stage"])}</div>'
            f'<div class="mapek-head">{html.escape(step["headline"])}</div>'
            f'<div class="mapek-detail">{html.escape(step["detail"])}</div></div>'
        )
    st.markdown(
        f'<div class="panel"><div class="panel-title">MAPE-K Agent & Reliability Pipeline</div>'
        f'<div class="mapek-grid">{"".join(cards_html)}</div></div>',
        unsafe_allow_html=True,
    )

    # Row 3: 3-Column Glowing Area Charts
    window = _window_for_mode(ss.time_scale, dates, day, decs)
    c1, c2, c3 = st.columns(3)
    with c1:
        st.altair_chart(
            _area_chart(
                series,
                "p_fail",
                "Failure Risk (p_fail) vs. Tiers",
                p.protected,
                day,
                window,
                y_domain=(0.0, 1.0),
                thresholds=bundle.thresholds,
                events=events,
                theme=p,
            ),
            width="stretch",
        )
    with c2:
        if "reallocated_sector_count" in series.columns:
            st.altair_chart(
                _area_chart(
                    series,
                    "reallocated_sector_count",
                    "Reallocated Sectors (SMART 5)",
                    p.good,
                    day,
                    window,
                    events=events,
                    theme=p,
                ),
                width="stretch",
            )
    with c3:
        third_col = (
            "current_pending_sector_count"
            if "current_pending_sector_count" in series.columns
            and series["current_pending_sector_count"].fill_null(0).sum() > 0
            else "reported_uncorrectable_errors"
        )
        if third_col in series.columns:
            st.altair_chart(
                _area_chart(
                    series,
                    third_col,
                    sd.SMART_LABELS.get(third_col, third_col),
                    p.warn if third_col == "current_pending_sector_count" else p.review,
                    day,
                    window,
                    events=events,
                    theme=p,
                ),
                width="stretch",
            )


render_stage()
