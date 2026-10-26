"""CLEAN rerun (2026-10-26). Headless, resumable, background-safe:

  nohup python /content/src/run_clean.py > .../hpe_v2_clean/run.log 2>&1 &

Writes ONLY under <HPE_ROOT>/hpe_v2_clean. Old runs are read, never written.
Differences from run_leakfix.py (leakfix v1):
  * NOTHING model-derived is copied. Only drives.parquet (raw per-drive table:
    first/last/fail date, model) is copied from the old work dir.
  * drive family is recomputed from drives first seen <= train_last only
    (features.train_families) and used by the anomaly forests, the TCN family
    embedding and the round-2 per-family thresholds.
  * isolation forests are refitted on the bounded/capped train sample
    (features.load(cfg,"train")) and train/val/test re-scored.
  * model_cats.json is recomputed from the capped train sample.
  * the TCN is retrained from scratch on the capped train sample (early
    stopping on validation) and val/test re-predicted.
  * ensemble ranks use the validation score distribution as reference
    (evaluate.rank_ens), not the test split's own distribution.
  * the comparison scores old / leakfix_v1 / clean with the SAME (fixed) code.
Feature parquet in <HPE_ROOT>/hpe_v2_work/feat is read-only; features.load
re-derives t, event and the train sample with the bounded rule.
Status: hpe_v2_clean/run_status.json ; finished: hpe_v2_clean/DONE
"""
import glob
import json
import os
import shutil
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import polars as pl

from hpe_v2.config import Cfg
from hpe_v2 import anomaly as A
from hpe_v2 import evaluate as E
from hpe_v2 import features as F
from hpe_v2 import improve as I
from hpe_v2 import pipeline as P
from hpe_v2 import round2 as R

OLD_ROOT = os.environ.get("HPE_ROOT", "/content/drive/MyDrive/HPE_v2")
ROOT = os.environ.get("HPE_CLEAN_ROOT", os.path.join(OLD_ROOT, "hpe_v2_clean"))
V1_ROOT = os.environ.get("HPE_LEAKFIX_ROOT", os.path.join(OLD_ROOT, "hpe_v2_leakfix"))
LOCAL = os.environ.get("HPE_LOCAL", "/content")
SMOKE = os.environ.get("HPE_SMOKE", "0") == "1"          # test only
N_BOOT = int(os.environ.get("HPE_NBOOT", "1000"))
SUF = "_smoke" if SMOKE else ""
OLD_WORK = os.path.join(OLD_ROOT, "hpe_v2_work" + SUF)
OLD_R2, OLD_IMP = os.path.join(OLD_ROOT, "hpe_v2_round2"), os.path.join(OLD_ROOT, "hpe_v2_improve")
V1_WORK, V1_R2, V1_IMP = (os.path.join(V1_ROOT, "hpe_v2_work" + SUF), os.path.join(V1_ROOT, "hpe_v2_round2"),
                          os.path.join(V1_ROOT, "hpe_v2_improve"))
TENSOR = "seq_tensor_clean.npy"
BASELINE = dict(precision=0.486, recall=0.087, note="v1 two-stage LightGBM run 29e33824, quoted from repo runbook, not re-run")
STEPS = ["prepare", "anomaly", "base", "lgbm", "hazard", "aft", "cox", "tcn", "teammate", "evaluate", "agent",
         "tradeoff", "stack", "windows", "agent_variants",
         "r2_cohort", "r2_aft_cohort_cap", "r2_aft_full", "r2_aft_cohort_full", "r2_evaluate", "compare"]
STATUS = os.path.join(ROOT, "run_status.json")
CHECKS = os.path.join(ROOT, "clean_checks.json")
for _p in (OLD_ROOT, V1_ROOT):
    assert os.path.abspath(ROOT) != os.path.abspath(_p), "clean output must be its own folder"
# model-derived files that must never be copied into the clean work dir
COPY = ["drives.parquet"]
FORBIDDEN = ("anomaly_", "pred_", "tcn", "base", "lgbm", "hazard", "aft", "cox", "teammate", "xgb", "agent", "eval")


def now(): return time.strftime("%Y-%m-%d %H:%M:%S")
def log(*a): print(f"[{now()}]", *a, flush=True)
def status(step, state, **kw):
    d = dict(step=step, state=state, time=now(), **kw)
    with open(STATUS + ".tmp", "w") as fh: json.dump(d, fh, default=str)
    os.replace(STATUS + ".tmp", STATUS)
