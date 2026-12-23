"""Single-Drive 90-Day MAPE-K Story (`make demo-drive-app`).

A Performa-inspired dark telemetry dashboard optimized for WQHD (2560x1440) full-screen
browsers, playing back a curated hard disk's 92-day Q3 2026 journey—SMART counters,
model `p_fail`, isometric pod migration simulation, MAPE-K evaluation, and guardrails.
"""

from __future__ import annotations

import datetime as dt
import html
import math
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

CSS = """
<style>
.stApp { background-color: #111418; color: #e6edf3; }
header[data-testid="stHeader"] { background: transparent; height: 2.2rem; }
.block-container {
  padding-top: 2.35rem; padding-bottom: 0.6rem; padding-left: 1.5rem; padding-right: 1.5rem;
  max-width: 2440px;
}
div[data-testid="stVerticalBlock"] { gap: 0.55rem; }
.topbar {
  display: flex; align-items: center; justify-content: space-between;
  padding: 0.45rem 0.9rem;
  background: #181c22; border: 1px solid #2d333b; border-radius: 8px;
}
.brand { font-size: 1.12rem; font-weight: 700; color: #e6edf3; }
.brand span { color: #338ced; font-weight: 600; }
.range-pill {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.82rem; color: #9aa4af; background: #111418;
  border: 1px solid #2d333b; border-radius: 6px; padding: 0.18rem 0.6rem;
}
.panel {
  background: #181c22; border: 1px solid #2d333b; border-radius: 8px;
  padding: 0.65rem 0.85rem; height: 100%;
}
.panel-title {
  font-size: 0.74rem; font-weight: 700; text-transform: uppercase;
  letter-spacing: 0.06em; color: #8b949e; margin-bottom: 0.45rem;
}
.info-grid {
  display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.4rem 0.9rem;
}
.kv-label { font-size: 0.7rem; color: #8b949e; line-height: 1.15; }
.kv-val {
  font-size: 0.86rem; font-weight: 600; color: #e6edf3; line-height: 1.25;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}
.state-pill {
  display: inline-block; padding: 0.1rem 0.5rem; border-radius: 999px;
  font-size: 0.76rem; font-weight: 600; border: 1px solid currentColor;
}
.gauges-row {
  display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.55rem; align-items: center; text-align: center;
}
.gauge-card {
  background: #13171d; border: 1px solid #262c34; border-radius: 7px;
  padding: 0.45rem 0.3rem;
}
.gauge-title { font-size: 0.74rem; font-weight: 600; color: #c9d1d9; margin-bottom: 0.15rem; }
.gauge-sub { font-size: 0.69rem; color: #8b949e; margin-top: 0.1rem; line-height: 1.2; }
.sim-wrap {
  background: #13171d; border: 1px solid #262c34; border-radius: 7px;
  padding: 0.45rem 0.6rem; text-align: center;
}
.sim-bar-track {
  height: 9px; background: #21262d; border-radius: 999px; overflow: hidden;
  border: 1px solid #30363d; margin: 0.25rem 0 0.2rem;
}
.sim-bar-fill {
  height: 100%; border-radius: 999px; transition: width 0.25s ease;
}
.sim-caption { font-size: 0.73rem; color: #9aa4af; }
.decision-box {
  background: #13171d; border: 1px solid #262c34; border-left-width: 3px;
  border-radius: 6px; padding: 0.45rem 0.6rem; margin-bottom: 0.4rem;
}
.decision-head { font-size: 0.86rem; font-weight: 700; color: #e6edf3; }
.decision-sub { font-size: 0.75rem; color: #9aa4af; margin-top: 0.12rem; line-height: 1.25; }
.event-row {
  display: flex; gap: 0.5rem; align-items: baseline;
  padding: 0.22rem 0; border-bottom: 1px solid #21262d; font-size: 0.76rem;
}
.event-date {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  color: #8b949e; min-width: 50px; font-size: 0.72rem;
}
.mapek-grid {
  display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 0.55rem;
}
.mapek-card {
  background: #13171d; border: 1px solid #2d333b; border-top-width: 3px;
  border-radius: 7px; padding: 0.48rem 0.65rem;
}
.mapek-stage { font-size: 0.7rem; font-weight: 700; color: #8b949e; text-transform: uppercase; }
.mapek-head { font-size: 0.84rem; font-weight: 700; color: #e6edf3; margin: 0.14rem 0 0.08rem; }
.mapek-detail { font-size: 0.72rem; color: #9aa4af; line-height: 1.25; }
.progress-wrap {
  background: #181c22; border: 1px solid #2d333b; border-radius: 8px;
  padding: 0.42rem 0.9rem;
}
.progress-head {
  display: flex; justify-content: space-between; align-items: center;
  font-size: 0.82rem; margin-bottom: 0.28rem;
}
.progress-track {
  position: relative; height: 7px; background: #262c34; border-radius: 999px;
}
.progress-fill {
  height: 100%; border-radius: 999px;
  background: linear-gradient(90deg, #2ea043, #338ced);
}
.milestone-dot {
  position: absolute; top: -3px; width: 13px; height: 13px; margin-left: -6.5px;
  border-radius: 50%; border: 2px solid #181c22;
}
</style>
"""

