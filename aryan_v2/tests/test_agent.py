import datetime as dt
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import polars as pl
import pytest
from hpe_v2.agent import Agent, Policy, propose, simulate, confidence, LEVEL

D0 = dt.date(2026, 5, 11)
POL = Policy(p_thresholds=dict(warn=0.1, cordon=0.3, migrate=0.5, drain=0.8), drain_max_ttf_days=7,
             min_confidence=0.5, max_actions_per_day=2, cooldown_days=3)


def day(i): return D0 + dt.timedelta(days=i)


def test_propose_levels_and_drain_needs_short_ttf():
    assert propose(0.05, 30, 1, POL) == 0
    assert propose(0.2, 30, 1, POL) == LEVEL["warn"]
    assert propose(0.4, 30, 1, POL) == LEVEL["cordon"]
    assert propose(0.9, 30, 1, POL) == LEVEL["migrate"]      # far-off failure: no drain
    assert propose(0.9, 3, 1, POL) == LEVEL["drain"]
    assert propose(0.9, None, 1, POL) == LEVEL["migrate"]


def test_low_confidence_caps_at_warn():
    assert propose(0.99, 1, 0.2, POL) == LEVEL["warn"]


def test_drastic_actions_need_approval():
    a = Agent(POL)
    r = a.step(day(0), [("d1", 0.9, 3, 1.0), ("d2", 0.4, 30, 1.0)])
    st = {x["drive"]: x["status"] for x in r}
    assert st == {"d1": "pending_approval", "d2": "executed"}
    assert a.approve_due(day(0), 1) == []
    assert [x["drive"] for x in a.approve_due(day(1), 1)] == ["d1"]


def test_never_approved_stays_pending():
    a = Agent(POL); a.step(day(0), [("d1", 0.9, 3, 1.0)])
    assert a.approve_due(day(10), None) == [] and a.log[0]["status"] == "pending_approval"


def test_max_actions_per_day_keeps_highest_risk():
    a = Agent(POL)
    r = a.step(day(0), [("a", 0.35, 30, 1), ("b", 0.45, 30, 1), ("c", 0.40, 30, 1)])
    by = {x["drive"]: x for x in r}
    assert by["b"]["action"] == by["c"]["action"] == "cordon"
    assert by["a"]["action"] == "warn" and by["a"]["status"] == "capped_to_warn"


def test_cooldown_blocks_repeat_but_allows_escalation():
    a = Agent(POL)
    a.step(day(0), [("d", 0.4, 30, 1)])
    assert a.step(day(1), [("d", 0.4, 30, 1)]) == []                    # cooldown
    assert a.step(day(2), [("d", 0.6, 30, 1)])[0]["action"] == "migrate"  # escalation
    assert a.step(day(3), [("e", 0.2, 30, 1)])[0]["action"] == "warn"
    assert a.step(day(6), [("e", 0.2, 30, 1)])[0]["action"] == "warn"    # after cooldown


def test_executed_drastic_retires_drive():
    a = Agent(Policy(**{**vars(POL), "approval_required": ()}))
    assert a.step(day(0), [("d", 0.9, 2, 1)])[0]["status"] == "executed"
    assert a.step(day(9), [("d", 0.99, 1, 1)]) == []


def _frame():
    rows = []
    for i in range(5):
        # f: fails on day 4 (t counts down), risk rises; h: healthy, one false high-risk day
        rows.append(dict(drive_id="f", date=day(i), p=0.2 + 0.2 * i, ttf=4.0 - i, conf=1.0,
                         label30=1, t=4 - i, event=1))
        rows.append(dict(drive_id="h", date=day(i), p=0.6 if i == 1 else 0.0, ttf=50.0, conf=1.0,
                         label30=0, t=100, event=0))
    return pl.DataFrame(rows)


def test_replay_counts_preempted_and_false_actions():
    res = simulate(_frame(), POL, approve_after_days=0)
    s = res["summary"]
    assert s["failing_drives"] == 1 and s["failures_preempted"] == 1
    assert s["false_actions_cordon_or_stronger"] == 1          # h migrated on day 1
    assert s["placeholder_cost"]["total"] < s["placeholder_cost"]["do_nothing"]


def test_replay_without_approval_preempts_nothing():
    s = simulate(_frame(), POL, approve_after_days=None)["summary"]
    assert s["failures_preempted"] == 0 and s["pending_unapproved"] >= 1


def test_confidence_share_of_days():
    df = pl.DataFrame(dict(drive_id=["a"] * 3, date=[day(0), day(1), day(13)]))
    c = confidence(df)["conf"].to_list()
    assert c[0] == pytest.approx(1 / 14) and c[2] == pytest.approx(3 / 14)