def done(name): return os.path.exists(os.path.join(ROOT, f"clean_{name}.done"))
def mark(name): open(os.path.join(ROOT, f"clean_{name}.done"), "w").close()
def checks_update(key, val):
    c = json.load(open(CHECKS)) if os.path.exists(CHECKS) else {}
    c[key] = val
    with open(CHECKS + ".tmp", "w") as fh: json.dump(c, fh, indent=2, default=str)
    os.replace(CHECKS + ".tmp", CHECKS)


def drives_clean(cfg):
    """drives.parquet with family replaced by the train-period family."""
    d = pl.read_parquet(cfg.p("drives.parquet"))
    return d.drop("family").join(pl.read_parquet(cfg.p("families.parquet")), on="drive_id", how="left")


# ---------------------------------------------------------------- prepare
def step_prepare(cfg):
    stale = [f for f in os.listdir(cfg.work) if f.startswith(FORBIDDEN)]
    if stale:
        raise RuntimeError(f"clean work dir {cfg.work} already holds model files {stale[:10]}; use an empty folder")
    for s in ("train", "val", "test"):
        n = len(glob.glob(cfg.feat(s, "*.parquet")))
        if n != cfg.n_buckets:
            raise RuntimeError(f"expected {cfg.n_buckets} feature buckets in {cfg.feat(s)}, found {n}")
    if not os.path.isdir(os.path.join(OLD_WORK, "daily")):
        raise RuntimeError(f"{OLD_WORK}/daily is needed to rebuild the TCN input tensor")
    for f in COPY:
        shutil.copy2(os.path.join(OLD_WORK, f), cfg.p(f)); log("copied", f)
    drives = pl.read_parquet(cfg.p("drives.parquet"))
    fam = F.train_families(cfg, drives)
    fam.write_parquet(cfg.p("families.parquet"))
    j = drives.select("drive_id", pl.col("family").alias("family_old")).join(fam, on="drive_id")
    cats = sorted(F.load(cfg, "train", columns=["model"])["model"].unique().to_list())
    json.dump(cats, open(cfg.p("model_cats.json"), "w"))
    old_cats = json.load(open(os.path.join(OLD_WORK, "model_cats.json"))) if os.path.exists(os.path.join(OLD_WORK, "model_cats.json")) else None
    checks_update("surv_bound", {k: str(v) for k, v in cfg.surv_bound.items()})
    checks_update("families", dict(n_old=int(j["family_old"].n_unique()), n_clean=int(j["family"].n_unique()),
                                   drives_with_changed_family=int((j["family_old"] != j["family"]).sum()),
                                   drives=j.height))
    checks_update("model_cats", dict(n_clean=len(cats), same_as_old=(old_cats == cats) if old_cats is not None else None))
    # train: verify the bound on the real data and count what changed
    cols = ["drive_id", "date", "t", "event", "w", "label30", "fail_date", "last_date", "h1000"]
    old = pl.scan_parquet(cfg.feat("train", "*.parquet")).select(cols).collect()
    new = F.apply_bounds(old, cfg, "train")
    end = new.select(pl.col("date") + pl.duration(days=pl.col("t")))["date"].max()
    bad_ev = new.filter((pl.col("event") == 1) & (pl.col("fail_date") > cfg.surv_bound["train"])).height
    if end > cfg.surv_bound["train"] or bad_ev or new["date"].max() > cfg.train_last:
        raise RuntimeError(f"train bound violated: max date+t {end}, late events {bad_ev}")
    checks_update("train", dict(rows_unbounded=old.height, rows_capped=new.height, max_date=str(new["date"].max()),
                                max_date_plus_t=str(end), failing_drives_capped=int(new.filter(pl.col("event") == 1)["drive_id"].n_unique()),
                                label30_pos_rows_capped=int(new["label30"].sum())))
    log("prepare ok")


def step_anomaly(cfg):
    fam = pl.read_parquet(cfg.p("families.parquet"))
    A.fit_score(cfg, F.load, families=fam)
    tr = F.load(cfg, "train", columns=["drive_id", "date", "label30"])
    at = pl.read_parquet(cfg.p("anomaly_train.parquet"))
    same = tr.select("drive_id", "date").sort("drive_id", "date").equals(at.select("drive_id", "date").sort("drive_id", "date"))
    if not same: raise RuntimeError("anomaly_train rows differ from the capped train sample")
    checks_update("anomaly", dict(train_rows_scored=at.height, capped_train_rows=tr.height,
                                  healthy_rows_available_for_fit=int((tr["label30"] == 0).sum()), rows_match_capped_sample=same))


