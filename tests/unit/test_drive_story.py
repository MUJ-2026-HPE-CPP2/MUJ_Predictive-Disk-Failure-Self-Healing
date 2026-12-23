"""Unit tests for the Single-Drive 90-Day MAPE-K Story view-model helpers."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import polars as pl
import pytest

from src.dashboards.drive_story import story_data as sd

CURATED = [
    {
        "drive_id": "2AGME2VY",
        "tier_badge": "WARN",
        "headline": "Put on watch, never escalated before failing",
        "story_note": "Crossed warn cutoff.",
    },
    {
        "drive_id": "ZLW18ESX",
        "tier_badge": "CORDON",
        "headline": "Failure prevented with a cordon",
        "story_note": "Cordoned 30 days early.",
    },
    {
        "drive_id": "VKH9THBX",
        "tier_badge": "MIGRATE",
        "headline": "Failure prevented with a migrate",
        "story_note": "Migrated ahead of failure.",
    },
    {
        "drive_id": "98N0B00WV97G",
        "tier_badge": "MIGRATE · 30D LEAD",
        "headline": "Spotted 30 days early",
        "story_note": "Migrated 30 days before failure.",
    },
    {
        "drive_id": "44G0B019V4MJ",
        "tier_badge": "DRAIN",
        "headline": "Failure prevented with a drain",
        "story_note": "Drained ahead of failure.",
    },
    {
        "drive_id": "ZHZ3EXFH",
        "tier_badge": "DRAIN · GUARDRAIL",
        "headline": "Drain stopped by HARD_MAX_DRAINS",
        "story_note": "Approved by operator next day.",
    },
]


@pytest.fixture(autouse=True)
def _story_bundle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Provide a self-contained 92-day story bundle so tests never need data/demo/."""
    import streamlit as st

    dates = [dt.date(2026, 7, 1) + dt.timedelta(days=k) for k in range(92)]
    thresholds = {"warn": 0.90, "cordon": 0.95, "migrate": 0.98, "drain": 0.995}

    drives = pl.DataFrame(
        [
            {
                "drive_id": d["drive_id"],
                "drive_model": "ST16000NM001G",
                "capacity_gb": 16000.0,
                "datacenter": "phx1",
                "vault": "1000",
                "pod": idx,
            }
            for idx, d in enumerate(CURATED)
        ]
    )

    ts_rows = []
    for d in CURATED:
        for day in dates[:15]:
            ts_rows.append(
                {
                    "drive_id": d["drive_id"],
                    "date": day,
                    "p_fail": 0.996 if d["drive_id"] == "ZHZ3EXFH" else 0.92,
                    "reallocated_sector_count": 4.0,
                    "current_pending_sector_count": 1.0,
                    "power_on_hours": 12000.0,
                }
            )
    timeseries = pl.DataFrame(ts_rows)

    events = pl.DataFrame(
        [
            {
                "drive_id": "2AGME2VY",
                "date": dt.date(2026, 7, 1),
                "kind": "warn",
                "detail": "score >= warn",
                "rules": None,
            },
            {
                "drive_id": "2AGME2VY",
                "date": dt.date(2026, 9, 19),
                "kind": "warned_failure",
                "detail": "failed after warn",
                "rules": None,
            },
            {
                "drive_id": "ZLW18ESX",
                "date": dt.date(2026, 7, 2),
                "kind": "cordon",
                "detail": "cordoned",
                "rules": None,
            },
            {
                "drive_id": "ZLW18ESX",
                "date": dt.date(2026, 8, 1),
                "kind": "prevented",
                "detail": "data safe",
                "rules": None,
            },
            {
                "drive_id": "VKH9THBX",
                "date": dt.date(2026, 7, 5),
                "kind": "migrate",
                "detail": "migrated",
                "rules": None,
            },
            {
                "drive_id": "VKH9THBX",
                "date": dt.date(2026, 8, 1),
                "kind": "prevented",
                "detail": "data safe",
                "rules": None,
            },
            {
                "drive_id": "98N0B00WV97G",
                "date": dt.date(2026, 7, 2),
                "kind": "migrate",
                "detail": "migrated",
                "rules": None,
            },
            {
                "drive_id": "98N0B00WV97G",
                "date": dt.date(2026, 8, 1),
                "kind": "prevented",
                "detail": "data safe",
                "rules": None,
            },
            {
                "drive_id": "44G0B019V4MJ",
                "date": dt.date(2026, 8, 9),
                "kind": "drain",
                "detail": "drained",
                "rules": None,
            },
            {
                "drive_id": "44G0B019V4MJ",
                "date": dt.date(2026, 9, 5),
                "kind": "prevented",
                "detail": "data safe",
                "rules": None,
            },
            {
                "drive_id": "ZHZ3EXFH",
                "date": dt.date(2026, 7, 1),
                "kind": "review_requested",
                "detail": "stopped by HARD_MAX_DRAINS",
                "rules": "HARD_MAX_DRAINS",
            },
            {
                "drive_id": "ZHZ3EXFH",
                "date": dt.date(2026, 7, 2),
                "kind": "review_approved",
                "detail": "approved by operator",
                "rules": None,
            },
            {
                "drive_id": "ZHZ3EXFH",
                "date": dt.date(2026, 7, 2),
                "kind": "drain",
                "detail": "drained",
                "rules": None,
            },
        ]
    )

    bundle_dir = tmp_path / "q3_drive_story"
    bundle_dir.mkdir()
    drives.write_parquet(bundle_dir / "drives.parquet")
    timeseries.write_parquet(bundle_dir / "timeseries.parquet")
    events.write_parquet(bundle_dir / "events.parquet")
    (bundle_dir / "meta.json").write_text(
        json.dumps(
            {
                "scorer": "stack_test",
                "action_thresholds": thresholds,
                "dates": [d.isoformat() for d in dates],
                "curated_drives": CURATED,
            }
        )
    )
    monkeypatch.setattr(sd, "DEFAULT_BUNDLE_DIR", bundle_dir)
    st.cache_resource.clear()
    return bundle_dir


