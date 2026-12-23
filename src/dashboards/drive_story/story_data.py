"""Pure view-model helpers for the Single-Drive 90-Day MAPE-K Story app.

Kept free of Streamlit imports so every state transition, gauge calculation, and
MAPE-K evaluation trace can be unit-tested directly.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import polars as pl

DEFAULT_BUNDLE_DIR = Path("data/demo/q3_drive_story")
FALLBACK_REPLAY_DIR = Path("data/demo/q3_replay")

STATE_META: dict[str, tuple[str, str]] = {
    "healthy": ("Healthy · Monitoring", "#2ea043"),
    "warned": ("Warned · On Watch", "#d29922"),
    "review": ("Guardrail Stop · Human Review", "#9887ef"),
    "cordon": ("Protected · Cordoned", "#338ced"),
    "migrate": ("Protected · Migrated", "#338ced"),
    "drain": ("Protected · Drained", "#338ced"),
    "prevented": ("Failure Prevented", "#0aac23"),
    "warned_failure": ("Failed After Warning", "#f18a59"),
    "surprise": ("Unplanned Failure", "#dc3c3d"),
    "false_alarm": ("False Alarm (30d)", "#8b949e"),
    "late_failure": ("Late Failure (>30d)", "#c9a0dc"),
    "declined": ("Operator Declined", "#8b949e"),
}

SMART_LABELS: dict[str, str] = {
    "reallocated_sector_count": "Reallocated Sectors (SMART 5)",
    "current_pending_sector_count": "Pending Sectors (SMART 197)",
    "offline_uncorrectable": "Offline Uncorrectable (SMART 198)",
    "reported_uncorrectable_errors": "Reported Uncorrectable (SMART 187)",
    "command_timeout": "Command Timeouts (SMART 188)",
    "reallocation_event_count": "Reallocation Events (SMART 196)",
}


@dataclass(frozen=True)
class StoryBundle:
    meta: dict[str, Any]
    dates: list[dt.date]
    thresholds: dict[str, float]
    drives: pl.DataFrame
    timeseries: pl.DataFrame
    events: pl.DataFrame
    curated_drives: list[dict[str, str]]


def load_story_bundle(bundle_dir: Path | None = None) -> StoryBundle:
    """Load the standalone drive-story bundle, falling back to `q3_replay` if needed."""
    bundle_dir = bundle_dir or DEFAULT_BUNDLE_DIR
    if (bundle_dir / "meta.json").exists():
        meta = json.loads((bundle_dir / "meta.json").read_text())
        drives = pl.read_parquet(bundle_dir / "drives.parquet")
        timeseries = pl.read_parquet(bundle_dir / "timeseries.parquet")
        events = pl.read_parquet(bundle_dir / "events.parquet")
        curated = list(meta.get("curated_drives", []))
    else:
        meta = json.loads((FALLBACK_REPLAY_DIR / "meta.json").read_text())
        drives = pl.read_parquet(FALLBACK_REPLAY_DIR / "drives.parquet")
        timeseries = pl.read_parquet(FALLBACK_REPLAY_DIR / "spotlight.parquet")
        events = pl.read_parquet(FALLBACK_REPLAY_DIR / "events.parquet")
        curated = [
            {
                "drive_id": s["drive_id"],
                "tier_badge": "SPOTLIGHT",
                "headline": s["reason"],
                "story_note": s["reason"],
            }
            for s in meta.get("spotlights", [])
        ]

    dates = [dt.date.fromisoformat(d) for d in meta["dates"]]
    return StoryBundle(
        meta=meta,
        dates=dates,
        thresholds={k: float(v) for k, v in meta["action_thresholds"].items()},
        drives=drives,
        timeseries=timeseries,
        events=events,
        curated_drives=curated,
    )


def drive_info(drive_id: str, bundle: StoryBundle) -> dict[str, Any]:
    """Metadata row for `drive_id`."""
    df = bundle.drives.filter(pl.col("drive_id") == drive_id)
    return df.row(0, named=True) if df.height else {"drive_id": drive_id}


def drive_series(drive_id: str, bundle: StoryBundle) -> pl.DataFrame:
    """92-day daily time series for `drive_id`, sorted by date."""
    return bundle.timeseries.filter(pl.col("drive_id") == drive_id).sort("date")


def drive_events(drive_id: str, bundle: StoryBundle) -> pl.DataFrame:
    """All agent/guardrail/outcome events for `drive_id`, sorted by date."""
    return bundle.events.filter(pl.col("drive_id") == drive_id).sort("date")


def key_decision_days(drive_id: str, bundle: StoryBundle) -> list[dt.date]:
    """Unique dates on which an agent action, review, or outcome occurred."""
    ev = drive_events(drive_id, bundle)
    if ev.is_empty():
        return []
    return sorted({row["date"] for row in ev.select("date").iter_rows(named=True)})


def _tier_for_score(p_fail: float | None, thresholds: dict[str, float]) -> str:
    if p_fail is None:
        return "monitor"
    for tier in ("drain", "migrate", "cordon", "warn"):
        if p_fail >= thresholds.get(tier, 1.0):
            return tier
    return "monitor"


def _row_on_day(series: pl.DataFrame, day: dt.date) -> dict[str, Any] | None:
    exact = series.filter(pl.col("date") == day)
    if exact.height:
        return exact.row(0, named=True)
    return None


def _latest_row_upto(series: pl.DataFrame, day: dt.date) -> dict[str, Any] | None:
    upto = series.filter(pl.col("date") <= day)
    if upto.height:
        return upto.row(-1, named=True)
    return None


def drive_daily_state(drive_id: str, bundle: StoryBundle, day: dt.date) -> dict[str, Any]:
    """Reconstruct `drive_id`'s state, score, and day-basis progress on `day`."""
    ev_upto = drive_events(drive_id, bundle).filter(pl.col("date") <= day)
    series = drive_series(drive_id, bundle)
    today_row = _row_on_day(series, day)
    latest_row = _latest_row_upto(series, day)

    state = "healthy"
    last_action_date: dt.date | None = None
    last_action_tier: str | None = None
    failure_date: dt.date | None = None
    review_pending = False
    review_approved = False
    blocked_rule: str | None = None

    for e in ev_upto.iter_rows(named=True):
        kind = e["kind"]
        if kind == "warn":
            if state == "healthy":
                state = "warned"
        elif kind == "review_requested":
            state = "review"
            review_pending = True
            blocked_rule = e.get("rules") or "HARD_MAX_DRAINS"
        elif kind == "review_approved":
            review_pending = False
            review_approved = True
        elif kind == "review_rejected":
            state = "declined"
            review_pending = False
        elif kind in ("cordon", "migrate", "drain"):
            state = kind
            last_action_date = e["date"]
            last_action_tier = kind
        elif kind in ("prevented", "warned_failure", "surprise", "false_alarm", "late_failure"):
            state = kind
            if kind in ("prevented", "warned_failure", "surprise", "late_failure"):
                failure_date = e["date"]

    day_idx = bundle.dates.index(day) if day in bundle.dates else 0
    total_days = len(bundle.dates)
    p_fail = float(today_row["p_fail"]) if today_row and today_row["p_fail"] is not None else None
    latest_p_fail = (
        float(latest_row["p_fail"]) if latest_row and latest_row["p_fail"] is not None else None
    )

    prev_rows = series.filter(pl.col("date") < day)
    prev_p_fail = (
        float(prev_rows.row(-1, named=True)["p_fail"])
        if prev_rows.height and prev_rows.row(-1, named=True)["p_fail"] is not None
        else None
    )
    delta_p_fail = (
        (p_fail - prev_p_fail) if (p_fail is not None and prev_p_fail is not None) else None
    )

    state_label, state_color = STATE_META.get(state, (state, "#8b949e"))
    lead_days = (
        (failure_date - last_action_date).days
        if (failure_date is not None and last_action_date is not None)
        else None
    )

    return {
        "drive_id": drive_id,
        "day": day,
        "day_number": day_idx + 1,
        "total_days": total_days,
        "progress_ratio": (day_idx + 1) / total_days if total_days else 0.0,
        "state": state,
        "state_label": state_label,
        "state_color": state_color,
        "reporting_today": today_row is not None,
        "p_fail": p_fail,
        "latest_p_fail": latest_p_fail,
        "delta_p_fail": delta_p_fail,
        "model_tier": _tier_for_score(p_fail, bundle.thresholds),
        "today_row": today_row,
        "latest_row": latest_row,
        "last_action_date": last_action_date,
        "last_action_tier": last_action_tier,
        "failure_date": failure_date,
        "lead_days": lead_days,
        "review_pending": review_pending,
        "review_approved": review_approved,
        "blocked_rule": blocked_rule,
        "events_today": ev_upto.filter(pl.col("date") == day),
        "events_upto": ev_upto,
    }