STATUS_COLORS = {
    "idle": "#30363d",
    "active": "#338ced",
    "warn": "#d29922",
    "blocked": "#9887ef",
    "protected": "#338ced",
    "prevented": "#0aac23",
    "warned_failure": "#f18a59",
}


@st.cache_resource(show_spinner="Loading drive story bundle…")
def get_bundle() -> sd.StoryBundle:
    return sd.load_story_bundle()


def _donut_svg(ratio: float, display: str, color: str) -> str:
    r = 34
    c = 2 * math.pi * r
    clamped = max(0.0, min(1.0, ratio))
    dash = clamped * c
    gap = c - dash
    return (
        f'<svg width="88" height="88" viewBox="0 0 88 88">'
        f'<circle cx="44" cy="44" r="{r}" fill="none" stroke="#262c34" stroke-width="9"/>'
        f'<circle cx="44" cy="44" r="{r}" fill="none" stroke="{color}" stroke-width="9" '
        f'stroke-dasharray="{dash:.2f} {gap:.2f}" stroke-linecap="round" '
        f'transform="rotate(-90 44 44)"/>'
        f'<text x="44" y="49" text-anchor="middle" fill="#e6edf3" '
        f'font-size="13.5" font-weight="700" font-family="ui-monospace, monospace">'
        f"{html.escape(display)}</text></svg>"
    )


def _isometric_hdd_svg(
    x: int, y: int, led_color: str, *, glow: bool = False, dim: bool = False
) -> str:
    """Render one isometric 3D hard disk drive at `(x, y)`."""
    opacity = "0.48" if dim else "1.0"
    filter_attr = ' filter="url(#targetGlow)"' if glow else ""
    stroke_c = led_color if glow else "#334155"
    stroke_w = "1.8" if glow else "1.1"
    return (
        f'<g transform="translate({x},{y})" opacity="{opacity}"{filter_attr}>'
        f'<polygon points="0,14 10,8 10,82 0,88" fill="#1b222c" stroke="#2d3643" stroke-width="1"/>'
        f'<polygon points="0,14 48,0 58,4 10,18" fill="#2b3544" stroke="#374354" stroke-width="1"/>'
        f'<polygon points="10,18 58,4 58,78 10,92" fill="#202834" '
        f'stroke="{stroke_c}" stroke-width="{stroke_w}"/>'
        f'<ellipse cx="34" cy="46" rx="15" ry="19" fill="#2b3647" '
        f'stroke="#3c4a60" stroke-width="1"/>'
        f'<ellipse cx="34" cy="46" rx="5" ry="6.5" fill="#181f29"/>'
        f'<line x1="22" y1="68" x2="33" y2="48" stroke="#94a3b8" '
        f'stroke-width="2.2" stroke-linecap="round"/>'
        f'<polygon points="14,68 25,65 27,76 16,80" fill="{led_color}"/>'
        f"</g>"
    )


