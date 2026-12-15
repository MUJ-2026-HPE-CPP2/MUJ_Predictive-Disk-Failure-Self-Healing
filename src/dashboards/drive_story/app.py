"""Single-Drive 90-Day MAPE-K Story (`make demo-drive-app`).

A Performa-inspired dark telemetry dashboard that plays back a single curated hard
disk's 92-day Q3 2026 journey—showing SMART counters, model `p_fail` scoring,
MAPE-K evaluation, guardrail checks, and Reliability Checker trust scores day by day.
"""

from __future__ import annotations

import datetime as dt
import html
import math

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
.block-container { padding-top: 1.1rem; padding-bottom: 1.5rem; max-width: 1440px; }
.topbar {
  display: flex; align-items: center; justify-content: space-between;
  padding: 0.45rem 0.9rem; margin-bottom: 0.75rem;
  background: #181c22; border: 1px solid #2d333b; border-radius: 8px;
}
.brand { font-size: 1.15rem; font-weight: 700; letter-spacing: 0.01em; color: #e6edf3; }
.brand span { color: #338ced; font-weight: 600; }
.range-pill {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.82rem; color: #9aa4af; background: #111418;
  border: 1px solid #2d333b; border-radius: 6px; padding: 0.22rem 0.6rem;
}
.panel {
  background: #181c22; border: 1px solid #2d333b; border-radius: 8px;
  padding: 0.9rem 1.05rem; margin-bottom: 0.8rem;
}
.panel-title {
  font-size: 0.78rem; font-weight: 600; text-transform: uppercase;
  letter-spacing: 0.06em; color: #8b949e; margin-bottom: 0.65rem;
}
.info-grid {
  display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.55rem 1.25rem;
}
.kv-label { font-size: 0.72rem; color: #8b949e; }
.kv-val {
  font-size: 0.9rem; font-weight: 600; color: #e6edf3;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}
.state-pill {
  display: inline-block; padding: 0.14rem 0.55rem; border-radius: 999px;
  font-size: 0.78rem; font-weight: 600; border: 1px solid currentColor;
}
.gauges-row {
  display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.75rem; align-items: center; text-align: center;
}
.gauge-card {
  background: #13171d; border: 1px solid #262c34; border-radius: 8px;
  padding: 0.55rem 0.4rem;
}
.gauge-title { font-size: 0.76rem; font-weight: 600; color: #c9d1d9; margin-bottom: 0.25rem; }
.gauge-sub { font-size: 0.71rem; color: #8b949e; margin-top: 0.15rem; }
.mapek-grid {
  display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 0.55rem;
}
@media (max-width: 1100px) { .mapek-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
.mapek-card {
  background: #13171d; border: 1px solid #2d333b; border-top-width: 3px;
  border-radius: 7px; padding: 0.55rem 0.65rem; min-height: 88px;
}
.mapek-stage { font-size: 0.72rem; font-weight: 700; color: #8b949e; text-transform: uppercase; }
.mapek-head { font-size: 0.86rem; font-weight: 700; color: #e6edf3; margin: 0.2rem 0 0.15rem; }
.mapek-detail { font-size: 0.74rem; color: #9aa4af; line-height: 1.3; }
.progress-wrap {
  background: #181c22; border: 1px solid #2d333b; border-radius: 8px;
  padding: 0.55rem 0.9rem; margin-bottom: 0.75rem;
}
.progress-head {
  display: flex; justify-content: space-between; align-items: center;
  font-size: 0.82rem; margin-bottom: 0.35rem;
}
.progress-track {
  position: relative; height: 8px; background: #262c34; border-radius: 999px;
}
.progress-fill {
  height: 100%; border-radius: 999px;
  background: linear-gradient(90deg, #2ea043, #338ced);
}
.milestone-dot {
  position: absolute; top: -3px; width: 14px; height: 14px; margin-left: -7px;
  border-radius: 50%; border: 2px solid #181c22;
}
.event-row {
  display: flex; gap: 0.65rem; align-items: baseline;
  padding: 0.4rem 0.55rem; border-bottom: 1px solid #21262d; font-size: 0.84rem;
}
.event-date {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  color: #8b949e; min-width: 64px; font-size: 0.78rem;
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
    r = 42
    c = 2 * math.pi * r
    clamped = max(0.0, min(1.0, ratio))
    dash = clamped * c
    gap = c - dash
    return (
        f'<svg width="112" height="112" viewBox="0 0 112 112">'
        f'<circle cx="56" cy="56" r="{r}" fill="none" stroke="#262c34" stroke-width="11"/>'
        f'<circle cx="56" cy="56" r="{r}" fill="none" stroke="{color}" stroke-width="11" '
        f'stroke-dasharray="{dash:.2f} {gap:.2f}" stroke-linecap="round" '
        f'transform="rotate(-90 56 56)"/>'
        f'<text x="56" y="61" text-anchor="middle" fill="#e6edf3" '
        f'font-size="16" font-weight="700" font-family="ui-monospace, monospace">'
        f'{html.escape(display)}</text></svg>'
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
        axis=alt.Axis(format="%b %d", grid=False, labelColor="#8b949e"),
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
                    legend=alt.Legend(orient="top", title=None),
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
        .mark_rule(color="#e6edf3", strokeWidth=2.0, opacity=0.9)
        .encode(x="date:T")
    )

    return (
        alt.layer(*layers)
        .properties(
            height=205,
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

# Controls bar
drive_options = {
    f"{d['tier_badge']} · {d['drive_id']} — {d['headline']}": d["drive_id"]
    for d in bundle.curated_drives
}
label_by_id = {v: k for k, v in drive_options.items()}

with st.container(border=True):
    c_drv, c_scale, c_spd, c_play, c_prev, c_next, c_jump = st.columns(
        [3.1, 1.5, 0.9, 0.9, 0.7, 0.7, 1.3], vertical_alignment="bottom"
    )
    chosen_label = c_drv.selectbox(
        "Selected Hard Disk (Q3 2026 Curated Tiers)",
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
        "Time Scale",
        ["Full 90 Days", "Up to Current Day", "±14d Around Decision"],
        index=["Full 90 Days", "Up to Current Day", "±14d Around Decision"].index(ss.time_scale),
    )
    ss.speed = c_spd.selectbox(
        "Speed", list(SPEEDS.keys()), index=list(SPEEDS.keys()).index(ss.speed)
    )

    if c_play.button(
        "⏸ Pause" if ss.playing else "▶ Play", type="primary", width="stretch"
    ):
        ss.playing = not ss.playing
        if ss.playing and ss.day_idx >= n_days - 1:
            ss.day_idx = 0
        st.rerun()

    if c_prev.button("◀", help="Previous day", width="stretch", disabled=ss.day_idx <= 0):
        ss.playing = False
        ss.day_idx = max(0, ss.day_idx - 1)
        st.rerun()

    if c_next.button(
        "▶", help="Next day", width="stretch", disabled=ss.day_idx >= n_days - 1
    ):
        ss.playing = False
        ss.day_idx = min(n_days - 1, ss.day_idx + 1)
        st.rerun()

    decisions = sd.key_decision_days(ss.drive_id, bundle)
    if c_jump.button("⏭ Next Decision", width="stretch", disabled=not decisions):
        ss.playing = False
        cur_day = dates[ss.day_idx]
        nxt = next((d for d in decisions if d > cur_day), decisions[0])
        ss.day_idx = dates.index(nxt)
        st.rerun()

    day_slider = st.slider(
        "Day scrubber",
        min_value=1,
        max_value=n_days,
        value=ss.day_idx + 1,
        format="Day %d",
        label_visibility="collapsed",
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
        f'<span style="color:#8b949e;">{pct:.0f}% of Q3 window · '
        f'{len(decs)} decision milestones</span></div>'
        f'<div class="progress-track">'
        f'<div class="progress-fill" style="width:{pct:.2f}%;"></div>{dots_html}</div></div>',
        unsafe_allow_html=True,
    )

    # Current Drive Info + 3 Circular Donut Gauges (Performa-inspired hero card)
    row = st_day["today_row"] or st_day["latest_row"] or {}
    poh = row.get("power_on_hours")
    poh_txt = f"{poh:,.0f} hrs" if poh is not None else "—"
    dc, vault, pod = info.get("datacenter", "—"), info.get("vault", "—"), info.get("pod", "—")
    loc_txt = f"{dc} · {vault} · pod {pod}"
    lead_txt = f"{st_day['lead_days']} days" if st_day["lead_days"] is not None else "—"
    cap_txt = f"{info.get('capacity_gb', 0):,.0f} GB" if info.get("capacity_gb") else "—"

    left_col, right_col = st.columns([1.05, 1.25], vertical_alignment="center")
    badge_esc = html.escape(curated_meta.get("tier_badge", ""))
    model_esc = html.escape(str(info.get("drive_model", "—")))
    with left_col:
        st.markdown(
            f'<div class="panel">'
            f'<div class="panel-title">Current Drive Info · {badge_esc}</div>'
            f'<div class="info-grid">'
            f'<div><div class="kv-label">Drive Serial</div>'
            f'<div class="kv-val">{html.escape(drive_id)}</div></div>'
            f'<div><div class="kv-label">Drive Model</div>'
            f'<div class="kv-val">{model_esc}</div></div>'
            f'<div><div class="kv-label">Location (DC / Vault / Pod)</div>'
            f'<div class="kv-val">{html.escape(loc_txt)}</div></div>'
            f'<div><div class="kv-label">Capacity / Power-On</div>'
            f'<div class="kv-val">{cap_txt} · {poh_txt}</div></div>'
            f'<div><div class="kv-label">Agent State</div><div class="kv-val">'
            f'<span class="state-pill" style="color:{st_day["state_color"]};">'
            f'{html.escape(st_day["state_label"])}</span></div></div>'
            f'<div><div class="kv-label">Warning Lead Time</div>'
            f'<div class="kv-val">{lead_txt}</div></div>'
            f'</div>'
            f'<div style="margin-top:0.55rem;font-size:0.8rem;color:#9aa4af;">'
            f'{html.escape(curated_meta.get("story_note", ""))}</div></div>',
            unsafe_allow_html=True,
        )
    with right_col:
        g_cards = []
        for key in ("risk", "guardrails", "trust"):
            g = gauges[key]
            svg = _donut_svg(g["ratio"], g["display"], g["color"])
            g_cards.append(
                f'<div class="gauge-card">'
                f'<div class="gauge-title">{html.escape(g["title"])}</div>'
                f'{svg}'
                f'<div class="gauge-sub">{html.escape(g["sub"])}</div></div>'
            )
        st.markdown(
            f'<div class="panel">'
            f'<div class="panel-title">Live Evaluation Gauges ({day:%b %d})</div>'
            f'<div class="gauges-row">{"".join(g_cards)}</div></div>',
            unsafe_allow_html=True,
        )

    # MAPE-K 6-Stage Pipeline Stepper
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
        f'<div class="panel"><div class="panel-title">MAPE-K Agent & Reliability Evaluation</div>'
        f'<div class="mapek-grid">{"".join(cards_html)}</div></div>',
        unsafe_allow_html=True,
    )

    # 2-Column Glowing Area Charts
    window = _window_for_mode(ss.time_scale, dates, day, decs)
    c_left, c_right = st.columns(2)
    with c_left:
        st.altair_chart(
            _area_chart(
                series,
                "p_fail",
                "Model Failure Risk (p_fail) vs. Action Tiers",
                "#338ced",
                day,
                window,
                y_domain=(0.0, 1.0),
                thresholds=bundle.thresholds,
                events=events,
            ),
            width="stretch",
        )
        if "current_pending_sector_count" in series.columns:
            st.altair_chart(
                _area_chart(
                    series,
                    "current_pending_sector_count",
                    "Pending Sectors (SMART 197)",
                    "#d29922",
                    day,
                    window,
                    events=events,
                ),
                width="stretch",
            )
    with c_right:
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
        extra_col = next(
            (
                col
                for col in (
                    "reported_uncorrectable_errors",
                    "offline_uncorrectable",
                    "command_timeout",
                )
                if col in series.columns and series[col].fill_null(0).sum() > 0
            ),
            "offline_uncorrectable" if "offline_uncorrectable" in series.columns else None,
        )
        if extra_col:
            st.altair_chart(
                _area_chart(
                    series,
                    extra_col,
                    sd.SMART_LABELS.get(extra_col, extra_col),
                    "#9887ef",
                    day,
                    window,
                    events=events,
                ),
                width="stretch",
            )

    # Chronological Event & Audit Log up to current day
    ev_upto = st_day["events_upto"]
    if ev_upto.is_empty():
        log_html = (
            '<div style="color:#8b949e;font-size:0.84rem;">'
            "No agent or failure events yet up to this day.</div>"
        )
    else:
        rows_html = []
        for e in ev_upto.iter_rows(named=True):
            rows_html.append(
                f'<div class="event-row">'
                f'<span class="event-date">{e["date"]:%b %d}</span>'
                f'<span><strong>{html.escape(e["kind"].upper())}</strong> · '
                f'{html.escape(e["detail"])}</span></div>'
            )
        log_html = "".join(rows_html)
    st.markdown(
        f'<div class="panel">'
        f'<div class="panel-title">Decision & Audit Trail (Up to {day:%b %d})</div>'
        f'{log_html}</div>',
        unsafe_allow_html=True,
    )


render_stage()