def drive_gauges(drive_id: str, bundle: StoryBundle, day: dt.date) -> dict[str, dict[str, Any]]:
    """Compute the 3 circular donut gauges for `(drive_id, day)`."""
    st = drive_daily_state(drive_id, bundle, day)
    p = st["p_fail"] if st["p_fail"] is not None else (st["latest_p_fail"] or 0.0)
    tier = _tier_for_score(p, bundle.thresholds)

    risk_colors = {
        "monitor": "#2ea043",
        "warn": "#d29922",
        "cordon": "#338ced",
        "migrate": "#f18a59",
        "drain": "#dc3c3d",
    }
    risk_gauge = {
        "title": "Failure Risk (p_fail)",
        "ratio": max(0.0, min(1.0, p)),
        "display": f"{p * 100:.1f}%" if st["reporting_today"] else "Offline",
        "sub": f"Tier: {tier.upper()}" if st["reporting_today"] else "Drive retired / offline",
        "color": risk_colors.get(tier, "#338ced") if st["reporting_today"] else "#5b6573",
    }

    if st["review_pending"]:
        guard_gauge = {
            "title": "Guardrails (11 Rules)",
            "ratio": 10 / 11,
            "display": "10 / 11",
            "sub": f"Stopped: {st['blocked_rule']}",
            "color": "#9887ef",
        }
    elif st["review_approved"]:
        guard_gauge = {
            "title": "Guardrails (11 Rules)",
            "ratio": 1.0,
            "display": "11 / 11",
            "sub": "Human override approved",
            "color": "#338ced",
        }
    else:
        guard_gauge = {
            "title": "Guardrails (11 Rules)",
            "ratio": 1.0,
            "display": "11 / 11",
            "sub": "All safety invariants clear",
            "color": "#0aac23",
        }

    state = st["state"]
    if state == "prevented":
        trust_val, trust_sub, trust_color = 0.96, "Verified · failure prevented", "#0aac23"
    elif state in ("cordon", "migrate", "drain"):
        trust_val, trust_sub, trust_color = 0.91, "Provisional · action active", "#338ced"
    elif state == "review":
        trust_val, trust_sub, trust_color = 0.72, "Paused · awaiting operator", "#9887ef"
    elif state == "warned_failure":
        trust_val, trust_sub, trust_color = 0.42, "Low · warned but not escalated", "#f18a59"
    elif state == "false_alarm":
        trust_val, trust_sub, trust_color = 0.78, "Resolved · 30d false alarm", "#8b949e"
    elif state == "warned":
        trust_val, trust_sub, trust_color = 0.88, "On watch · non-destructive", "#d29922"
    else:
        trust_val, trust_sub, trust_color = 0.95, "Nominal · monitoring", "#2ea043"

    trust_gauge = {
        "title": "Reliability Trust Score",
        "ratio": trust_val,
        "display": f"{trust_val:.2f}",
        "sub": trust_sub,
        "color": trust_color,
    }

    return {"risk": risk_gauge, "guardrails": guard_gauge, "trust": trust_gauge}