def step_base(cfg):
    for s in ("val", "test"):
        b = F.load(cfg, s, columns=P.BASE_COLS).join(pl.read_parquet(cfg.p(f"anomaly_{s}.parquet")), on=["drive_id", "date"], how="left")
        b.write_parquet(cfg.p(f"base_{s}.parquet.tmp")); os.replace(cfg.p(f"base_{s}.parquet.tmp"), cfg.p(f"base_{s}.parquet"))
        if s == "val":
            end = b.select(pl.col("date") + pl.duration(days=pl.col("t")))["date"].max()
            assert end <= cfg.surv_bound["val"], end
        old_p = os.path.join(OLD_WORK, f"base_{s}.parquet")
        if os.path.exists(old_p):
            o = pl.read_parquet(old_p, columns=["drive_id", "date", "label30"])
            j = o.join(b.select("drive_id", "date", "label30"), on=["drive_id", "date"], how="full", suffix="_new")
            c = dict(rows_old=o.height, rows_new=b.height,
                     unmatched=int(j.filter(pl.col("drive_id").is_null() | pl.col("drive_id_new").is_null()).height),
                     label30_changed=int((j["label30"] != j["label30_new"]).sum()))
            checks_update(f"base_{s}", c)
            if c["unmatched"] or c["label30_changed"]:
                raise RuntimeError(f"base_{s}: rows or label30 differ from the old run: {c}")
    open(cfg.p("base.done"), "w").close()


def step_tcn(cfg):
    from hpe_v2 import sequence as Q
    drives = drives_clean(cfg)
    D, ids = Q.build_tensor(cfg, drives, daily_dir=os.path.join(OLD_WORK, "daily"), name=TENSOR)
    cols = ["drive_id", "date", "label30", "w"]
    d = {s: F.load(cfg, s, columns=cols) for s in ("train", "val", "test")}
    out = Q.train_and_score(cfg, D, ids, drives, d["train"], d["val"], d["test"])
    for s in ("val", "test"):
        P._save_pred(cfg, "tcn", s, out[s], {"tcn": out[s]["tcn"].to_numpy()})
    checks_update("tcn", dict(train_anchor_rows=d["train"].height, train_max_date=str(d["train"]["date"].max()),
                              val_rows=out["val"].height, test_rows=out["test"].height, tensor_shape=list(D.shape)))
    P._mark(cfg, "pred_tcn")


# ---------------------------------------------------------------- comparison
def _frames(work, r2dir):
    """val/test row frames with every saved score of one run; ensembles use the val reference."""
    out = {}
    for s in ("val", "test"):
        df = pl.read_parquet(os.path.join(work, f"base_{s}.parquet"), columns=["drive_id", "date", "label30", "t", "event"])
        for m in ("lgbm", "hazard", "aft", "cox", "tcn", "teammate"):
            p = os.path.join(work, f"pred_{m}_{s}.parquet")
            if os.path.exists(p) and os.path.exists(os.path.join(work, f"pred_{m}.done")):
                df = df.join(pl.read_parquet(p, columns=["drive_id", "date", m]), on=["drive_id", "date"], how="left")
        for v in R.VARIANTS:
            p = os.path.join(r2dir, f"pred_{v}_{s}.parquet")
            if os.path.exists(p) and os.path.exists(os.path.join(r2dir, f"pred_{v}.done")):
                df = df.join(pl.read_parquet(p, columns=["drive_id", "date", v]), on=["drive_id", "date"], how="left")
        out[s] = df
    best = None
    sp = os.path.join(r2dir, "round2_summary.json")
    if os.path.exists(sp): best = json.load(open(sp)).get("best_aft_by_val_ap")
    val, test = out["val"], out["test"]
    if "aft" in val.columns and "tcn" in val.columns:
        test = R.ens(test, "aft", "tcn", "ens_aft_tcn", val); val = R.ens(val, "aft", "tcn", "ens_aft_tcn", val)
    if best and best != "aft" and best in val.columns and "tcn" in val.columns:
        test = R.ens(test, best, "tcn", "ens_best_tcn", val); val = R.ens(val, best, "tcn", "ens_best_tcn", val)
    return val, test, best