def test_bundle_covers_all_four_action_tiers() -> None:
    bundle = sd.load_story_bundle()
    badges = {d["tier_badge"] for d in bundle.curated_drives}
    assert any("WARN" in b for b in badges)
    assert any("CORDON" in b for b in badges)
    assert any("MIGRATE" in b for b in badges)
    assert any("DRAIN" in b for b in badges)
    assert len(bundle.dates) == 92


def test_warn_drive_stays_warned_until_failure() -> None:
    bundle = sd.load_story_bundle()
    st_mid = sd.drive_daily_state("2AGME2VY", bundle, dt.date(2026, 7, 15))
    assert st_mid["state"] == "warned"
    st_fail = sd.drive_daily_state("2AGME2VY", bundle, dt.date(2026, 9, 19))
    assert st_fail["state"] == "warned_failure"


def test_cordon_migrate_drain_prevented_outcomes() -> None:
    bundle = sd.load_story_bundle()
    assert sd.drive_daily_state("ZLW18ESX", bundle, dt.date(2026, 8, 1))["state"] == "prevented"
    assert sd.drive_daily_state("VKH9THBX", bundle, dt.date(2026, 8, 1))["state"] == "prevented"
    st_mig = sd.drive_daily_state("98N0B00WV97G", bundle, dt.date(2026, 8, 1))
    assert st_mig["state"] == "prevented"
    assert st_mig["lead_days"] == 30
    assert sd.drive_daily_state("44G0B019V4MJ", bundle, dt.date(2026, 9, 5))["state"] == "prevented"


def test_guardrail_stop_and_human_approval_trace() -> None:
    bundle = sd.load_story_bundle()
    day_stop = dt.date(2026, 7, 1)
    st_stop = sd.drive_daily_state("ZHZ3EXFH", bundle, day_stop)
    assert st_stop["review_pending"] is True
    assert st_stop["state"] == "review"

    gauges = sd.drive_gauges("ZHZ3EXFH", bundle, day_stop)
    assert gauges["guardrails"]["display"] == "10 / 11"

    trace = sd.mapek_trace("ZHZ3EXFH", bundle, day_stop)
    assert len(trace) == 6
    assert trace[3]["status"] == "blocked"
    assert "HARD_MAX_DRAINS" in trace[3]["headline"]

    day_ok = dt.date(2026, 7, 2)
    st_ok = sd.drive_daily_state("ZHZ3EXFH", bundle, day_ok)
    assert st_ok["review_approved"] is True
    assert st_ok["state"] == "drain"


def test_pod_simulation_state_transitions() -> None:
    bundle = sd.load_story_bundle()
    sim_active = sd.pod_simulation_state("98N0B00WV97G", bundle, dt.date(2026, 7, 2))
    assert sim_active["state"] == "migrate"
    assert sim_active["flow_active"] is True
    assert 0.0 < sim_active["progress"] < 1.0

    sim_done = sd.pod_simulation_state("98N0B00WV97G", bundle, dt.date(2026, 8, 1))
    assert sim_done["state"] == "prevented"
    assert sim_done["progress"] == 1.0
    assert sim_done["flow_active"] is False


def test_drive_story_theme_toggle_dark_and_light() -> None:
    from pathlib import Path

    from streamlit.testing.v1 import AppTest

    app_path = Path(__file__).resolve().parents[2] / "src" / "dashboards" / "drive_story" / "app.py"
    at = AppTest.from_file(str(app_path), default_timeout=60).run()
    assert not at.exception, [e.message for e in at.exception]
    assert at.session_state.drive_story_theme == "dark"
    assert any("color-scheme: dark" in m.value for m in at.markdown)

    at.session_state.day_idx = 10
    at.run()
    assert not at.exception, [e.message for e in at.exception]

    toggle = next(b for b in at.button if b.label == "Light mode")
    toggle.click().run()
    assert not at.exception, [e.message for e in at.exception]
    assert at.session_state.drive_story_theme == "light"
    assert at.session_state.day_idx == 10
    assert any("color-scheme: light" in m.value for m in at.markdown)
    html_all = "\n".join(m.value for m in at.markdown)
    assert "data-baseweb" not in html_all
    assert "stSelectboxVirtualDropdown" in html_all
    assert "#f6f8fa" in html_all
    assert "#ffffff" in html_all

    toggle_back = next(b for b in at.button if b.label == "Dark mode")
    toggle_back.click().run()
    assert not at.exception, [e.message for e in at.exception]
    assert at.session_state.drive_story_theme == "dark"
    assert at.session_state.day_idx == 10
    assert any("color-scheme: dark" in m.value for m in at.markdown)
