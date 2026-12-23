"""Unit tests for the Single-Drive 90-Day MAPE-K Story view-model helpers."""

from __future__ import annotations

import datetime as dt

from src.dashboards.drive_story import story_data as sd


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