RETRAINED = {"lgbm": "capped sample", "hazard": "t/event + capped sample", "aft": "t/event + capped sample",
             "cox": "t/event + capped sample", "teammate": "capped sample", "tcn": "capped sample (clean only; v1 reused old)",
             "anomaly_if": "capped sample + train-period family (clean only; v1 reused old)",
             "ens_aft_tcn": "via aft + tcn", "aft_cohort_cap": "t/event + sample + cohort w", "aft_full": "t/event + sample + cohort w",
             "aft_cohort_full": "t/event + sample + cohort w", "ens_best_tcn": "via best round-2 AFT + tcn"}
METRICS = ["caught", "false_alarms", "n_failing", "precision", "recall", "prec_lo", "prec_hi", "test_drive_ap", "c_index_sample"]


def _metrics(version, val, test, cols):
    from sklearn.metrics import average_precision_score
    rows = []
    tt, ee = test["t"].to_numpy(), test["event"].to_numpy()
    for c in cols:
        if c not in test.columns: continue
        dv, dt_ = I.drive_table(val, [c]), I.drive_table(test, [c])
        yv, sv = dv["y"].to_numpy(), np.nan_to_num(dv[c].to_numpy().astype(float), nan=-np.inf)
        yt, st = dt_["y"].to_numpy(), np.nan_to_num(dt_[c].to_numpy().astype(float), nan=-np.inf)
        ap = float(average_precision_score(yt, np.where(np.isfinite(st), st, -1)))
        ci = E.c_index(tt, ee, np.nan_to_num(test[c].to_numpy().astype(float)))
        for r in I.tradeoff_rows(c, yv, sv, yt, st, N_BOOT):
            rows.append(dict(model=c, version=version, point="main (val recall 8.7%)" if r["test_fa_budget"] == -1 else f"budget {r['test_fa_budget']} FA",
                             test_fa_budget=r["test_fa_budget"], **{k: r[k] for k in METRICS[:-2]},
                             test_drive_ap=ap, c_index_sample=ci, retrained_because=RETRAINED.get(c, "")))
        log(version, c, "evaluated")
    return rows




def step_compare(cfg, S2, SI):
    cols = ["anomaly_if", "lgbm", "hazard", "aft", "cox", "teammate", "tcn", "ens_aft_tcn",
            "aft_cohort_cap", "aft_full", "aft_cohort_full", "ens_best_tcn"]
    versions = [("old", OLD_WORK, OLD_R2, OLD_IMP), ("leakfix_v1", V1_WORK, V1_R2, V1_IMP), ("clean", cfg.work, S2.dir, SI.dir)]
    rows, tests = [], {}
    for version, work, r2, _ in versions:
        if not os.path.exists(os.path.join(work, "base_test.parquet")):
            log("WARNING: no results for", version, "at", work, "- skipped"); continue
        val, test, best = _frames(work, r2)
        for s, df in (("val", val), ("test", test)):   # anomaly score from that version's base table
            a = pl.read_parquet(os.path.join(work, f"base_{s}.parquet"), columns=["drive_id", "date", "anomaly_if"])
            df = df.join(a, on=["drive_id", "date"], how="left")
            if s == "val": val = df
            else: test = df
        rows += _metrics(version, val, test, cols)
        rows.append(dict(model="_best_round2_aft_by_val_ap", version=version, point=str(best)))
        tests[version] = test.select("drive_id", "date", "label30", "t", "event").sort("drive_id", "date")
        del val, test
    same = {v: tests[v].equals(tests["clean"]) for v in tests}
    tab = pl.DataFrame(rows, infer_schema_length=None)
    out = os.path.join(ROOT, "clean_comparison.csv")
    tab.write_csv(out + ".tmp"); os.replace(out + ".tmp", out)
    key = ["model", "point", "test_fa_budget"]
    m = tab.filter(~pl.col("model").str.starts_with("_"))
    w = None
    for v in ("old", "leakfix_v1", "clean"):
        part = m.filter(pl.col("version") == v)
        if part.height == 0: continue
        keep = key + METRICS + (["retrained_because"] if v == "clean" else [])
        part = part.select([c for c in keep if c in part.columns]).rename({c: f"{c}_{v}" for c in METRICS})
        w = part if w is None else w.join(part, on=key, how="full", coalesce=True)
    w.write_csv(os.path.join(ROOT, "clean_comparison_wide.csv"))
    extra = {"same_test_rows_and_targets_as_clean": same,
             "note": "all versions scored by the same fixed evaluation code; ensemble ranks use each version's validation scores as reference"}
    win, parts = {}, []
    for v, _, _, imp in versions:
        pw, pa = os.path.join(imp, "windows.json"), os.path.join(imp, "agent_variants.csv")
        win[v] = json.load(open(pw)) if os.path.exists(pw) else None
        if os.path.exists(pa): parts.append(pl.read_csv(pa).with_columns(pl.lit(v).alias("version")))
    extra["windows"] = win
    if parts: pl.concat(parts, how="diagonal_relaxed").write_csv(os.path.join(ROOT, "clean_agent_comparison.csv"))
    json.dump(extra, open(os.path.join(ROOT, "clean_comparison_extra.json"), "w"), indent=2, default=str)
    if not all(same.values()): log("WARNING: test rows/targets differ between versions:", same)
    show = ["model"] + [f"{m_}_{v}" for m_ in ("caught", "false_alarms", "precision", "test_drive_ap") for v in ("old", "leakfix_v1", "clean")]
    print(w.filter(pl.col("test_fa_budget") == -1).select([c for c in show if c in w.columns]), flush=True)


