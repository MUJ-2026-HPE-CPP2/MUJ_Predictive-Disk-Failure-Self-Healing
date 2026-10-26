"""Self-healing decision agent + day-by-day replay over the test window.

Input per drive-day: calibrated 30-day failure probability (isotonic, fitted on
VALIDATION rows only), predicted days-to-failure from the AFT model, and a data
confidence score (share of the last 14 days the drive actually reported).
Actions, mildest to most drastic: warn < cordon < migrate < drain.

Guardrails
  * low data confidence  -> at most "warn" (no automated change on thin data)
  * max_actions_per_day  -> cap on new cordon/migrate/drain per day, highest risk first
  * human approval       -> migrate/drain become "pending" and only execute once
                            approved (replay: approve_after_days, None = never)
  * cooldown             -> no repeat of the same-or-milder action on a drive within
                            cooldown_days; escalation to a stronger action is allowed

Thresholds default to the break-even probabilities of the PLACEHOLDER cost table
in evaluate.py (cost of action / failure loss avoided), so they are illustrative,
not tuned to HPE costs.
"""
from dataclasses import dataclass, field
import datetime as dt
import json
import os

import numpy as np
import polars as pl

from .evaluate import LOSS_IF_FAIL, TIERS

LEVEL = {"none": 0, "warn": 1, "cordon": 2, "migrate": 3, "drain": 4}
NAMES = {v: k for k, v in LEVEL.items()}
DRASTIC = {"migrate", "drain"}


@dataclass
class Policy:
    p_thresholds: dict = field(default_factory=lambda: {n: c / (LOSS_IF_FAIL * b) for n, (c, b) in TIERS.items()})
    drain_max_ttf_days: float = 7.0   # drain only if failure predicted within this many days
    min_confidence: float = 0.5
    max_actions_per_day: int = 50
    cooldown_days: int = 7
    approval_required: tuple = ("migrate", "drain")


def propose(p, ttf, conf, pol):
    """Action level the risk alone justifies, after the data-confidence guardrail."""
    lvl = 0
    for name in ("warn", "cordon", "migrate", "drain"):
        if p >= pol.p_thresholds[name]:
            lvl = LEVEL[name]
    if lvl == LEVEL["drain"] and not (ttf is not None and ttf <= pol.drain_max_ttf_days):
        lvl = LEVEL["migrate"]
    if conf < pol.min_confidence:
        lvl = min(lvl, LEVEL["warn"])
    return lvl


class Agent:
    def __init__(self, pol=None):
        self.pol = pol or Policy()
        self.state = {}      # drive -> dict(level, last_day, pending)
        self.log = []

    def step(self, day, rows):
        """rows: iterable of (drive, p, ttf, conf). Returns this day's decisions."""
        pol, out, cands = self.pol, [], []
        for d, p, ttf, conf in rows:
            lvl = propose(p, ttf, conf, pol)
            if lvl == 0:
                continue
            st = self.state.get(d)
            if st is not None:
                if st["retired"]:
                    continue  # already migrated/drained: out of service
                if lvl <= st["level"] and ((day - st["last_day"]).days < pol.cooldown_days or st["pending"]):
                    continue  # cooldown: only escalation is allowed
            cands.append((p, d, lvl, ttf, conf))
        cands.sort(reverse=True)
        n_auto = 0
        for p, d, lvl, ttf, conf in cands:
            name = NAMES[lvl]
            if lvl >= LEVEL["cordon"]:
                if n_auto >= pol.max_actions_per_day:
                    name, lvl, status = "warn", LEVEL["warn"], "capped_to_warn"
                    st = self.state.get(d)
                    if st and st["level"] >= lvl:
                        continue
                else:
                    n_auto += 1
                    status = "pending_approval" if name in pol.approval_required else "executed"
            else:
                status = "executed"
            self.state[d] = dict(level=lvl, last_day=day, pending=status == "pending_approval",
                                 retired=status == "executed" and name in DRASTIC)
            rec = dict(day=day, drive=d, action=name, status=status, p=float(p),
                       ttf=None if ttf is None else float(ttf), conf=float(conf))
            out.append(rec)
        self.log.extend(out)
        return out

    def approve_due(self, day, after_days):
        """Simulated human approvals: pending actions older than after_days execute."""
        done = []
        if after_days is None:
            return done
        for rec in self.log:
            if rec["status"] == "pending_approval" and (day - rec["day"]).days >= after_days:
                rec["status"], rec["executed_day"] = "executed", day
                st = self.state.get(rec["drive"])
                if st and st["level"] == LEVEL[rec["action"]]:
                    st["pending"], st["retired"] = False, True
                done.append(rec)
        return done


def calibrator(val_scores, val_y):
    from sklearn.isotonic import IsotonicRegression
    return IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(val_scores, val_y)


def confidence(df, window=14):
    """Share of the last `window` days on which each drive reported (rows exist)."""
    df = df.sort("drive_id", "date").with_columns(pl.lit(1.0).alias("_one"))
    df = df.with_columns(pl.col("_one").rolling_sum_by("date", window_size=f"{window}d").over("drive_id").alias("_n"))
    return df.with_columns((pl.col("_n") / window).clip(0, 1).alias("conf")).drop("_one", "_n")