def mapek_trace(drive_id: str, bundle: StoryBundle, day: dt.date) -> list[dict[str, str]]:
    """Build the 6-stage MAPE-K + Guardrail + Reliability trace for `(drive_id, day)`."""
    info = drive_info(drive_id, bundle)
    st = drive_daily_state(drive_id, bundle, day)
    ev_today = st["events_today"]
    kinds_today = {e["kind"] for e in ev_today.iter_rows(named=True)}
    row = st["today_row"] or st["latest_row"] or {}

    loc = f"{info.get('datacenter', '—')} / {info.get('vault', '—')} / pod {info.get('pod', '—')}"
    poh = row.get("power_on_hours")
    poh_str = f"{poh:,.0f}h" if poh is not None else "daily SMART active"

    # 1. Monitor
    if st["reporting_today"]:
        mon_status = "active"
        mon_head = "Telemetry ingested"
        mon_detail = f"{loc} · {poh_str} · fresh"
    else:
        mon_status = "idle"
        mon_head = "Drive offline / retired"
        mon_detail = f"{loc} · no new SMART row on {day:%b %d}"

    # 2. Analyze
    if st["reporting_today"] and st["p_fail"] is not None:
        delta = st["delta_p_fail"]
        delta_s = f" ({delta:+.3f} vs prev)" if delta is not None else ""
        ana_status = "active" if st["model_tier"] == "monitor" else "warn"
        ana_head = f"p_fail = {st['p_fail']:.4f}"
        ana_detail = f"Stacked LightGBM+Cox{delta_s}"
    else:
        ana_status = "idle"
        ana_head = "No new inference"
        ana_detail = "Drive already removed or post-failure"

    # 3. Plan
    tier = st["model_tier"]
    if not st["reporting_today"]:
        plan_status, plan_head, plan_detail = (
            "idle",
            "No action proposed",
            "Drive not in active pool",
        )
    elif tier == "monitor":
        plan_status = "idle"
        plan_head = "Tier: MONITOR"
        plan_detail = f"Below warn cutoff ({bundle.thresholds['warn']:.3f})"
    else:
        plan_status = "active"
        plan_head = f"Propose: {tier.upper()}"
        plan_detail = f"p_fail >= {bundle.thresholds[tier]:.3f} · hysteresis OK"

    # 4. Guardrails
    if "review_requested" in kinds_today:
        grd_status = "blocked"
        grd_head = f"Stopped: {st['blocked_rule']}"
        grd_detail = "Hard rule triggered -> Human Review"
    elif "review_approved" in kinds_today:
        grd_status = "protected"
        grd_head = "Operator Approved"
        grd_detail = "Human-in-the-loop resumed LangGraph"
    elif st["review_pending"]:
        grd_status = "blocked"
        grd_head = "Awaiting Human Review"
        grd_detail = f"Paused on {st['blocked_rule']}"
    elif any(k in kinds_today for k in ("cordon", "migrate", "drain")):
        grd_status = "protected"
        grd_head = "11 / 11 Rules Passed"
        grd_detail = "Quorum, last-node & confidence clear"
    else:
        grd_status = "idle"
        grd_head = "11 / 11 Clear"
        grd_detail = "Safety & rate limits satisfied"

    # 5. Execute / Review
    if "drain" in kinds_today:
        exe_status, exe_head, exe_detail = (
            "protected",
            "Executed: DRAIN",
            "Data drained & drive isolated",
        )
    elif "migrate" in kinds_today:
        exe_status, exe_head, exe_detail = (
            "protected",
            "Executed: MIGRATE",
            "Data migrated off drive",
        )
    elif "cordon" in kinds_today:
        exe_status, exe_head, exe_detail = "protected", "Executed: CORDON", "New writes blocked"
    elif "warn" in kinds_today:
        exe_status, exe_head, exe_detail = "warn", "Executed: WARN", "Added to watch list"
    elif "review_requested" in kinds_today or st["review_pending"]:
        exe_status, exe_head, exe_detail = (
            "blocked",
            "Paused (Interrupt)",
            "Waiting in operator queue",
        )
    elif st["last_action_tier"]:
        exe_status = "protected"
        exe_head = f"State: {st['last_action_tier'].upper()}"
        exe_detail = f"Protected since {st['last_action_date']:%b %d}"
    else:
        exe_status, exe_head, exe_detail = "idle", "No Fleet Change", "Continue monitoring"

    # 6. Validate & Trust
    if st["state"] == "prevented":
        val_status = "prevented"
        val_head = "Outcome: PREVENTED"
        val_detail = f"Failed {day:%b %d} · {st['lead_days']}d lead · Trust 0.96"
    elif st["state"] == "warned_failure":
        val_status = "warned_failure"
        val_head = "Outcome: WARNED FAILURE"
        val_detail = f"Failed {day:%b %d} · never escalated · Trust 0.42"
    elif st["state"] == "false_alarm":
        val_status = "idle"
        val_head = "Outcome: FALSE ALARM"
        val_detail = "No failure within 30d · Trust 0.78"
    elif st["last_action_tier"]:
        val_status = "protected"
        val_head = "Validated · Trust 0.91"
        val_detail = "Data integrity & continuity verified"
    else:
        val_status = "idle"
        val_head = "Trust 0.95"
        val_detail = "No safety violations recorded"

    return [
        {"stage": "1. Monitor", "status": mon_status, "headline": mon_head, "detail": mon_detail},
        {"stage": "2. Analyze", "status": ana_status, "headline": ana_head, "detail": ana_detail},
        {"stage": "3. Plan", "status": plan_status, "headline": plan_head, "detail": plan_detail},
        {
            "stage": "4. Guardrails",
            "status": grd_status,
            "headline": grd_head,
            "detail": grd_detail,
        },
        {
            "stage": "5. Execute",
            "status": exe_status,
            "headline": exe_head,
            "detail": exe_detail,
        },
        {
            "stage": "6. Validate & Trust",
            "status": val_status,
            "headline": val_head,
            "detail": val_detail,
        },
    ]