# ---------------------------------------------------------------- main
def main(steps):
    os.makedirs(ROOT, exist_ok=True)
    if os.path.exists(os.path.join(ROOT, "DONE")): os.remove(os.path.join(ROOT, "DONE"))
    cfg = Cfg(smoke=SMOKE, root=ROOT, local_root=LOCAL, feat_root=OLD_WORK)
    if SMOKE: cfg.smoke_keep_per_mille = 1000
    S2, SI = R.Store(ROOT), I.Store(ROOT)
    an = cfg.p("anomaly_{split}.parquet")
    log("steps:", steps, "| clean work:", cfg.work, "| features read from:", cfg.feat(), "| bounds:", cfg.surv_bound)
    for i, s in enumerate(steps):
        status(s, "running", index=i, steps=steps); log(f"start {s} ({i + 1}/{len(steps)})"); t0 = time.time()
        try:
            if done(s): log(s, "already done")
            else:
                if s == "prepare": step_prepare(cfg)
                elif s == "anomaly": step_anomaly(cfg)
                elif s == "base": step_base(cfg)
                elif s in ("lgbm", "hazard", "aft", "cox"): P.step_model(cfg, an, s)
                elif s == "tcn": step_tcn(cfg)
                elif s == "teammate": P.step_teammate(cfg, an)
                elif s == "evaluate": table, _ = P.step_evaluate(cfg, BASELINE); print(table, flush=True)
                elif s == "agent":
                    from hpe_v2 import agent; print(agent.run_replay(cfg)["summary"], flush=True)
                elif s == "tradeoff": I.step_tradeoff(cfg, SI, n_boot=N_BOOT)
                elif s == "stack": I.step_stack(cfg, SI, n_boot=N_BOOT)
                elif s == "windows": print(I.step_windows(cfg, SI), flush=True)
                elif s == "agent_variants": print(I.step_agent(cfg, SI, approve_after_days=1), flush=True)
                elif s == "r2_cohort": R.step_cohort(cfg, S2)
                elif s in ("r2_aft_cohort_cap", "r2_aft_full"):
                    v = s[3:]; R.train_variant(cfg, S2, v); R.predict_variant(cfg, S2, v)
                    if v == "aft_cohort_cap": log("cohort helped (val AP):", R.cohort_helped(cfg, S2))
                elif s == "r2_aft_cohort_full":
                    if json.load(open(S2.p("ablation_val.json")))["cohort_helped"]:
                        R.train_variant(cfg, S2, "aft_cohort_full"); R.predict_variant(cfg, S2, "aft_cohort_full")
                    else: log("cohort did not help on validation: aft_cohort_full skipped (same rule as round 2)")
                elif s == "r2_evaluate": R.step_evaluate(cfg, S2, n_boot=cfg.n_boot)
                elif s == "compare": step_compare(cfg, S2, SI)
                else: raise ValueError(f"unknown step {s}")
                mark(s)
        except Exception as e:
            traceback.print_exc(); status(s, "failed", error=repr(e)); log("FAILED", s); sys.exit(1)
        status(s, "done", index=i, steps=steps); log(f"done {s} in {time.time() - t0:.0f}s")
    status("all", "DONE", steps=steps)
    with open(os.path.join(ROOT, "DONE"), "w") as fh: fh.write(now() + "\n")
    log("ALL DONE. Results:", os.path.join(ROOT, "clean_comparison_wide.csv"))


if __name__ == "__main__":
    main(sys.argv[1:] or STEPS)