def simulate(test, pol=None, approve_after_days=1):
    """test: polars frame drive_id, date, p, ttf, conf, label30, t, event.
    A failing drive = event==1 and failure date (date + t) within test window + 30d.
    Pre-empted = an EXECUTED migrate/drain on it before its failure date."""
    ag = Agent(pol)
    test = test.sort("date")
    fail_day = (test.filter(pl.col("event") == 1)
                .group_by("drive_id").agg((pl.col("date") + pl.duration(days=pl.col("t"))).min().alias("fd")))
    fail_day = dict(zip(fail_day["drive_id"].to_list(), fail_day["fd"].to_list()))
    label_on = {}
    days = sorted(test["date"].unique().to_list())
    per_day = []
    for g in test.partition_by("date", maintain_order=True):
        day = g["date"][0]
        ag.approve_due(day, approve_after_days)
        recs = ag.step(day, zip(g["drive_id"].to_list(), g["p"].to_list(), g["ttf"].to_list(), g["conf"].to_list()))
        lab = dict(zip(g["drive_id"].to_list(), g["label30"].to_list()))
        for r in recs:
            label_on[(r["drive"], r["day"])] = lab.get(r["drive"], 0)
        per_day.append(dict(day=day, n=len(recs), drastic=sum(r["action"] in DRASTIC for r in recs)))
    # outcomes
    failing = {d for d in test.filter(pl.col("label30") == 1)["drive_id"].unique().to_list()}
    best = {}
    for r in ag.log:
        if r["status"] != "executed":
            continue
        ex = r.get("executed_day", r["day"])
        fd = fail_day.get(r["drive"])
        if fd is not None and ex >= fd:
            continue
        best[r["drive"]] = max(best.get(r["drive"], 0), LEVEL[r["action"]])
    pre = {d for d in failing if best.get(d, 0) >= LEVEL["migrate"]}
    acts = [r for r in ag.log if r["action"] != "warn"]
    false_actions = sum(1 for r in acts if label_on.get((r["drive"], r["day"]), 0) == 0)
    action_cost = sum(TIERS[r["action"]][0] for r in ag.log if r["status"] == "executed")
    fail_cost = sum(LOSS_IF_FAIL * (1 - (TIERS[NAMES[best[d]]][1] if best.get(d) else 0)) for d in failing)
    summary = dict(
        days=len(days), drives=int(test["drive_id"].n_unique()), failing_drives=len(failing),
        actions={a: sum(1 for r in ag.log if r["action"] == a) for a in ("warn", "cordon", "migrate", "drain")},
        executed_drastic=sum(1 for r in ag.log if r["action"] in DRASTIC and r["status"] == "executed"),
        pending_unapproved=sum(1 for r in ag.log if r["status"] == "pending_approval"),
        capped_to_warn=sum(1 for r in ag.log if r["status"] == "capped_to_warn"),
        failures_preempted=len(pre), failures_any_action=sum(1 for d in failing if best.get(d, 0) >= 1),
        false_actions_cordon_or_stronger=false_actions,
        placeholder_cost=dict(actions=action_cost, residual_failures=fail_cost, total=action_cost + fail_cost,
                              do_nothing=LOSS_IF_FAIL * len(failing)),
        policy={k: (list(v) if isinstance(v, tuple) else v) for k, v in vars(ag.pol).items()},
        approve_after_days=approve_after_days, cost_table_is_placeholder=True)
    return dict(summary=summary, per_day=pl.DataFrame(per_day), log=ag.log)


def _risk_frame(cfg, split):
    from . import pipeline as P
    return P.load_scores(cfg, split)


def run_replay(cfg, pol=None, approve_after_days=1):
    """Builds calibrated risk from saved predictions (AFT+TCN rank ensemble when
    both exist, else AFT), then replays the test window. Writes agent_* outputs."""
    val, test = _risk_frame(cfg, "val"), _risk_frame(cfg, "test")
    have = [c for c in ("aft", "tcn") if c in test.columns]
    if not have:
        raise RuntimeError("agent needs AFT predictions (pred_aft)")
    def score(df):  # rank of each model's score within the VALIDATION distribution, averaged
        parts = []
        for c in have:
            ref = np.sort(np.nan_to_num(val[c].to_numpy().astype(float)))
            parts.append(np.searchsorted(ref, np.nan_to_num(df[c].to_numpy().astype(float))) / len(ref))
        return np.mean(parts, 0)
    sv, st = score(val), score(test)
    iso = calibrator(sv, val["label30"].to_numpy())
    both = pl.concat([val.select("drive_id", "date"), test.select("drive_id", "date")]).unique()
    conf = confidence(both).select("drive_id", "date", "conf")
    ttf = test["aft_pred_days"].to_numpy() if "aft_pred_days" in test.columns else np.full(test.height, np.nan)
    frame = test.select("drive_id", "date", "label30", "t", "event").with_columns(
        pl.Series("p", iso.predict(st)), pl.Series("ttf", ttf.astype(float))
    ).join(conf, on=["drive_id", "date"], how="left").with_columns(pl.col("conf").fill_null(0.0))
    res = simulate(frame, pol, approve_after_days)
    res["summary"]["risk_source"] = "+".join(have) + " (val-rank ensemble, isotonic-calibrated on validation)"
    os.makedirs(cfg.out, exist_ok=True)
    json.dump(res["summary"], open(os.path.join(cfg.out, "agent_replay.json"), "w"), indent=2, default=str)
    res["per_day"].write_csv(os.path.join(cfg.out, "agent_per_day.csv"))
    pl.DataFrame([{k: (str(v) if isinstance(v, dt.date) else v) for k, v in r.items()} for r in res["log"]]
                 ).write_csv(os.path.join(cfg.out, "agent_actions.csv")) if res["log"] else None
    return res