def _isometric_pod_svg(sim: dict[str, Any]) -> str:
    """Render a 5-drive isometric pod array with the target drive in the center bay."""
    state = sim["state"]
    c = sim["color"]
    dim_center = state == "prevented"
    glow_center = state != "healthy"

    badge_map = {
        "warned": ("!", "#d29922"),
        "review": ("✋", "#9887ef"),
        "cordon": ("🔒", "#338ced"),
        "migrate": ("⇄", "#338ced"),
        "drain": ("⏏", "#dc3c3d"),
        "prevented": ("✓", "#0aac23"),
        "warned_failure": ("!", "#dc3c3d"),
    }
    badge_txt, badge_bg = badge_map.get(state, ("", ""))

    drives_svg = [
        _isometric_hdd_svg(12, 24, "#0aac23"),
        _isometric_hdd_svg(82, 24, "#0aac23"),
        _isometric_hdd_svg(152, 20, c, glow=glow_center, dim=dim_center),
        _isometric_hdd_svg(222, 24, "#0aac23"),
        _isometric_hdd_svg(292, 24, "#0aac23"),
    ]

    badge_svg = ""
    if badge_txt:
        badge_svg = (
            f'<circle cx="186" cy="14" r="11" fill="{badge_bg}" stroke="#13171d" stroke-width="2"/>'
            f'<text x="186" y="18.5" text-anchor="middle" fill="#ffffff" '
            f'font-size="12" font-weight="800">{html.escape(badge_txt)}</text>'
        )

    flow_svg = ""
    if sim["flow_active"]:
        flow_svg = (
            '<path d="M150,62 Q125,44 106,58" fill="none" stroke="#338ced" stroke-width="2" '
            'stroke-dasharray="4 3"/>'
            '<path d="M214,62 Q238,44 256,58" fill="none" stroke="#338ced" stroke-width="2" '
            'stroke-dasharray="4 3"/>'
        )

    return (
        '<svg viewBox="0 0 364 122" width="100%" style="max-height:118px;">'
        "<defs>"
        '<filter id="targetGlow" x="-30%" y="-30%" width="160%" height="160%">'
        '<feDropShadow dx="0" dy="0" stdDeviation="4.5" '
        f'flood-color="{c}" flood-opacity="0.85"/>'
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
) -> alt.LayerChart:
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
        axis=alt.Axis(format="%b %d", grid=False, labelColor="#8b949e", labelFontSize=11),
    )

    area = (
        alt.Chart(pdf)
        .mark_area(
            line={"color": color, "width": 2.2},
            color=alt.Gradient(
                gradient="linear",
                stops=[
                    alt.GradientStop(color="#111418", offset=0),
                    alt.GradientStop(color=color, offset=1),
                ],
                x1=1,
                x2=1,
                y1=1,
                y2=0,
            ),
            opacity=0.45,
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
                        range=["#d29922", "#338ced", "#f18a59", "#dc3c3d"],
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
                .mark_rule(strokeDash=[2, 2], strokeWidth=1.4, color="#9887ef", opacity=0.8)
                .encode(x="date:T", tooltip=["date:T", "kind:N"])
            )

    cursor_df = pl.DataFrame({"date": [day]}).to_pandas()
    layers.append(
        alt.Chart(cursor_df)
        .mark_rule(color="#e6edf3", strokeWidth=2.0, opacity=0.95)
        .encode(x="date:T")
    )

    return (
        alt.layer(*layers)
        .properties(
            height=240,
            title=alt.Title(title, color="#e6edf3", fontSize=13, anchor="start"),
        )
        .configure_view(strokeWidth=0, fill="#181c22")
        .configure_axis(gridColor="#262c34", tickColor="#262c34", labelColor="#8b949e")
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
    st_day: dict[str, Any], info: dict[str, Any]
) -> tuple[str, str, str]:
    """Summarize the agent's decision relative to the drive's failure."""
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
            "#0aac23",
        )
    if state == "warned_failure":
        return (
            "WARNED ONLY — Failed Without Escalation",
            f"Failed {fail_str}; score stayed in warn tier without cordon/migrate/drain.",
            "#f18a59",
        )
    if state == "false_alarm":
        return (
            f"FALSE ALARM — {str(tier).upper()} on {act_date:%b %d}",
            "No failure occurred within the 30-day label horizon.",
            "#8b949e",
        )
    if state == "review":
        return (
            f"GUARDRAIL STOP — {st_day['blocked_rule']}",
            f"Proposed drain paused for operator approval (failure: {fail_str}).",
            "#9887ef",
        )
    if tier in ("cordon", "migrate", "drain"):
        return (
            f"PROTECTED ({str(tier).upper()} on {act_date:%b %d})",
            f"Drive isolated ahead of expected failure ({fail_str}).",
            "#338ced",
        )
    if state == "warned":
        return (
            "ON WATCH (WARN Tier)",
            f"Monitoring closely; dataset failure date: {fail_str}.",
            "#d29922",
        )
    return (
        "MONITORING (Nominal)",
        f"Below warn cutoff · dataset failure date: {fail_str}.",
        "#2ea043",
    )