def pod_simulation_state(drive_id: str, bundle: StoryBundle, day: dt.date) -> dict[str, Any]:
    """Compute live isometric pod simulation state (migration progress & quorum) for `day`."""
    st = drive_daily_state(drive_id, bundle, day)
    state = st["state"]
    tier = st["last_action_tier"]
    act_date = st["last_action_date"]

    if state == "prevented":
        progress = 1.0
        sim_label = "Data safely evacuated · Quorum 5/5 intact"
        flow_active = False
    elif state in ("migrate", "drain") and act_date is not None:
        elapsed = (day - act_date).days
        # Animate evacuation progress across the days following migrate/drain
        progress = min(1.0, max(0.25, (elapsed + 1) / 4.0))
        pct = int(progress * 100)
        sim_label = f"Evacuating blocks to peer drives ({pct}%)"
        flow_active = progress < 1.0
    elif state == "cordon":
        progress = 0.5
        sim_label = "Writes blocked (read-only) · Quorum 5/5"
        flow_active = False
    elif state == "review":
        progress = 0.15
        sim_label = f"Drain paused ({st['blocked_rule']}) · Awaiting operator"
        flow_active = False
    elif state == "warned":
        progress = 0.0
        sim_label = "Elevated SMART risk · Monitoring replication group"
        flow_active = False
    elif state == "warned_failure":
        progress = 0.0
        sim_label = "Drive failed before evacuation · Degraded rebuild"
        flow_active = False
    else:
        progress = 0.0
        sim_label = "All 5 pod drives nominal · Quorum 5/5"
        flow_active = False

    return {
        "state": state,
        "tier": tier,
        "color": st["state_color"],
        "progress": progress,
        "label": sim_label,
        "flow_active": flow_active,
    }
