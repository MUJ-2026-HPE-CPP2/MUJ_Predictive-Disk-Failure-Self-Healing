"""The web frontend's read-only API (src/dashboards/web_api/) on a tiny recorded bundle:
its figures are the replay engine's own, and it never logs a test-set access."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src.dashboards.demo import components as c
from src.dashboards.web_api.app import create_app
from src.dashboards.web_api.service import ReplayService, is_sample
from tests import replay_fixtures as fx


@pytest.fixture
def bundle_dir(tmp_path):
    from pipelines.replay_quarter import record

    data = fx.replay_data(tmp_path)
    out = tmp_path / "bundle"
    record(data, fx.settings(), fx.DEMO_CONFIG, data.scores_dir, out)
    return out


@pytest.fixture
def client(bundle_dir, tmp_path, monkeypatch):
    # Any test-set access while serving would be a bug: fail loudly if one is recorded.
    from src.models import access_log

    def forbidden(*args, **kwargs):
        raise AssertionError("the web API must not record a test-set access")

    monkeypatch.setattr(access_log, "record_test_access", forbidden)
    monkeypatch.setattr(access_log, "record_demo_access", forbidden, raising=False)
    return TestClient(create_app(bundle_dir, static_dir=tmp_path / "no_static"))


def test_figures_match_the_engine(bundle_dir):
    svc = ReplayService(bundle_dir)
    bundle = c.load_bundle(bundle_dir)
    last = len(bundle.dates) - 1
    costs = svc.costs()
    res = svc.results(last, costs)
    timeline = c.costs_of(bundle.events, bundle.dates, costs)
    breakdown = c.savings_breakdown(bundle.events, bundle.dates[last], costs)
    kpis = bundle.days.row(last, named=True)

    assert res["agent"]["net_savings"] == pytest.approx(float(timeline["savings"][last]))
    assert res["agent"]["net_savings"] == pytest.approx(breakdown["savings"])
    assert res["agent"]["net_savings"] == pytest.approx(
        bundle.meta["summary"]["savings_at_default_costs"]
    )
    assert res["agent"]["prevented"] == kpis["prevented"]
    assert res["agent"]["unplanned"] == c.unplanned_failures(kpis)
    assert res["agent"]["false_alarms"] == kpis["false_alarm"]
    # Replace on failure: every real failure at full cost, cost_timeline's own column.
    assert res["reactive"]["cost"] == pytest.approx(float(timeline["reactive"][last]))
    assert res["reactive"]["cost"] == pytest.approx(kpis["failures"] * costs["failure_cost"])
    assert res["failure_mix"] == c.failure_mix(bundle.events, bundle.dates[last])


def test_cost_overrides_follow_savings_breakdown(client, bundle_dir):
    bundle = c.load_bundle(bundle_dir)
    r = client.get("/api/results/4", params={"failure_cost": 9000, "p_save": 0.5})
    assert r.status_code == 200
    body = r.json()
    costs = {**bundle.meta["costs"], "failure_cost": 9000.0, "p_save": 0.5}
    expected = c.savings_breakdown(bundle.events, bundle.dates[4], costs)
    assert body["breakdown"]["savings"] == pytest.approx(expected["savings"])
    assert body["agent"]["net_savings"] == pytest.approx(expected["savings"])


def test_endpoints(client, bundle_dir):
    meta = client.get("/api/meta").json()
    assert meta["sample"] is True  # the fixture's test_scorer, 10 drives
    assert len(meta["dates"]) == 5
    topo = client.get("/api/topology").json()
    assert topo["n"] == meta["n_drives"] == len(topo["drive_id"]) == len(topo["vault"])
    states = client.get("/api/day/0/states")
    assert states.headers["content-type"] == "application/octet-stream"
    assert len(states.content) == topo["n"]
    day = client.get("/api/day/0").json()
    assert day["kpis"]["date"] == meta["dates"][0]
    assert {f["kind"] for f in day["feed"]} <= set(c.EVENT_STYLE)
    assert client.get(f"/api/day/{meta['dates'][1]}").json()["index"] == 1
    tl = client.get("/api/timeline").json()
    assert len(tl["savings"]) == 5
    drive = client.get("/api/drive/A", params={"day": 2}).json()
    assert [s["key"] for s in drive["pipeline"]] == [
        "telemetry",
        "features",
        "model",
        "decision",
        "guardrails",
        "action",
        "outcome",
    ]
    assert client.get("/api/model").status_code == 200
    assert client.get("/api/guardrails/4").json()["rules"]
    assert client.get("/api/day/99").status_code == 404
    assert client.get("/api/drive/NOPE", params={"day": 0}).status_code == 404


def test_bundle_is_left_untouched(client, bundle_dir):
    before = {p.name: p.stat().st_mtime_ns for p in bundle_dir.iterdir()}
    for path in ("/api/meta", "/api/topology", "/api/day/3", "/api/results/3", "/api/model"):
        assert client.get(path).status_code == 200
    assert {p.name: p.stat().st_mtime_ns for p in bundle_dir.iterdir()} == before


def test_is_sample():
    assert is_sample({"scorer": "test_scorer", "summary": {"drives": 400_000}})
    assert is_sample({"scorer": "stack_chrono_h30_seed0", "summary": {"drives": 10}})
    assert not is_sample({"scorer": "stack_chrono_h30_seed0", "summary": {"drives": 300_000}})


def test_missing_bundle(tmp_path):
    with pytest.raises(FileNotFoundError, match="meta.json"):
        ReplayService(tmp_path)


def test_flow_follows_the_recorded_day(client, bundle_dir):
    """The workflow canvas's per-day payload: every agent cycle is a recorded decision,
    in the engine's order, and the ledger is the engine's own running totals."""
    import polars as pl

    from src.dashboards.web_api.flow import DECISION_KINDS, SETTLED_KINDS

    bundle = c.load_bundle(bundle_dir)
    timeline = c.costs_of(bundle.events, bundle.dates, ReplayService(bundle_dir).costs())
    seen_blocked = 0
    for i, day in enumerate(bundle.dates):
        f = client.get(f"/api/flow/{i}").json()
        kpis = bundle.days.row(i, named=True)
        ev = bundle.events.filter(pl.col("date") == day)
        decided = ev.filter(
            pl.col("kind").is_in(list(DECISION_KINDS))
            & ~pl.col("detail").fill_null("").str.contains("(after approval)", literal=True)
        )
        settled = ev.filter(pl.col("kind").is_in(list(SETTLED_KINDS)))
        assert f["counts"]["scored"] == kpis["fleet"]
        assert f["counts"]["at_risk"] == kpis["above"]
        assert f["counts"]["cycles"] == decided.height + settled.height
        # settled reviews first (start of day), then highest score first
        phases = [x["phase"] for x in f["cycles"]]
        assert phases == sorted(phases, key=lambda p: p != "review")
        scores = [x["p_fail"] for x in f["cycles"] if x["phase"] == "decide"]
        assert scores == sorted(scores, reverse=True)
        assert {x["drive_id"] for x in f["cycles"] if x["phase"] == "decide"} == set(
            decided["drive_id"].to_list()
        )
        for x in f["cycles"]:
            if x["route"] == "blocked":
                seen_blocked += 1
                assert x["rules"]
        assert f["ledger"]["prevented"] == kpis["prevented"]
        assert f["ledger"]["unplanned"] == c.unplanned_failures(kpis)
        assert f["ledger"]["net_savings"] == pytest.approx(float(timeline["savings"][i]))
    assert seen_blocked == bundle.events.filter(pl.col("kind") == "review_requested").height
    last = client.get(f"/api/flow/{len(bundle.dates) - 1}").json()
    assert last["ledger"]["net_savings"] == pytest.approx(
        bundle.meta["summary"]["savings_at_default_costs"]
    )