st.markdown(CSS, unsafe_allow_html=True)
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

c_drv, c_scale, c_spd, c_play, c_prev, c_next, c_jump, c_scrub = st.columns(
    [2.6, 1.2, 0.65, 0.8, 0.45, 0.45, 1.05, 1.8], vertical_alignment="bottom"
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


@st.fragment(run_every=SPEEDS[ss.speed] if ss.playing else None)
def render_stage() -> None:
    if ss.playing:
        if ss.day_idx < n_days - 1:
            ss.day_idx += 1
        else:
            ss.playing = False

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
        f'style="left:{((dates.index(d) + 1) / n_days) * 100:.2f}%;background:#9887ef;"></div>'
        for d in decs
        if d in dates
    )
    st.markdown(
        f'<div class="progress-wrap">'
        f'<div class="progress-head">'
        f'<span><strong>Day {st_day["day_number"]} of {n_days}</strong> · {day:%a %b %d, %Y}</span>'
        f'<span style="color:#8b949e;">{pct:.0f}% of Q3 · '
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
            f'<span class="state-pill" style="color:{st_day["state_color"]};">'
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
            svg = _donut_svg(g["ratio"], g["display"], g["color"])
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
        pod_svg = _isometric_pod_svg(sim)
        bar_pct = sim["progress"] * 100
        st.markdown(
            f'<div class="panel">'
            f'<div class="panel-title">Pod Simulation · 5-Drive Replication Group</div>'
            f'<div class="sim-wrap">{pod_svg}'
            f'<div class="sim-bar-track">'
            f'<div class="sim-bar-fill" '
            f'style="width:{bar_pct:.0f}%;background:{sim["color"]};"></div>'
            f"</div>"
            f'<div class="sim-caption">{html.escape(sim["label"])}</div>'
            f'</div></div>',
            unsafe_allow_html=True,
        )

    dec_head, dec_sub, dec_color = _failure_decision_summary(st_day, info)
    ev_upto = st_day["events_upto"]
    if ev_upto.is_empty():
        ev_html = '<div style="color:#8b949e;font-size:0.75rem;">No actions triggered yet.</div>'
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
    cards_html = []
    for step in trace:
        border_c = STATUS_COLORS.get(step["status"], "#30363d")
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
                "#338ced",
                day,
                window,
                y_domain=(0.0, 1.0),
                thresholds=bundle.thresholds,
                events=events,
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
                    "#0aac23",
                    day,
                    window,
                    events=events,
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
                    "#d29922" if third_col == "current_pending_sector_count" else "#9887ef",
                    day,
                    window,
                    events=events,
                ),
                width="stretch",
            )


render_stage()
